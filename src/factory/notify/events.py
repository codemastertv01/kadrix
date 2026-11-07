"""Event notifications in the channel owner's language, with a deep link into the panel.

Every message text is an i18n key `n_<event>` (editable in Admin → Texts)."""

import html
import logging
from typing import Any

from factory.db import kv_get
from factory.i18n import t
from factory.notify.telegram import TelegramClient

log = logging.getLogger("factory")


def owner_lang(channel_id: str | None) -> str:
    from factory.users import channel_owner, owner_admin

    try:
        u = channel_owner(channel_id) if channel_id else None
        return (u or owner_admin()).language or "uz"
    except Exception:  # noqa: BLE001 - DB not ready -> default language
        return "uz"


def channel_name(channel_id: str) -> str:
    from factory.channel_config import load_config

    try:
        return load_config(channel_id).name or channel_id
    except FileNotFoundError:
        return channel_id


def panel_button(lang: str, link: str | None) -> list[list[tuple[str, str]]] | None:
    url = kv_get("panel_url")
    if not url or link is None:
        return None
    return [[(t("btn_open_panel", lang), url.split("#")[0] + ("#" + link if link else ""))]]


def render(event: str, channel_id: str | None, **fmt: Any) -> tuple[str, str]:
    lang = owner_lang(channel_id)
    if channel_id:
        fmt.setdefault("name", html.escape(channel_name(channel_id)))
    return lang, t("n_" + event, lang, **fmt)


def notify_event(channel_id: str | None, event: str, panel_link: str | None = None, **fmt: Any) -> None:
    """Send `n_<event>` to the channel owner (or platform owner). Never raises."""
    from factory.users import owner_chat

    try:
        lang, text = render(event, channel_id, **fmt)
        chat = owner_chat(channel_id) if channel_id else None
        TelegramClient(chat_id=chat).send(text, panel_button(lang, panel_link))
    except Exception as e:  # noqa: BLE001
        log.warning("bildirishnoma yuborilmadi (%s): %s", event, e)
