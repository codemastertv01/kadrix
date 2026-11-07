from statistics import median
from typing import Any

from factory.youtube.data import YouTubeDataClient


def find_outliers(
    videos: list[dict[str, Any]], baseline_median: float, factor: float = 3.0
) -> list[dict[str, Any]]:
    if baseline_median <= 0:
        return []
    out = [
        dict(v, multiple=round(v["views"] / baseline_median, 1))
        for v in videos
        if v["views"] >= factor * baseline_median
    ]
    return sorted(out, key=lambda v: v["views"], reverse=True)


def competitor_report(
    client: YouTubeDataClient, refs: list[str], channel_median: float, per_channel: int = 30
) -> list[dict[str, Any]]:
    report = []
    for ref in refs:
        ch = client.channel(ref)
        if not ch:
            report.append({"ref": ref, "error": "topilmadi"})
            continue
        vids = client.recent_videos(ch, per_channel)
        own_median = median([v["views"] for v in vids]) if vids else 0
        report.append(
            {
                "ref": ref,
                "title": ch["snippet"]["title"],
                "subscribers": int(ch["statistics"].get("subscriberCount", 0)),
                "median_views": own_median,
                # outliers vs OUR channel median (what beats us), per roadmap
                "outliers": find_outliers(vids, channel_median)[:10],
            }
        )
    return report
