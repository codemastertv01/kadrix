"""Slot state machine: planned -> producing -> review -> scheduled -> published | failed | skipped.

Resumable: progress is stored in slot.step and every pipeline step is idempotent.
"""

import fcntl
import html
import logging
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

from sqlmodel import select

from factory import budget
from factory.channel_config import load_config
from factory.db import AlertLog, PublishSlot, kv_get, kv_set, session
from factory.notify.events import notify_event
from factory.notify.telegram import notify, notify_channel
from factory.pipeline import AwaitingClips, Production, QAFailed, get_slot, save_slot
from factory.publish.approval import poll_telegram, send_for_review
from factory.publish.publisher import publish_slot
from factory.schedule.slots import regenerate
from factory.settings import get_settings
from factory.timeutil import fmt_local, utcnow

log = logging.getLogger("factory")
LEAD = {"short": timedelta(hours=6), "long": timedelta(hours=24)}
FLOW_LEAD = timedelta(hours=30)  # the owner needs time to make clips in Google Flow


def lead_for(cfg, fmt: str) -> timedelta:
    """Flow-made videos are prepared a day ahead (veo without a budget also ends up in Flow)."""
    flowish = cfg.visual_mode == "flow" or (cfg.visual_mode == "veo" and cfg.budget.monthly_cap_usd <= 0)
    return max(LEAD[fmt], FLOW_LEAD) if flowish else LEAD[fmt]


MAX_ATTEMPTS = 3


class AlreadyRunning(RuntimeError):
    pass


@contextmanager
def run_lock(path: Path = Path("data/run.lock")):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AlreadyRunning("factory run-due allaqachon ishlayapti") from None
        yield


def alert_once(key: str, text: str, channel_id: str | None = None) -> bool:
    with session() as s:
        if s.exec(select(AlertLog).where(AlertLog.key == key)).first():
            return False
        s.add(AlertLog(key=key))
        s.commit()
    if channel_id:
        notify_channel(channel_id, text)
    else:
        notify(text)
    return True


def event_once(key: str, channel_id: str | None, event: str, panel_link: str | None = None, **fmt) -> bool:
    """Localized notification sent at most once per `key`."""
    with session() as s:
        if s.exec(select(AlertLog).where(AlertLog.key == key)).first():
            return False
        s.add(AlertLog(key=key))
        s.commit()
    notify_event(channel_id, event, panel_link, **fmt)
    return True


def check_budget(channel_id: str) -> bool:
    """Returns True when economy mode (no Veo) must be used."""
    cfg = load_config(channel_id)
    if cfg.budget.monthly_cap_usd <= 0:
        return False
    ratio = budget.usage_ratio(channel_id)
    month = utcnow().strftime("%Y-%m")
    spent = budget.month_spent(channel_id)
    if ratio >= 1.0:
        event_once(
            f"budget100:{channel_id}:{month}",
            channel_id,
            "budget100",
            f"channel/{channel_id}/settings",
            spent=f"{spent:.2f}",
            cap=f"{cfg.budget.monthly_cap_usd:.2f}",
        )
        return True
    if ratio >= 0.8:
        event_once(
            f"budget80:{channel_id}:{month}",
            channel_id,
            "budget80",
            f"channel/{channel_id}/settings",
            pct=f"{ratio:.0%}",
            spent=f"{spent:.2f}",
        )
    return False


def produce(slot: PublishSlot, economy: bool = False) -> None:
    from factory.users import AccessDenied, LimitReached, check_production_allowed

    try:
        flags = check_production_allowed(slot.channel_id)
    except (LimitReached, AccessDenied) as e:
        slot.status, slot.error = "skipped", f"limit: {e}"
        save_slot(slot)
        event_once(f"limit:{slot.channel_id}:{e}:{utcnow():%Y-%m}", slot.channel_id, "limit", "profile")
        return
    from factory.media import ffmpeg

    if not ffmpeg.encoder_ok():  # environment problem: don't burn attempts, tell the owner once a day
        slot.error = "ffmpeg: libx264 yo'q"
        save_slot(slot)
        event_once(
            f"ffmpeg:{utcnow():%Y-%m-%d}",
            slot.channel_id,
            "ffmpeg_broken",
            "help",
            where=html.escape(ffmpeg.resolve()[0]),
            flatpak="Flatpak" if ffmpeg.in_flatpak() else "-",
        )
        return
    economy = economy or not flags["allow_veo"]
    slot.status = "producing"
    slot.economy = slot.economy or economy
    save_slot(slot)
    prod = Production(slot)
    try:
        prod.run(on_step=lambda _n: save_slot(slot))
    except AwaitingClips as e:
        slot.status, slot.error = "awaiting", ""
        save_slot(slot)
        from factory.publish.flow import send_flow_request

        if not kv_get(f"flowreq:{slot.id}"):
            send_flow_request(slot.id, e.scenes)
            kv_set(f"flowreq:{slot.id}", utcnow().isoformat())
        return
    except QAFailed as e:
        slot.status, slot.error = "failed", "QA: " + str(e)[:500]
        save_slot(slot)
        notify_event(
            slot.channel_id,
            "qa_failed",
            f"slot/{slot.id}",
            when=fmt_local(slot.publish_at),
            reasons="\n".join(f"• {html.escape(str(r))}" for r in e.reasons),
        )
        return
    except Exception as e:  # noqa: BLE001
        slot.attempts += 1
        slot.error = f"{type(e).__name__}: {str(e)[:400]}"
        slot.status = "failed" if slot.attempts >= MAX_ATTEMPTS else "producing"
        save_slot(slot)
        log.exception("produce %s", slot.id)
        if slot.status == "failed":
            notify_event(
                slot.channel_id,
                "failed",
                f"slot/{slot.id}",
                n=MAX_ATTEMPTS,
                when=fmt_local(slot.publish_at),
                error=html.escape(slot.error[:300]),
            )
        return
    slot.status = "review"
    save_slot(slot)


def advance(slot_id: str, lead: timedelta | None = None) -> str:
    """Move one slot forward as far as possible right now. Returns the new status."""
    slot = get_slot(slot_id)
    cfg = load_config(slot.channel_id)
    now = utcnow()
    lead = lead or lead_for(cfg, slot.format)
    if slot.status == "awaiting":
        if slot.publish_at - now <= timedelta(hours=1):
            slot.status, slot.error = "skipped", "Flow kliplari kelmadi"
            save_slot(slot)
            notify_event(slot.channel_id, "flow_timeout", f"slot/{slot.id}", when=fmt_local(slot.publish_at))
            return slot.status
        _, missing = Production(slot).flow_status()
        if missing:
            return slot.status
        slot.status = "producing"  # all clips arrived -> finish the video
        save_slot(slot)
    if slot.status in ("planned", "producing") and slot.publish_at - now <= lead:
        if slot.publish_at <= now:
            slot.status, slot.error = "failed", "vaqt o'tib ketdi"
            save_slot(slot)
            event_once(
                f"late:{slot.id}", slot.channel_id, "late", f"slot/{slot.id}", when=fmt_local(slot.publish_at)
            )
            return slot.status
        produce(slot, economy=check_budget(slot.channel_id))
        slot = get_slot(slot_id)
    if slot.status == "review":
        if cfg.schedule.approval == "auto":
            slot.approval = "approved"
            save_slot(slot)
        elif slot.approval == "":
            send_for_review(slot.id)
            slot = get_slot(slot_id)
        if slot.approval == "pending" and now >= slot.publish_at - timedelta(hours=1):
            if cfg.schedule.approval_fallback == "auto":
                slot.approval = "approved"
                notify_event(
                    slot.channel_id, "fallback_auto", f"slot/{slot.id}", when=fmt_local(slot.publish_at)
                )
            else:
                slot.status, slot.approval = "skipped", "skipped"
                notify_event(
                    slot.channel_id, "fallback_skip", f"slot/{slot.id}", when=fmt_local(slot.publish_at)
                )
            save_slot(slot)
        if slot.approval == "approved" and slot.status == "review":
            try:
                publish_slot(slot.id)
            except Exception as e:  # noqa: BLE001
                slot = get_slot(slot.id)  # keep a video_id the publisher already saved
                slot.attempts += 1
                slot.error = f"upload: {type(e).__name__}: {str(e)[:300]}"
                if slot.attempts >= MAX_ATTEMPTS:
                    slot.status = "failed"
                save_slot(slot)
                event_once(
                    f"upload:{slot.id}:{slot.attempts}",
                    slot.channel_id,
                    "upload_failed",
                    f"slot/{slot.id}",
                    error=html.escape(slot.error),
                )
            slot = get_slot(slot_id)
    if slot.status == "scheduled" and slot.publish_at <= now:
        slot.status = "published"
        save_slot(slot)
    return slot.status


def run_due(lead_override_h: float | None = None) -> dict[str, int]:
    """One scheduler tick (systemd timer, every 10 min)."""
    with run_lock():
        from factory.channels import list_channels

        stats = {"decisions": poll_telegram(), "advanced": 0}
        channel_ids = [c.id for c in list_channels()]
        if not get_settings().youtube_upload:
            channel_ids += _config_only_channels(set(channel_ids))
        channel_ids = [c for c in channel_ids if _is_active(c)]
        for cid in channel_ids:
            regenerate(cid)
        lead = timedelta(hours=lead_override_h) if lead_override_h else None
        horizon = lead or max(LEAD.values())
        now = utcnow()
        with session() as s:
            q = select(PublishSlot).where(
                PublishSlot.channel_id.in_(channel_ids),
                PublishSlot.status.in_(["planned", "producing", "awaiting", "review", "scheduled"]),
                PublishSlot.publish_at < now + max(horizon, FLOW_LEAD),
            )
            ids = [x.id for x in s.exec(q.order_by(PublishSlot.publish_at))]
        for sid in ids:
            before = get_slot(sid).status
            if advance(sid, lead) != before:
                stats["advanced"] += 1
        return stats


def _config_only_channels(known: set[str]) -> list[str]:
    """In dry runs a channel may exist only as YAML (no OAuth yet)."""
    d = get_settings().config_dir
    return sorted(p.stem for p in d.glob("*.yaml") if p.stem not in known and not p.stem.startswith("_"))


def _is_active(cid: str) -> bool:
    try:
        return load_config(cid).active
    except FileNotFoundError:
        return False
