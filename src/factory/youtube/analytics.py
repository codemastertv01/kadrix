"""YouTube Analytics API wrapper."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from factory.timeutil import TASHKENT

BASE_METRICS = (
    "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
    "subscribersGained,subscribersLost,likes,comments,shares"
)


class YouTubeAnalyticsClient:
    def __init__(self, creds=None, service=None):
        self.ya = service or build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)

    def _q(self, start: date, end: date, metrics: str, **kw) -> dict[str, Any]:
        return (
            self.ya.reports()
            .query(ids="channel==MINE", startDate=str(start), endDate=str(end), metrics=metrics, **kw)
            .execute()
        )

    @staticmethod
    def _rows(r: dict[str, Any]) -> list[dict[str, Any]]:
        cols = [h["name"] for h in r.get("columnHeaders", [])]
        return [dict(zip(cols, row, strict=False)) for row in r.get("rows", []) or []]

    def totals(self, start: date, end: date) -> dict[str, Any]:
        rows = self._rows(self._q(start, end, BASE_METRICS))
        t = rows[0] if rows else {}
        t["net_subscribers"] = t.get("subscribersGained", 0) - t.get("subscribersLost", 0)
        # Impressions CTR is not exposed by the public Analytics API for most channels.
        try:
            ctr = self._rows(self._q(start, end, "impressions,impressionClickThroughRate"))
            t.update(ctr[0] if ctr else {})
        except HttpError:
            t["impressionClickThroughRate"] = None
        return t

    def traffic_sources(self, start: date, end: date) -> list[dict[str, Any]]:
        r = self._q(
            start, end, "views,estimatedMinutesWatched", dimensions="insightTrafficSourceType", sort="-views"
        )
        return self._rows(r)

    def daily(self, start: date, end: date) -> list[dict[str, Any]]:
        return self._rows(
            self._q(
                start, end, "views,estimatedMinutesWatched,subscribersGained", dimensions="day", sort="day"
            )
        )

    def video_stats(self, start: date, end: date, video_ids: list[str]) -> list[dict[str, Any]]:
        if not video_ids:
            return []
        r = self._q(
            start,
            end,
            "views,averageViewDuration,averageViewPercentage",
            dimensions="video",
            filters="video==" + ",".join(video_ids[:200]),
        )
        return self._rows(r)

    # ---- one video (owner's own videos only; free, counts against the Analytics quota) ----------
    def video_totals(self, video_id: str, start: date, end: date) -> dict[str, Any]:
        rows = self._rows(self._q(start, end, BASE_METRICS, filters=f"video=={video_id}"))
        return rows[0] if rows else {}

    def video_daily(self, video_id: str, start: date, end: date) -> list[dict[str, Any]]:
        return self._rows(
            self._q(
                start,
                end,
                "views,estimatedMinutesWatched,averageViewDuration,subscribersGained",
                dimensions="day",
                sort="day",
                filters=f"video=={video_id}",
            )
        )

    def video_retention(self, video_id: str, start: date, end: date) -> list[dict[str, Any]]:
        """[{elapsedVideoTimeRatio 0.01…1.0, audienceWatchRatio, relativeRetentionPerformance?}]"""
        kw = {
            "dimensions": "elapsedVideoTimeRatio",
            "filters": f"video=={video_id}",
            "sort": "elapsedVideoTimeRatio",
        }
        try:
            return self._rows(self._q(start, end, "audienceWatchRatio,relativeRetentionPerformance", **kw))
        except HttpError:
            return self._rows(self._q(start, end, "audienceWatchRatio", **kw))

    def video_traffic(self, video_id: str, start: date, end: date) -> list[dict[str, Any]]:
        return self._rows(
            self._q(
                start,
                end,
                "views,estimatedMinutesWatched",
                dimensions="insightTrafficSourceType",
                sort="-views",
                filters=f"video=={video_id}",
            )
        )

    def video_search_terms(self, video_id: str, start: date, end: date) -> list[dict[str, Any]]:
        try:
            return self._rows(
                self._q(
                    start,
                    end,
                    "views",
                    dimensions="insightTrafficSourceDetail",
                    sort="-views",
                    maxResults=10,
                    filters=f"video=={video_id};insightTrafficSourceType==YT_SEARCH",
                )
            )
        except HttpError:
            return []

    def summary(self, days: int) -> dict[str, Any]:
        end = date.today() - timedelta(days=1)
        start = end - timedelta(days=days - 1)
        return {
            "period": {"start": str(start), "end": str(end), "days": days},
            "totals": self.totals(start, end),
            "traffic_sources": self.traffic_sources(start, end),
        }


def best_upload_hours(videos: list[dict[str, Any]], top: int = 3) -> list[dict[str, Any]]:
    """Analytics API has no hour dimension; use median views by Tashkent publish hour."""
    by_hour: dict[int, list[int]] = defaultdict(list)
    for v in videos:
        dt = datetime.fromisoformat(v["published_at"].replace("Z", "+00:00")).astimezone(TASHKENT)
        by_hour[dt.hour].append(v["views"])
    ranked = sorted(
        (
            {"hour_tashkent": h, "videos": len(vs), "median_views": sorted(vs)[len(vs) // 2]}
            for h, vs in by_hour.items()
        ),
        key=lambda x: x["median_views"],
        reverse=True,
    )
    return ranked[:top]
