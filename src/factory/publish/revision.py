"""Telegram side of natural-language revisions.

The owner either replies to the review video with what to change, or taps "✏️ Tuzatish" and then just
writes (or taps a ready-made fix). The video is redone in the background — only the parts that depend
on the change — and sent back for review with a "what changed" list."""

from __future__ import annotations

import html
import json
import logging
import threading
import time

from factory.db import kv_get, kv_set
from factory.i18n import t
from factory.notify.telegram import TelegramClient, TelegramError
from factory.pipeline import Production, get_slot

log = logging.getLogger("factory")
WAIT_S = 30 * 60


def review_key(chat: str, message_id: int) -> str:
    return f"reviewmsg:{chat}:{message_id}"


def remember_review(chat: str, msg: dict | None, slot_id: str) -> None:
    if msg and msg.get("message_id"):
        kv_set(review_key(chat, msg["message_id"]), slot_id)


def _allowed(user, slot) -> bool:
    from factory.users import can_access_channel

    return user.status == "active" and (user.role == "admin" or can_access_channel(user, slot.channel_id))


def preset_buttons(slot_id: str, lang: str) -> list[list[tuple[str, str]]]:
    from factory.content.revise import PRESETS

    keys = list(PRESETS)
    return [
        [(t(PRESETS[k][0], lang), f"rv:{slot_id}:{k}") for k in keys[i : i + 2]]
        for i in range(0, len(keys), 2)
    ]


def handle_callback(user, arg: str) -> str:
    """rv:<slot>:0 = "✏️ Tuzatish" (ask what to change); rv:<slot>:<k> = a ready-made fix."""
    from factory.content.revise import PRESETS

    slot_id, _, k = arg.rpartition(":")
    try:
        slot = get_slot(slot_id)
    except KeyError:
        return "?"
    if not _allowed(user, slot):
        return "?"
    lang = user.language
    if slot.status != "review" or slot.approval == "approved":
        return t("intro_locked", lang)
    chat = str(user.telegram_id)
    if k == "0":
        kv_set(f"revise_wait:{chat}", json.dumps({"slot": slot_id, "until": time.time() + WAIT_S}))
        try:
            TelegramClient(chat_id=chat).send(t("n_revise_ask", lang), preset_buttons(slot_id, lang))
        except TelegramError as e:
            log.warning("tuzatish so'rovi yuborilmadi: %s", e)
        return "✏️"
    if k not in PRESETS:
        return "?"
    run_async(slot_id, chat, lang, text=t(PRESETS[k][0], lang), changes=PRESETS[k][1])
    return t("intro_working", lang)


def handle_text(user, msg: dict, text: str) -> bool:
    """A reply to the review video, or any text right after "✏️ Tuzatish" = a revision request."""
    if not text or text.startswith("/"):
        return False
    chat = str(msg["chat"]["id"])
    reply = msg.get("reply_to_message") or {}
    slot_id = kv_get(review_key(chat, reply["message_id"])) if reply.get("message_id") else ""
    if not slot_id:
        raw = kv_get(f"revise_wait:{chat}")
        if raw:
            w = json.loads(raw)
            if w.get("until", 0) > time.time():
                slot_id = w["slot"]
    if not slot_id:
        return False
    kv_set(f"revise_wait:{chat}", "")
    lang = user.language
    try:
        slot = get_slot(slot_id)
    except KeyError:
        return False
    tg = TelegramClient(chat_id=chat)
    if not _allowed(user, slot):
        return False
    if slot.status != "review" or slot.approval == "approved":
        tg.send(t("intro_locked", lang))
        return True
    run_async(slot_id, chat, lang, text=text[:1000])
    return True


def revise(slot_id: str, text: str, changes: list | None = None) -> dict:
    """Understand (unless changes are given) and apply. Returns {"applied": [...], "question": str}."""
    from factory.content import revise as rv

    prod = Production(get_slot(slot_id))
    question = ""
    if changes is None:
        plan = rv.understand(prod, text)
        changes, question = plan.get("changes") or [], plan.get("question") or ""
    applied = rv.apply(prod, changes, text) if changes else []
    return {"applied": applied, "question": "" if applied else question}


def run_async(slot_id: str, chat: str, lang: str, text: str, changes: list | None = None) -> None:
    from factory.content.revise import changes_text
    from factory.publish.approval import send_for_review

    tg = TelegramClient(chat_id=chat)

    def run() -> None:
        try:
            tg.send(t("n_revise_working", lang, text=html.escape(text[:300])))
            res = revise(slot_id, text, changes)
            if not res["applied"]:
                q = html.escape(res["question"]) or t("n_revise_unclear", lang)
                kv_set(f"revise_wait:{chat}", json.dumps({"slot": slot_id, "until": time.time() + WAIT_S}))
                tg.send("🤔 " + q, preset_buttons(slot_id, lang))
                return
            tg.send(t("n_revise_done", lang, changes=html.escape(changes_text(res["applied"], lang))))
            send_for_review(slot_id)
        except Exception as e:  # noqa: BLE001
            log.exception("revision %s", slot_id)
            tg.send(t("n_revise_failed", lang, error=html.escape(str(e)[:300])))

    threading.Thread(target=run, name=f"revise-{slot_id}", daemon=True).start()
