"""Review-message extras in Telegram: 🌐 dubbing into another language and ✂️ long video → Shorts."""

from __future__ import annotations

import html
import logging
import threading
import time

from factory.db import kv_get, kv_set
from factory.i18n import t
from factory.notify.telegram import TelegramClient, TelegramError
from factory.pipeline import get_slot

log = logging.getLogger("factory")
FLAGS = {"uz": "🇺🇿", "ru": "🇷🇺", "en": "🇬🇧", "tr": "🇹🇷", "kk": "🇰🇿", "de": "🇩🇪", "es": "🇪🇸", "fr": "🇫🇷"}


def review_row(slot_id: str, fmt: str, lang: str) -> list[tuple[str, str]]:
    from factory.content.dub import possible
    from factory.pipeline import Production

    try:
        can_dub = possible(Production(get_slot(slot_id)))
    except (KeyError, OSError):
        can_dub = False
    row = [(t("btn_dub", lang), f"db:{slot_id}:-")] if can_dub else []
    if fmt == "long":
        row.append((t("btn_shorts", lang), f"sh:{slot_id}"))
    return row


def _busy(key: str, ttl: int = 3600) -> bool:
    """A simple per-job lock so a double tap does not start the same job twice."""
    try:
        if time.time() - float(kv_get(key, "0") or 0) < ttl:
            return True
    except ValueError:
        pass
    kv_set(key, str(time.time()))
    return False


def _studio_url(pid: str) -> str | None:
    url = kv_get("panel_url")
    return f"{url.rsplit('/app', 1)[0]}/studio?p={pid}" if url else None


def handle_callback(user, action: str, arg: str) -> str:
    from factory.publish.flow import _allowed

    lang = user.language
    slot_id, _, code = arg.partition(":")
    slot = _allowed(user, slot_id)
    if not slot:
        return "?"
    tg = TelegramClient(chat_id=user.telegram_id)
    if action == "db":
        from factory.channel_config import load_config
        from factory.content.dub import languages_for
        from factory.media.voices import LANGUAGES

        own = load_config(slot.channel_id).language
        if code in ("", "-"):
            opts = languages_for(own)
            rows = [
                [(f"{FLAGS.get(c, '')} {LANGUAGES[c]}", f"db:{slot_id}:{c}") for c in opts[i : i + 3]]
                for i in range(0, len(opts), 3)
            ]
            tg.send(t("n_dub_pick", lang), rows)
            return "🌐"
        if code not in LANGUAGES or code == own:
            return "?"
        if _busy(f"dubbing:{slot_id}:{code}"):
            return t("dub_busy", lang)
        threading.Thread(target=_dub_job, args=(slot_id, code, tg, lang), daemon=True).start()
        return t("dub_working", lang)
    if action == "sh":
        if slot.format != "long":
            return "?"
        if _busy(f"shorting:{slot_id}"):
            return t("dub_busy", lang)
        threading.Thread(target=_shorts_job, args=(slot_id, user.id, tg, lang), daemon=True).start()
        return t("shorts_working", lang)
    return "?"


def _dub_job(slot_id: str, code: str, tg: TelegramClient, lang: str) -> None:
    from factory.content.dub import dub, dubs
    from factory.media.voices import LANGUAGES

    try:
        out = dub(slot_id, code)
        title = next((x["title"] for x in dubs(slot_id) if x["lang"] == code), "")
        tg.send_file(out, t("n_dub_done", lang, lang_name=LANGUAGES[code], title=html.escape(title)))
    except Exception as e:  # noqa: BLE001
        log.exception("dub %s %s", slot_id, code)
        try:
            tg.send(t("n_dub_failed", lang, err=html.escape(str(e)[:300])))
        except TelegramError:
            pass
    finally:
        kv_set(f"dubbing:{slot_id}:{code}", "0")


def _shorts_job(slot_id: str, owner_id: int, tg: TelegramClient, lang: str) -> None:
    from factory.content import repurpose

    try:
        out_dir, shorts = repurpose.from_slot(slot_id)
        p = repurpose.to_studio(owner_id, get_slot(slot_id).title or slot_id, out_dir, shorts)
        for s in shorts:
            tg.send_file(
                out_dir / s["file"],
                t("n_short_item", lang, n=s["n"], s=s["seconds"], hook=html.escape(s.get("hook", "")),
                  title=html.escape(s.get("title", ""))),
            )  # fmt: skip
        url = _studio_url(p["id"])
        tg.send(t("n_shorts_done", lang, n=len(shorts)), [[("🎬 Studio", url)]] if url else None)
    except Exception as e:  # noqa: BLE001
        log.exception("shorts %s", slot_id)
        try:
            tg.send(t("n_shorts_failed", lang, err=html.escape(str(e)[:300])))
        except TelegramError:
            pass
    finally:
        kv_set(f"shorting:{slot_id}", "0")
