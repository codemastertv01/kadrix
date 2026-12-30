"""Telegram bot: registration, language, approvals, admin actions. Long-polls inside the panel process."""

import html
import logging
import threading
import time
from typing import Any

from factory.db import kv_get, kv_set
from factory.i18n import languages, t
from factory.notify.telegram import TelegramClient, TelegramError
from factory.users import (
    admin_chats,
    can_access_channel,
    find_by_telegram,
    get_or_create,
    get_user,
    update_user,
)

log = logging.getLogger("factory")
HEARTBEAT_KEY = "bot_heartbeat"


def bot_alive() -> bool:
    try:
        return time.time() - float(kv_get(HEARTBEAT_KEY, "0") or 0) < 90
    except ValueError:
        return False


def _send(chat_id: str, text: str, buttons: list[list[tuple[str, str]]] | None = None) -> None:
    try:
        TelegramClient(chat_id=chat_id).send(text, buttons)
    except TelegramError as e:
        log.warning("bot send %s: %s", chat_id, e)


def _panel_row(lang: str) -> list[list[tuple[str, str]]]:
    url = kv_get("panel_url")
    if not url:
        return []
    studio = url.rsplit("/app", 1)[0] + "/studio"
    return [
        [("📱 " + t("bot_open_panel", lang), url), ("🎬 " + t("nav_studio", lang), studio)],
        [("📚 " + t("lib_btn", lang), "yl:-"), ("📡 " + t("rd_title", lang), "rv0:-")],
    ]


def announce_panel() -> int:
    """After a restart the tunnel URL changes and buttons in old messages point to a dead address.
    Send admins one fresh message with working Panel/Studio buttons and remove the previous one."""
    sent = 0
    for chat in admin_chats():
        u = find_by_telegram(chat)
        lang = u.language if u else "uz"
        row = _panel_row(lang)
        if not row:
            return 0
        tg = TelegramClient(chat_id=chat)
        old = kv_get(f"panel_msg:{chat}")
        if old:
            try:
                tg._call("deleteMessage", {"chat_id": chat, "message_id": int(old)})
            except (TelegramError, ValueError):
                pass  # older than 48 h or already deleted: Telegram refuses, nothing to do
        try:
            msg = tg.send(t("bot_panel_moved", lang), row)
        except TelegramError as e:
            log.warning("announce panel %s: %s", chat, e)
            continue
        if msg:
            kv_set(f"panel_msg:{chat}", str(msg["message_id"]))
            sent += 1
    return sent


def notify_user(telegram_id: str, key: str, with_panel: bool = False, **fmt: Any) -> None:
    u = find_by_telegram(telegram_id)
    lang = u.language if u else "uz"
    _send(telegram_id, t(key, lang, **fmt), _panel_row(lang) if with_panel else None)


def notify_admins(text_key: str, buttons: list[list[tuple[str, str]]] | None = None, **fmt: Any) -> None:
    for chat in admin_chats():
        u = find_by_telegram(chat)
        _send(chat, t(text_key, u.language if u else "uz", **fmt), buttons)


def _lang_buttons() -> list[list[tuple[str, str]]]:
    return [[(x["name"], f"lang:{x['code']}") for x in languages()]]


# ---------------------------------------------------------------- handlers
def handle_message(msg: dict[str, Any]) -> None:
    chat = msg.get("chat", {})
    if chat.get("type") != "private" or "from" not in msg:
        return
    user, created = get_or_create(msg["from"])
    text = (msg.get("text") or "").strip()
    if user.status == "blocked":
        _send(user.telegram_id, t("bot_blocked", user.language))
        return
    if created:
        _send(user.telegram_id, t("bot_choose_lang", user.language), _lang_buttons())
        if user.status == "pending":
            uname = f"@{user.username}" if user.username else ""
            notify_admins(
                "bot_new_user",
                [[("✅", f"ua:{user.id}"), ("⛔", f"ub:{user.id}")]],
                name=user.first_name,
                username=uname,
                id=user.telegram_id,
            )
        return
    if user.status == "active":
        from factory.publish.flow import handle_clip_message

        if handle_clip_message(user, msg):
            return
        from factory.publish.flow import handle_prompt_reply

        if handle_prompt_reply(user, msg, text):
            return
        from factory.publish.paid import handle_text as paid_text

        if paid_text(user, msg, text):
            return
        from factory.publish.revision import handle_text as revision_text

        if revision_text(user, msg, text):
            return
        if _character_reply(user, msg, text):
            return
    if user.status == "active" and (
        text.split("@")[0] in ("/videos", "/videolar", "/video") or text.startswith("📚")
    ):
        from factory.notify.videos import send_list

        send_list(user)
        return
    if user.status == "active" and text.split("@")[0] in ("/radar", "/trend", "/mavzu"):
        from factory.notify.radar import send as radar_send

        radar_send(user)
        return
    if text.startswith("/lang"):
        _send(user.telegram_id, t("bot_choose_lang", user.language), _lang_buttons())
        return
    _welcome(user)


def _character_reply(user, msg: dict[str, Any], text: str) -> bool:
    """After the channel study the bot asks for a character image and voice; store the answers."""
    from factory.analysis import dna
    from factory.channel_config import load_config, save_config

    chat = str(msg["chat"]["id"])
    photo = (msg.get("photo") or [None])[-1] or (
        msg.get("document") if (msg.get("document") or {}).get("mime_type", "").startswith("image/") else None
    )
    cid = kv_get(f"await_ref:{chat}")
    if photo and cid:
        tmp = dna.work_dir(cid) / f"_owner_ref_{photo['file_id'][-10:]}"
        try:
            TelegramClient(chat_id=chat).download_file(photo["file_id"], tmp)
            n = dna.save_owner_ref(cid, tmp)
        except Exception as e:  # noqa: BLE001
            log.warning("ref rasm saqlanmadi: %s", e)
            return False
        _send(chat, t("n_ref_saved", user.language, n=n))
        return True
    cid = kv_get(f"await_voice:{chat}")
    if cid and text and not text.startswith("/"):
        cfg = load_config(cid)
        silent = text.strip().lower().strip(".!") in (
            "gapirmaydi",
            "silent",
            "не говорит",
            "yo'q",
            "нет",
            "no",
        )
        cfg.character_voice = "" if silent else text[:200]
        save_config(cfg)
        try:
            from factory import characters

            card = characters.main(cid)
            characters.save(cid, {"voice": cfg.character_voice}, card["id"])
        except Exception as e:  # noqa: BLE001
            log.warning("personaj ovozi kartaga yozilmadi: %s", e)
        kv_set(f"await_voice:{chat}", "")
        _send(chat, t("n_voice_saved", user.language, voice=html.escape(cfg.character_voice or text[:40])))
        return True
    return False


def _welcome(user) -> None:
    lang = user.language
    body = t("bot_welcome", lang, name=user.first_name or "")
    if user.status == "pending":
        body += "\n\n" + t("bot_pending", lang)
    _send(user.telegram_id, body, _panel_row(lang) if user.status == "active" else None)


def handle_callback(cq: dict[str, Any], tg: TelegramClient) -> str:
    from factory.publish.approval import ACTIONS, apply_decision

    user, _ = get_or_create(cq["from"])
    data = cq.get("data", "")
    action, _, arg = data.partition(":")
    answer = ""
    if user.status == "blocked":
        answer = t("bot_blocked", user.language)
    elif action == "lang" and arg in {x["code"] for x in languages()}:
        user = update_user(user.id, language=arg)
        answer = t("bot_lang_set", arg)
        _welcome(user)
    elif action in ("pv", "pi", "pt", "pu", "pd"):
        from factory.publish.flow import handle_prompt_callback

        answer = handle_prompt_callback(user, action, arg, cq)
    elif action in ("pq", "px"):
        from factory.publish.paid import handle_callback as paid_callback

        answer = paid_callback(user, action, arg)
    elif action in ("db", "sh"):
        from factory.publish.extras import handle_callback as extras_callback

        answer = extras_callback(user, action, arg)
    elif action in ("rv0", "rr", "ra"):
        from factory.notify.radar import handle_callback as radar_callback

        answer = radar_callback(user, action, arg)
    elif action in ("yl", "yv", "yr"):
        from factory.notify.videos import handle_callback as videos_callback

        answer = videos_callback(user, action, arg, cq)
    elif action == "rv":
        from factory.publish.revision import handle_callback as revision_callback

        answer = revision_callback(user, arg)
    elif action in ("ci", "so"):
        from factory.publish.approval import handle_review_extra

        answer = handle_review_extra(user, action, arg)
    elif action in ACTIONS:
        from factory.pipeline import get_slot

        try:
            slot = get_slot(arg)
            if user.status == "active" and can_access_channel(user, slot.channel_id):
                apply_decision(arg, ACTIONS[action])
                answer = {
                    "ap": t("approved_toast", user.language),
                    "rg": t("regen_toast", user.language),
                    "sk": t("skipped_toast", user.language),
                }[action]
        except KeyError:
            answer = "?"
    elif action in ("ua", "ub", "em") and user.role == "admin":
        target = get_user(int(arg))
        if action == "ua":
            update_user(target.id, status="active")
            notify_user(target.telegram_id, "bot_activated", with_panel=True)
            answer = "✅ " + (target.first_name or target.telegram_id)
        elif action == "ub":
            update_user(target.id, status="blocked")
            answer = "⛔ " + (target.first_name or target.telegram_id)
        else:
            notify_user(target.telegram_id, "bot_email_added", with_panel=True)
            answer = "📧 ✅"
    try:
        tg.answer_callback(cq["id"], answer or "—")
    except TelegramError:
        pass
    return answer


def process_updates(updates: list[dict[str, Any]], tg: TelegramClient) -> int:
    n = 0
    for u in updates:
        try:
            if "message" in u:
                handle_message(u["message"])
            elif "callback_query" in u:
                handle_callback(u["callback_query"], tg)
            n += 1
        except Exception:  # noqa: BLE001 - one bad update must not stop the bot
            log.exception("bot update %s", u.get("update_id"))
    return n


def poll_once(tg: TelegramClient, timeout: int = 25) -> int:
    offset = int(kv_get("tg_offset", "0") or 0)
    updates = tg.get_updates(offset, kinds=("message", "callback_query"), timeout=timeout)
    if updates:
        kv_set("tg_offset", str(max(u["update_id"] for u in updates) + 1))
    kv_set(HEARTBEAT_KEY, str(time.time()))
    return process_updates(updates, tg)


def run_forever(stop: threading.Event | None = None) -> None:
    tg = TelegramClient(chat_id="")
    if not tg.token:
        log.info("bot: TELEGRAM_BOT_TOKEN yo'q, bot ishga tushmadi")
        return
    while not (stop and stop.is_set()):
        try:
            poll_once(tg)
        except TelegramError as e:
            log.warning("bot poll: %s", e)
            time.sleep(5)
        except Exception:  # noqa: BLE001
            log.exception("bot loop")
            time.sleep(5)


def start_background() -> threading.Thread:
    th = threading.Thread(target=run_forever, name="telegram-bot", daemon=True)
    th.start()
    return th
