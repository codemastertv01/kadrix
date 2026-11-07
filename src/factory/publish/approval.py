"""Telegram approval: Approve / Regenerate / Skip."""

import json
import logging
import shutil
from datetime import timedelta

from factory.db import kv_get
from factory.notify.telegram import TelegramClient, TelegramError
from factory.pipeline import get_slot, save_slot, slot_dir
from factory.timeutil import fmt_local, utcnow

log = logging.getLogger("factory")
ACTIONS = {"ap": "approved", "rg": "regenerate", "sk": "skipped"}


def send_for_review(slot_id: str) -> None:
    slot = get_slot(slot_id)
    d = slot_dir(slot_id)
    meta = json.loads((d / "package.json").read_text("utf-8"))["metadata"]
    qa = json.loads((d / "qa.json").read_text("utf-8"))
    caption = (
        f"🎬 <b>{meta['title']}</b>\n{slot.channel_id} · {slot.format} · "
        f"{fmt_local(slot.publish_at)} (Toshkent)\nQA: {'✅' if qa['pass'] else '❌'}\n"
        f"Javob kutiladi: {fmt_local(slot.publish_at - timedelta(hours=1))} gacha"
    )
    buttons = [
        [("✅ Tasdiqlash", f"ap:{slot_id}"), ("🔁 Qayta", f"rg:{slot_id}"), ("⏭ O'tkazish", f"sk:{slot_id}")]
    ]

    panel_url = kv_get("panel_url")
    if panel_url:
        buttons.append([("📱 Panelda ochish", panel_url)])
    from factory.users import owner_chat

    tg = TelegramClient(chat_id=owner_chat(slot.channel_id))
    try:
        tg.send_file(d / "final.mp4", caption, buttons)
        tg.send_file(d / "thumbnail.jpg", "Thumbnail · tavsif:\n" + meta["description"][:800])
    except TelegramError as e:
        log.warning("review yuborilmadi: %s", e)
    slot.approval = "pending"
    slot.approval_sent_at = utcnow()
    slot.status = "review"
    save_slot(slot)


def apply_decision(slot_id: str, decision: str) -> str:
    slot = get_slot(slot_id)
    if decision == "regenerate":
        d = slot_dir(slot_id)
        n = len(list(d.parent.glob(f"{slot_id}.old*")))
        shutil.move(str(d), str(d.parent / f"{slot_id}.old{n + 1}"))
        slot.step, slot.status, slot.approval, slot.attempts = "", "planned", "", 0
    elif decision == "skipped":
        slot.status, slot.approval = "skipped", "skipped"
    else:
        slot.approval = "approved"
    save_slot(slot)
    return decision


def poll_telegram() -> int:
    """Run-due tick fallback: process bot updates only when the panel's bot loop is not running."""
    from factory.bot import bot_alive, poll_once

    tg = TelegramClient(chat_id="")
    if not tg.token or bot_alive():
        return 0
    try:
        return poll_once(tg, timeout=0)
    except TelegramError as e:
        log.warning("telegram updates: %s", e)
        return 0
