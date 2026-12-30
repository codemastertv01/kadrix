"""YouTube Data API v3 wrapper."""

import re
from statistics import median
from typing import Any

from googleapiclient.discovery import build

from factory.youtube import quota

SHORT_MAX_S = 180


def parse_duration(iso: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


class YouTubeDataClient:
    def __init__(self, creds=None, service=None):
        self.yt = service or build("youtube", "v3", credentials=creds, cache_discovery=False)

    def my_channel(self) -> dict[str, Any]:
        quota.add("list")
        r = self.yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
        items = r.get("items", [])
        if not items:
            raise RuntimeError("Bu Google akkauntda YouTube kanal yo'q")
        return items[0]

    def channel(self, ref: str) -> dict[str, Any] | None:
        """ref = '@handle' or 'UC...' id."""
        kw = {"forHandle": ref} if ref.startswith("@") else {"id": ref}
        quota.add("list")
        r = self.yt.channels().list(part="snippet,statistics,contentDetails", **kw).execute()
        items = r.get("items", [])
        return items[0] if items else None

    def recent_videos(self, channel: dict[str, Any], limit: int = 50) -> list[dict[str, Any]]:
        uploads = channel["contentDetails"]["relatedPlaylists"]["uploads"]
        ids: list[str] = []
        token = None
        while len(ids) < limit:
            quota.add("list")
            r = (
                self.yt.playlistItems()
                .list(part="contentDetails", playlistId=uploads, maxResults=50, pageToken=token)
                .execute()
            )
            ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
            token = r.get("nextPageToken")
            if not token:
                break
        return self.videos(ids[:limit])

    def videos(self, ids: list[str]) -> list[dict[str, Any]]:
        out = []
        for i in range(0, len(ids), 50):
            quota.add("list")
            r = (
                self.yt.videos()
                .list(part="snippet,statistics,contentDetails,status", id=",".join(ids[i : i + 50]))
                .execute()
            )
            for v in r.get("items", []):
                st = v.get("statistics", {})
                dur = parse_duration(v["contentDetails"].get("duration", ""))
                out.append(
                    {
                        "id": v["id"],
                        "title": v["snippet"]["title"],
                        "published_at": v["snippet"]["publishedAt"],
                        "duration_s": dur,
                        "format": "short" if dur <= SHORT_MAX_S else "long",
                        "views": int(st.get("viewCount", 0)),
                        "likes": int(st.get("likeCount", 0)),
                        "comments": int(st.get("commentCount", 0)),
                        "tags": v["snippet"].get("tags", []),
                        "privacy": v.get("status", {}).get("privacyStatus", ""),
                    }
                )
        return out


def search_competition(client: "YouTubeDataClient", q: str, lang: str, limit: int = 10) -> dict[str, Any]:
    """Top YouTube results for a phrase (search = 100 quota units): how old they are and how fast they get
    views. Young videos with many views/day = growing demand; old or weak results = a gap to fill."""
    quota.add("search")
    r = (
        client.yt.search()
        .list(part="id", q=q, type="video", maxResults=limit, relevanceLanguage=lang, order="relevance")
        .execute()
    )
    ids = [i["id"]["videoId"] for i in r.get("items", []) if i.get("id", {}).get("videoId")]
    vids = client.videos(ids) if ids else []
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    rows = []
    for v in vids:
        age = max((now - datetime.fromisoformat(v["published_at"].replace("Z", "+00:00"))).days, 1)
        rows.append({"age_days": age, "views": v["views"], "per_day": v["views"] / age})
    return {"results": rows}


def split_formats(videos: list[dict[str, Any]]) -> dict[str, Any]:
    res: dict[str, Any] = {}
    for fmt in ("short", "long"):
        vs = [v for v in videos if v["format"] == fmt]
        views = [v["views"] for v in vs]
        res[fmt] = {
            "count": len(vs),
            "median_views": median(views) if views else 0,
            "total_views": sum(views),
            "top": sorted(vs, key=lambda v: v["views"], reverse=True)[:5],
            "bottom": sorted(vs, key=lambda v: v["views"])[:5],
        }
    return res
