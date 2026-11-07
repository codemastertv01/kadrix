import json
from datetime import date
from pathlib import Path
from typing import Any

from factory.analysis.competitors import competitor_report
from factory.channel_config import load_config
from factory.content.llm import run_skill_text
from factory.settings import get_settings
from factory.youtube.analytics import YouTubeAnalyticsClient, best_upload_hours
from factory.youtube.auth import get_credentials
from factory.youtube.data import YouTubeDataClient, split_formats


def collect(channel_id: str, data: YouTubeDataClient, analytics: YouTubeAnalyticsClient) -> dict[str, Any]:
    cfg = load_config(channel_id)
    ch = data.my_channel()
    videos = data.recent_videos(ch, 50)
    formats = split_formats(videos)
    all_median = sorted(v["views"] for v in videos)[len(videos) // 2] if videos else 0
    return {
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


def write_report(channel_id: str, payload: dict[str, Any]) -> tuple[Path, Path]:
    out = get_settings().reports_dir / channel_id
    out.mkdir(parents=True, exist_ok=True)
    jp = out / f"audit-{payload['date']}.json"
    jp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md = run_skill_text(
        "channel-analyzer",
        "Quyidagi JSON fayldagi raqamlar asosida kanal auditini o'zbek tilida yoz. "
        "Faqat JSON dagi raqamlardan foydalan, o'ylab topma. Tuzilma: umumiy ball (0-100), "
        "5-10 ta asosiy xato (har biri raqam bilan), bosqichma-bosqich harakat rejasi, "
        "tavsiya qilingan joylash vaqtlari (Toshkent vaqti).",
        attachments=[jp],
        fake=lambda: _fake_audit_md(payload),
    )
    mp = out / f"audit-{payload['date']}.md"
    mp.write_text(md, encoding="utf-8")
    return jp, mp


def run_audit(channel_id: str) -> tuple[Path, Path]:
    creds = get_credentials(channel_id)
    payload = collect(channel_id, YouTubeDataClient(creds), YouTubeAnalyticsClient(creds))
    return write_report(channel_id, payload)


def _fake_audit_md(p: dict[str, Any]) -> str:
    t = p["analytics_28d"]["totals"]
    return (
        f"# Audit: {p['channel']['title']} ({p['date']})\n\n"
        f"- Obunachilar: {p['channel']['subscribers']}\n"
        f"- 28 kun ko'rishlar: {t.get('views', 0)}\n"
        f"- Short soni: {p['formats']['short']['count']}, Long: {p['formats']['long']['count']}\n"
    )
