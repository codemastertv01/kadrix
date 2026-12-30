"""Instant alerts + report timetable (called every scheduler tick)."""

import html
import logging
from datetime import datetime, timedelta
from statistics import median

from sqlmodel import select

from factory.db import PublishSlot, kv_get, kv_set, session
from factory.orchestrator import alert_once, event_once
from factory.timeutil import TASHKENT, utcnow

log = logging.getLogger("factory")


def classify(views: int, med: float) -> str | None:
    if med <= 0:
        return None
    if views < 0.5 * med:
        return "low"
    if views > 3 * med:
        return "high"
    return None


def check_video_alerts(channel_id: str, data) -> int:
    """New video < 50% of median after 2 h -> alert; > 3x median -> alert."""
    now = utcnow()
    with session() as s:
        slots = list(
            s.exec(
                select(PublishSlot).where(
                    PublishSlot.channel_id == channel_id,
                    PublishSlot.status == "published",
                    PublishSlot.publish_at <= now - timedelta(hours=2),
                    PublishSlot.publish_at >= now - timedelta(hours=48),
                )
            )
        )
    slots = [x for x in slots if x.video_id and not x.video_id.startswith("dry-")]
    if not slots:
        return 0
    recent = data.recent_videos(data.my_channel(), 50)
    stats = {v["id"]: v for v in data.videos([x.video_id for x in slots])}
    sent = 0
    for slot in slots:
        v = stats.get(slot.video_id)
        if not v:
            continue
        same = [r["views"] for r in recent if r["format"] == v["format"] and r["id"] != v["id"]]
        med = median(same) if same else 0
        kind = classify(v["views"], med)
        if kind == "low":
            sent += event_once(
                f"low:{v['id']}",
                slot.channel_id,
                "low_views",
                f"slot/{slot.id}",
                title=html.escape(v["title"]),
                views=v["views"],
                med=f"{med:.0f}",
            )
        elif kind == "high":
            sent += event_once(
                f"high:{v['id']}",
                slot.channel_id,
                "high_views",
                f"slot/{slot.id}",
                title=html.escape(v["title"]),
                views=v["views"],
                x=f"{v['views'] / med:.1f}",
            )
    return sent


def due_reports(now_local: datetime) -> list[str]:
    if now_local.hour < 9:
        return []
    kinds = ["daily"]
    if now_local.isoweekday() == 1:
        kinds.append("weekly")
    if now_local.day == 1:
        kinds.append("monthly")
        if now_local.month == 1:
            kinds.append("yearly")
    return kinds


def run_scheduled_reports(channel_ids: list[str]) -> list[str]:
    from factory.reports.base import run_report

    now_local = datetime.now(TASHKENT)
    done = []
    for cid in channel_ids:
        for kind in due_reports(now_local):
            key = f"report:{cid}:{kind}:{now_local.date()}"
            if kv_get(key):
                continue
            try:
                run_report(cid, kind, send=True)  # type: ignore[arg-type]
                kv_set(key, "1")
                done.append(key)
            except Exception as e:  # noqa: BLE001
                log.warning("report %s: %s", key, e)
                alert_once(f"reportfail:{key}", f"⚠️ {kind} hisobot yuborilmadi ({cid}): {e}")
                kv_set(key, "failed")
    return done


AUDIT_HOUR = 8  # Tashkent: a fresh audit is waiting when the owner starts the day


def run_daily_audits(channel_ids: list[str], now_local: datetime | None = None) -> list[str]:
    """Once per day per channel: new audit (.json + .md) and a short Telegram summary with a panel link.
    A failed audit is retried once on the next tick, then waits for tomorrow."""
    from factory.analysis.audit import run_audit, summary
    from factory.notify.events import notify_event

    now_local = now_local or datetime.now(TASHKENT)
    if now_local.hour < AUDIT_HOUR:
        return []
    done = []
    for cid in channel_ids:
        key = f"audit:{cid}:{now_local.date()}"
        state = kv_get(key)
        if state in ("1", "failed2", "running"):  # running: the panel loop or run-due is on it
            continue
        kv_set(key, "running")
        try:
            _, md = run_audit(cid)
        except Exception as e:  # noqa: BLE001
            log.warning("daily audit %s: %s", cid, e)
            kv_set(key, "failed2" if state == "failed1" else "failed1")
            if state == "failed1":
                alert_once(f"auditfail:{key}", f"⚠️ Kunlik audit tayyorlanmadi ({cid}): {e}")
            continue
        kv_set(key, "1")
        done.append(key)
        info = summary(cid, md.stem.removeprefix("audit-")) or {}
        d = info.get("delta")
        notify_event(
            cid,
            "audit_ready",
            f"report/{cid}/{md.name}",
            score=info.get("score", "—"),
            delta=("" if d is None else f" ({'+' if d > 0 else ''}{d})"),
            views=f"{info.get('views_28d', 0):,}".replace(",", " "),
            subs=info.get("subscribers", 0),
            issues="\n".join(f"• {html.escape(x)}" for x in info.get("findings", [])) or "—",
        )
    return done


def start_audit_loop(every_s: int = 600) -> None:
    """Panel process: check every 10 minutes whether today's audits are due (read-only, no uploads)."""
    import threading
    import time

    def loop() -> None:
        from factory.channels import list_channels

        while True:
            try:
                ids = [c.id for c in list_channels()]
                if ids:
                    run_daily_audits(ids)
            except Exception:  # noqa: BLE001
                log.exception("audit loop")
            time.sleep(every_s)

    threading.Thread(target=loop, name="daily-audit", daemon=True).start()


def run_alerts(channel_ids: list[str]) -> None:
    from factory.youtube.auth import get_credentials
    from factory.youtube.data import YouTubeDataClient

    hour_key = "alerts:" + utcnow().strftime("%Y-%m-%dT%H")
    if kv_get(hour_key):  # throttle API usage: once per hour
        return
    kv_set(hour_key, "1")
    for cid in channel_ids:
        try:
            check_video_alerts(cid, YouTubeDataClient(get_credentials(cid)))
        except Exception as e:  # noqa: BLE001
            log.warning("alerts %s: %s", cid, e)
