"""Channel audit: collect -> insights (numbers) -> narrative (LLM, optional).

Output: reports/<cid>/audit-<date>.json and .md.

Runs on demand (panel «Yangi audit», `factory audit`) and automatically once a day (reports.alerts)."""

import json
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from factory.analysis import audit_md
from factory.analysis.competitors import competitor_report
from factory.analysis.insights import analyze
from factory.channel_config import load_config
from factory.content.llm import LLMError, run_skill_json
from factory.settings import get_settings
from factory.youtube.analytics import YouTubeAnalyticsClient, best_upload_hours
from factory.youtube.auth import get_credentials
from factory.youtube.data import YouTubeDataClient, split_formats

log = logging.getLogger("factory")
MAX_VIDEOS = 200


def collect(channel_id: str, data: YouTubeDataClient, analytics: YouTubeAnalyticsClient) -> dict[str, Any]:
    cfg = load_config(channel_id)
    ch = data.my_channel()
    videos = data.recent_videos(ch, MAX_VIDEOS)
    formats = split_formats(videos)
    all_median = sorted(v["views"] for v in videos)[len(videos) // 2] if videos else 0
    end = date.today() - timedelta(days=1)
    payload: dict[str, Any] = {
        "date": str(date.today()),
        "channel": {
            "id": ch["id"],
            "title": ch["snippet"]["title"],
            "subscribers": int(ch["statistics"].get("subscriberCount", 0)),
            "total_views": int(ch["statistics"].get("viewCount", 0)),
            "video_count": int(ch["statistics"].get("videoCount", 0)),
        },
        "analytics_28d": analytics.summary(28),
        "analytics_90d": analytics.summary(90),
        "formats": formats,
        "best_upload_hours": best_upload_hours(videos),
        "competitors": competitor_report(data, cfg.competitors, all_median),
        "videos": videos,
        "config": cfg.model_dump(include={"niche", "style", "language", "audience"}),
    }
    # Optional extras: an audit must still be written when one of these API calls fails.
    try:
        payload["daily_28d"] = analytics.daily(end - timedelta(days=27), end)
    except Exception as e:  # noqa: BLE001
        log.warning("audit daily %s: %s", channel_id, e)
    try:
        ids = [v["id"] for v in videos if v.get("privacy") == "public"]
        payload["video_analytics"] = analytics.video_stats(date(2005, 4, 23), end, ids)
    except Exception as e:  # noqa: BLE001
        log.warning("audit video_stats %s: %s", channel_id, e)
    return payload


def previous_insights(channel_id: str, before: str) -> dict[str, Any] | None:
    d = get_settings().reports_dir / channel_id
    for p in sorted(d.glob("audit-*.json"), reverse=True):
        if p.stem.removeprefix("audit-") >= before:
            continue
        try:
            ins = json.loads(p.read_text("utf-8")).get("insights")
        except (OSError, ValueError):
            continue
        if ins:
            return ins
    return None


def narrative(ins: dict[str, Any]) -> dict[str, Any]:
    ctx = {
        "insights": {k: v for k, v in ins.items() if k != "videos"},
        "videos": [
            {
                k: v[k]
                for k in (
                    "title",
                    "published",
                    "duration_s",
                    "views",
                    "vs_median",
                    "status",
                    "avg_view_pct",
                    "tags",
                )
            }
            for v in ins["videos"][:60]
        ],
    }
    try:
        return run_skill_json(
            "channel-analyzer",
            audit_md.narrative_prompt(),
            audit_md.NARRATIVE_SCHEMA,
            context=ctx,
            fake=lambda: audit_md.fallback_narrative(ins),
        )
    except (LLMError, ValueError) as e:  # the numbers alone are still a useful report
        log.warning("audit narrative: %s", e)
        return audit_md.fallback_narrative(ins)


def write_report(channel_id: str, payload: dict[str, Any]) -> tuple[Path, Path]:
    out = get_settings().reports_dir / channel_id
    out.mkdir(parents=True, exist_ok=True)
    ins = analyze(payload, previous_insights(channel_id, payload["date"]))
    payload["insights"] = ins
    payload["narrative"] = narrative(ins)  # kept so the .md can be re-rendered without the LLM
    jp = out / f"audit-{payload['date']}.json"
    jp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    mp = out / f"audit-{payload['date']}.md"
    mp.write_text(audit_md.render(ins, payload["narrative"]), encoding="utf-8")
    return jp, mp


def run_audit(channel_id: str) -> tuple[Path, Path]:
    creds = get_credentials(channel_id)
    payload = collect(channel_id, YouTubeDataClient(creds), YouTubeAnalyticsClient(creds))
    return write_report(channel_id, payload)


def summary(channel_id: str, day: str) -> dict[str, Any] | None:
    """Short facts of one audit for notifications and the panel card."""
    p = get_settings().reports_dir / channel_id / f"audit-{day}.json"
    try:
        ins = json.loads(p.read_text("utf-8")).get("insights")
    except (OSError, ValueError):
        return None
    if not ins:
        return None
    return {
        "date": ins["date"],
        "score": ins["score"]["total"],
        "delta": (ins.get("delta") or {}).get("score"),
        "views_28d": ins["totals"]["views_28d"],
        "subscribers": ins["totals"]["subscribers"],
        "findings": [f["text"] for f in ins["findings"][:3]],
    }
