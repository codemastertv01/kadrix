"""Shared report builder: numbers from Analytics API, text from the performance-analyst skill."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from sqlmodel import func, select

from factory.channel_config import load_config, save_config
from factory.content.llm import run_skill_json, run_skill_text
from factory.db import PublishSlot, Spend, session
from factory.notify.telegram import TelegramClient
from factory.settings import get_settings
from factory.timeutil import TASHKENT, to_utc_naive

Kind = Literal["daily", "weekly", "monthly", "yearly"]
KIND_UZ = {"daily": "Kunlik", "weekly": "Haftalik", "monthly": "Oylik", "yearly": "Yillik"}

LEARNINGS_SCHEMA = {
    "type": "object",
    "required": ["learnings"],
    "properties": {"learnings": {"type": "array", "maxItems": 10, "items": {"type": "string"}}},
}


def period(kind: Kind, today: date | None = None) -> tuple[date, date, date, date]:
    """(start, end, prev_start, prev_end) inclusive, in Tashkent dates."""
    today = today or datetime.now(TASHKENT).date()
    if kind == "daily":
        end = today - timedelta(days=1)
        start = end
    elif kind == "weekly":
        end = today - timedelta(days=today.isoweekday())  # last Sunday
        start = end - timedelta(days=6)
    elif kind == "monthly":
        end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)
    else:
        start, end = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    length = (end - start).days + 1
    if kind == "monthly":
        prev_end = start - timedelta(days=1)
        prev_start = prev_end.replace(day=1)
    elif kind == "yearly":
        prev_start, prev_end = date(start.year - 1, 1, 1), date(start.year - 1, 12, 31)
    else:
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=length - 1)
    return start, end, prev_start, prev_end


def _utc_range(start: date, end: date) -> tuple[datetime, datetime]:
    a = to_utc_naive(datetime.combine(start, datetime.min.time(), tzinfo=TASHKENT))
    b = to_utc_naive(datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=TASHKENT))
    return a, b


def pct(cur: float, prev: float) -> float | None:
    return None if not prev else round((cur - prev) / prev * 100, 1)


def factory_stats(channel_id: str, start: date, end: date) -> dict[str, Any]:
    a, b = _utc_range(start, end)
    with session() as s:
        slots = list(
            s.exec(
                select(PublishSlot).where(
                    PublishSlot.channel_id == channel_id,
                    PublishSlot.publish_at >= a,
                    PublishSlot.publish_at < b,
                )
            )
        )
        spent = s.exec(
            select(func.sum(Spend.amount_usd)).where(
                Spend.channel_id == channel_id, Spend.created_at >= a, Spend.created_at < b
            )
        ).one()
    by: dict[str, int] = {}
    for x in slots:
        by[x.status] = by.get(x.status, 0) + 1
    return {
        "slots": len(slots),
        "by_status": by,
        "spent_usd": round(float(spent or 0), 2),
        "titles": [x.title for x in slots if x.title],
    }


def build(channel_id: str, kind: Kind, analytics, data=None, today: date | None = None) -> dict[str, Any]:
    start, end, ps, pe = period(kind, today)
    cur = analytics.totals(start, end)
    prev = analytics.totals(ps, pe)
    keys = [
        "views",
        "estimatedMinutesWatched",
        "averageViewDuration",
        "net_subscribers",
        "likes",
        "comments",
        "shares",
    ]
    payload: dict[str, Any] = {
        "kind": kind,
        "channel_id": channel_id,
        "period": {"start": str(start), "end": str(end)},
        "previous": {"start": str(ps), "end": str(pe)},
        "metrics": {
            k: {
                "value": cur.get(k, 0),
                "prev": prev.get(k, 0),
                "change_pct": pct(cur.get(k, 0) or 0, prev.get(k, 0) or 0),
            }
            for k in keys
        },
        "traffic_sources": analytics.traffic_sources(start, end),
        "factory": factory_stats(channel_id, start, end),
    }
    if data is not None:
        try:
            ch = data.my_channel()
            vids = data.recent_videos(ch, 50)
            a, b = str(start), str(end + timedelta(days=1))
            in_period = [v for v in vids if a <= v["published_at"][:10] < b]
            payload["videos_in_period"] = sorted(in_period, key=lambda v: -v["views"])[:10]
            payload["subscribers_total"] = int(ch["statistics"].get("subscriberCount", 0))
        except Exception:  # noqa: BLE001
            payload["videos_in_period"] = []
    return payload


def render_text(payload: dict[str, Any]) -> str:
    return run_skill_text(
        "performance-analyst",
        f"{KIND_UZ[payload['kind']]} hisobotni o'zbek tilida yoz (Telegram uchun, HTML <b> "
        "ruxsat, markdown yo'q, 1500 belgidan kam). Faqat CONTEXT dagi raqamlar. Tuzilma: "
        "asosiy raqamlar va o'zgarish %, eng yaxshi video(lar), nima ishladi / ishlamadi, "
        "keyingi davr uchun 3 ta aniq tavsiya.",
        context=payload,
        fake=lambda: fallback_text(payload),
    )


def fallback_text(p: dict[str, Any]) -> str:
    m = p["metrics"]

    def line(k: str, label: str) -> str:
        ch = m[k]["change_pct"]
        return f"{label}: {m[k]['value']}" + (f" ({ch:+.1f}%)" if ch is not None else "")

    return "\n".join(
        [
            f"<b>{KIND_UZ[p['kind']]} hisobot · {p['channel_id']}</b>",
            f"{p['period']['start']} — {p['period']['end']}",
            line("views", "Ko'rishlar"),
            line("estimatedMinutesWatched", "Ko'rish daqiqalari"),
            line("averageViewDuration", "O'rtacha ko'rish (s)"),
            line("net_subscribers", "Obunachilar (+/-)"),
            f"Zavod: {p['factory']['slots']} slot, ${p['factory']['spent_usd']} sarf",
        ]
    )


def update_learnings(channel_id: str, payload: dict[str, Any]) -> list[str]:
    cfg = load_config(channel_id)
    res = run_skill_json(
        "performance-analyst",
        "From this weekly data, extract up to 5 short, concrete learnings (which topics, hooks, "
        "lengths, posting times worked or failed) for the content-strategist. Merge with "
        "existing_learnings: keep still-valid ones, drop contradicted ones. Max 10 total. Uzbek.",
        LEARNINGS_SCHEMA,
        context=dict(payload, existing_learnings=cfg.learnings),
        fake=lambda: {"learnings": cfg.learnings},
    )
    cfg.learnings = res["learnings"][:10]
    save_config(cfg)
    return cfg.learnings


def save_and_send(channel_id: str, payload: dict[str, Any], text: str, send: bool) -> Path:
    out = get_settings().reports_dir / channel_id
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{payload['kind']}-{payload['period']['end']}"
    (out / f"{stem}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), "utf-8")
    md = out / f"{stem}.md"
    md.write_text(text, "utf-8")
    if send:
        TelegramClient().send(text)
    return md


def run_report(
    channel_id: str, kind: Kind, send: bool = False, analytics=None, data=None, today: date | None = None
) -> Path:
    if analytics is None:
        from factory.youtube.analytics import YouTubeAnalyticsClient
        from factory.youtube.auth import get_credentials
        from factory.youtube.data import YouTubeDataClient

        creds = get_credentials(channel_id)
        analytics, data = YouTubeAnalyticsClient(creds), YouTubeDataClient(creds)
    payload = build(channel_id, kind, analytics, data, today)
    text = render_text(payload)
    if kind == "weekly":
        payload["learnings"] = update_learnings(channel_id, payload)
    return save_and_send(channel_id, payload, text, send)
