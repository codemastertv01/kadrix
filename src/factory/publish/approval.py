"""Telegram approval: Approve / Regenerate / Skip."""

import html
import json
import logging
import shutil
from datetime import timedelta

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
    from factory.i18n import t
    from factory.notify.events import owner_lang, panel_button, render
    from factory.users import owner_chat

    lang, caption = render(
        "review",
        slot.channel_id,
        title=html.escape(meta["title"]),
        fmt=slot.format,
        when=fmt_local(slot.publish_at),
        qa="✅" if qa["pass"] else "❌",
        deadline=fmt_local(slot.publish_at - timedelta(hours=1)),
    )
    lang = owner_lang(slot.channel_id)
    buttons = [
        [
            (t("btn_approve", lang), f"ap:{slot_id}"),
            (t("btn_regen", lang), f"rg:{slot_id}"),
            (t("btn_skip", lang), f"sk:{slot_id}"),
        ]
    ]
    from factory.pipeline import Production

    intro_on = Production(slot).intro_wanted()
    buttons.append(
        [
            (t("btn_intro_on" if intro_on else "btn_intro_off", lang), f"ci:{slot_id}"),
            (t("btn_open_studio", lang), f"so:{slot_id}"),
        ]
    )
    buttons.append([(t("btn_revise", lang), f"rv:{slot_id}:0")])
    from factory.publish.extras import review_row
    from factory.publish.paid import button as paid_button

    extra = review_row(slot_id, slot.format, lang)
    vo = paid_button(slot_id, "vo", lang)
    rows = [extra + [vo]] if vo and len(extra) < 2 else [extra, [vo] if vo else []]
    buttons += [r for r in rows if r]
    buttons += panel_button(lang, f"slot/{slot_id}") or []
    tg = TelegramClient(chat_id=owner_chat(slot.channel_id))
    try:
        from factory.publish.revision import remember_review

        remember_review(str(tg.chat_id), tg.send_file(d / "final.mp4", caption, buttons), slot_id)
        remember_review(
            str(tg.chat_id),
            tg.send_file(
                d / "thumbnail.jpg", t("n_review_thumb", lang, desc=html.escape(meta["description"][:800]))
            ),
            slot_id,
        )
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


def handle_review_extra(user, action: str, slot_id: str) -> str:
    """ci = toggle the 0.4 s cover at the start (re-sends the preview); so = open the video in Studio."""
    import threading

    from factory.db import kv_get
    from factory.i18n import t
    from factory.pipeline import Production
    from factory.users import can_access_channel

    lang = user.language
    try:
        slot = get_slot(slot_id)
    except KeyError:
        return "?"
    if user.status != "active" or not (user.role == "admin" or can_access_channel(user, slot.channel_id)):
        return "?"
    tg = TelegramClient(chat_id=user.telegram_id)
    if action == "ci":
        if slot.status != "review":
            return t("intro_locked", lang)
        prod = Production(slot)
        on = not prod.intro_wanted()

        def run() -> None:
            try:
                prod.set_intro(on)
                send_for_review(slot_id)
            except Exception as e:  # noqa: BLE001
                log.exception("intro toggle %s", slot_id)
                tg.send(f"⚠️ <code>{html.escape(str(e)[:200])}</code>")

        threading.Thread(target=run, name=f"intro-{slot_id}", daemon=True).start()
        return t("intro_working", lang)
    from factory.studio.importer import from_slot

    try:
        p = from_slot(slot_id, user.id)
    except Exception as e:  # noqa: BLE001
        log.exception("studio import %s", slot_id)
        return f"⚠️ {str(e)[:150]}"
    base = (kv_get("panel_url") or "").rsplit("/app", 1)[0]
    url = f"{base}/studio?p={p['id']}"
    try:
        if url.startswith("https://"):
            tg.send(
                t("n_studio_ready", lang, title=html.escape(p["name"])), [[(t("btn_open_studio", lang), url)]]
            )
        else:
            tg.send(t("n_studio_ready", lang, title=html.escape(p["name"])) + f"\n{html.escape(url)}")
    except TelegramError as e:
        log.warning("studio havolasi yuborilmadi: %s", e)
    return "🎬"
