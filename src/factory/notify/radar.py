"""Bot: /radar — the best topics right now with "🎬 make a video" buttons, and a refresh."""

from __future__ import annotations

import html
import logging
import threading

from factory.i18n import t
from factory.notify.telegram import TelegramClient, TelegramError
from factory.notify.videos import _channels, _panel, channel_name

log = logging.getLogger("factory")
TOP = 6
ICON = {"growing": "🔥", "gap": "💎", "proven": "♻️", "test": "🧪"}


def view(user, cid: str) -> tuple[str, list]:
    from factory.analysis.radar import cached

    lang = user.language
    r = cached(cid)
    rows: list = []
    if not r or not r.get("topics"):
        text = t("n_radar_empty", lang, name=html.escape(channel_name(cid)))
    else:
        lines = [
            t("n_radar_head", lang, name=html.escape(channel_name(cid)), at=r["at"][:16].replace("T", " "))
        ]
        for i, x in enumerate(r["topics"][:TOP], 1):
            icons = "".join(ICON[lb] for lb in x["labels"] if lb in ICON)
            lines.append(f"\n<b>{i}. {html.escape(x['phrase'])}</b> — {x['score']}/100 {icons}")
            if x.get("title"):
                lines.append(f"💡 {html.escape(x['title'])}")
        text = "\n".join(lines)
        btns = [(f"🎬 {i}", f"ra:{cid}:{i - 1}") for i in range(1, min(TOP, len(r["topics"])) + 1)]
        rows += [btns[:3], btns[3:]] if len(btns) > 3 else [btns]
    rows.append([("🔄 " + t("rd_refresh", lang), f"rr:{cid}")])
    if url := _panel(f"channel/{cid}/radar"):
        rows.append([("📱 " + t("lib_open_app", lang), url)])
    return text, [r for r in rows if r]


def send(user, cid: str | None = None) -> None:
    tg = TelegramClient(chat_id=str(user.telegram_id))
    chans = _channels(user)
    try:
        if not chans:
            tg.send(t("n_lib_nochan", user.language))
            return
        if cid is None and len(chans) > 1:
            tg.send(t("n_lib_pick", user.language), [[("📺 " + channel_name(c), f"rv0:{c}")] for c in chans])
            return
        text, rows = view(user, cid or chans[0])
        tg.send(text, rows)
    except TelegramError as e:
        log.warning("radar: %s", e)


def handle_callback(user, action: str, arg: str) -> str:
    """rv0:<cid> show · rr:<cid> refresh · ra:<cid>:<i> put topic i on the next planned slot."""
    from factory.analysis.radar import assign, cached, refresh
    from factory.timeutil import fmt_local

    parts = arg.split(":")
    cid, lang = parts[0], user.language
    if action == "rv0" and cid == "-":
        send(user)
        return "📡"
    if user.status != "active" or cid not in _channels(user):
        return "?"
    if action == "rv0":
        send(user, cid)
        return "📡"
    if action == "rr":
        tg = TelegramClient(chat_id=str(user.telegram_id))

        def run() -> None:
            try:
                refresh(cid)
                text, rows = view(user, cid)
                tg.send(text, rows)
            except Exception as e:  # noqa: BLE001
                log.exception("radar refresh %s", cid)
                tg.send(t("n_lib_failed", lang, error=html.escape(str(e)[:200])))

        threading.Thread(target=run, name=f"radar-{cid}", daemon=True).start()
        return "⏳ " + t("rd_running", lang)
    r = cached(cid) or {}
    try:
        x = r.get("topics", [])[int(parts[1])]
    except (IndexError, ValueError):
        return "?"
    slot = assign(cid, x["phrase"])
    if not slot:
        return t("no_free_slot", lang)
    return t("rd_assigned", lang, when=fmt_local(slot.publish_at))
