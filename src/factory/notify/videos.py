"""Bot: the channel's video library and a per-video analytics card.

/videos → (channel choice) → list with Short/Long filter, sort, pages → tap a video → a chart image
(retention + views by day) with the key numbers and AI takeaways, YouTube and Mini App buttons."""

from __future__ import annotations

import html
import logging
import threading

from factory.i18n import t
from factory.notify.telegram import TelegramClient, TelegramError

log = logging.getLogger("factory")
PAGE = 8


def nf(n: float | int | None) -> str:
    n = float(n or 0)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= div:
            return f"{n / div:.1f}".rstrip("0").rstrip(".") + suf
    return str(int(n))


def _channels(user) -> list[str]:
    from factory.users import channels_of

    return channels_of(user) if user.status == "active" else []


def channel_name(cid: str) -> str:
    from factory.db import Channel, session

    with session() as s:
        ch = s.get(Channel, cid)
        return (ch.title if ch and ch.title else "") or cid


def _panel(link: str) -> str:
    from factory.db import kv_get

    url = kv_get("panel_url")
    return url.split("#")[0] + "#" + link if url.startswith("https://") else ""


def list_view(user, cid: str, page: int = 0, opt: str = "an") -> tuple[str, list]:
    from factory.analysis.library import filtered, library

    lang = user.language
    fmt = {"a": "all", "s": "short", "l": "long"}.get(opt[:1], "all")
    sort = {"n": "new", "v": "views"}.get(opt[1:2], "new")
    lib = library(cid)
    vs = filtered(lib, fmt, sort)
    pages = max(1, (len(vs) + PAGE - 1) // PAGE)
    page = min(max(page, 0), pages - 1)
    name = channel_name(cid)
    shorts = sum(v["format"] == "short" for v in lib["videos"])
    text = t(
        "n_lib_head",
        lang,
        name=html.escape(name),
        n=len(lib["videos"]),
        s=shorts,
        l=len(lib["videos"]) - shorts,
    )
    rows: list = []
    for v in vs[page * PAGE : (page + 1) * PAGE]:
        icon = "📱" if v["format"] == "short" else "🎬"
        lock = "" if v["privacy"] == "public" else "🔒"
        rows.append([(f"{icon}{lock} {nf(v['views'])} · {v['title'][:40]}", f"yv:{cid}:{v['id']}")])
    if not vs:
        text += "\n\n" + t("n_lib_empty", lang)
    mark = lambda on, s: ("• " + s) if on else s  # noqa: E731
    rows.append(
        [
            (mark(fmt == "all", t("lib_all", lang)), f"yl:{cid}:0:a{opt[1:2] or 'n'}"),
            (mark(fmt == "short", "Shorts"), f"yl:{cid}:0:s{opt[1:2] or 'n'}"),
            (mark(fmt == "long", t("lib_long", lang)), f"yl:{cid}:0:l{opt[1:2] or 'n'}"),
        ]
    )
    rows.append(
        [
            (mark(sort == "new", "🆕 " + t("lib_new", lang)), f"yl:{cid}:0:{opt[:1] or 'a'}n"),
            (mark(sort == "views", "👁 " + t("lib_top", lang)), f"yl:{cid}:0:{opt[:1] or 'a'}v"),
        ]
    )
    if pages > 1:
        rows.append(
            [
                ("◀", f"yl:{cid}:{(page - 1) % pages}:{opt}"),
                (f"{page + 1}/{pages}", f"yl:{cid}:{page}:{opt}"),
                ("▶", f"yl:{cid}:{(page + 1) % pages}:{opt}"),
            ]
        )
    if url := _panel(f"channel/{cid}/library"):
        rows.append([("📱 " + t("lib_open_app", lang), url)])
    return text, rows


def send_list(
    user, cid: str | None = None, page: int = 0, opt: str = "an", message_id: int | None = None
) -> None:
    tg = TelegramClient(chat_id=str(user.telegram_id))
    chans = _channels(user)
    lang = user.language
    try:
        if not chans:
            tg.send(t("n_lib_nochan", lang))
            return
        if cid is None and len(chans) > 1:
            rows = [[("📺 " + channel_name(c), f"yl:{c}:0:an")] for c in chans]
            tg.send(t("n_lib_pick", lang), rows)
            return
        cid = cid or chans[0]
        if cid not in chans:
            return
        text, rows = list_view(user, cid, page, opt)
        if message_id:
            tg.edit_text(message_id, text, rows)
        else:
            tg.send(text, rows)
    except TelegramError as e:
        log.warning("library list: %s", e)
    except Exception as e:  # noqa: BLE001 - e.g. channel token expired
        log.exception("library list %s", cid)
        tg.send(t("n_lib_failed", lang, error=html.escape(str(e)[:200])))


def card_text(rep: dict, lang: str) -> str:
    from factory.analysis.library import source_name

    v, s = rep["video"], rep["stats"]
    lines = [
        f"<b>{html.escape(v['title'])}</b>",
        f"<i>{v['published_at'][:10]} · {v['duration_s']} s</i>",
        "",
    ]
    lines.append(
        f"👁 <b>{nf(s.get('views'))}</b>  👍 {nf(s.get('likes'))}  💬 {nf(s.get('comments'))}  "
        f"↗️ {nf(s.get('shares'))}  ➕ {s.get('subs', 0):+d}"
    )
    parts = [t("va_avg", lang, pct=s.get("avg_view_pct", 0), sec=s.get("avg_view_s", 0))]
    if s.get("kept_3s") is not None:
        parts.append(t("va_kept3", lang, pct=round(min(s["kept_3s"], 1) * 100)))
    lines.append(" · ".join(parts))
    extra = [t("va_48h", lang, n=nf(s.get("first48h")))]
    if s.get("vs_median") is not None:
        extra.append(t("va_vs_med", lang, x=s["vs_median"]))
    lines.append(" · ".join(extra))
    if s.get("traffic"):
        lines.append(
            "🚦 " + ", ".join(f"{source_name(x['type'], lang)} {x['pct']:g}%" for x in s["traffic"][:3])
        )
    if s.get("search_terms"):
        lines.append("🔎 " + ", ".join(html.escape(x["term"]) for x in s["search_terms"][:5]))
    lines += ["", "🧠 <b>" + t("va_takeaways", lang) + "</b>"]
    lines += [f"• {html.escape(x)}" for x in rep["takeaways"]]
    return "\n".join(lines)


def send_card(user, cid: str, vid: str, refresh: bool = False) -> None:
    def run() -> None:
        from factory.analysis.library import chart_png, report
        from factory.settings import get_settings

        tg = TelegramClient(chat_id=str(user.telegram_id))
        lang = user.language
        try:
            rep = report(cid, vid, lang=lang, refresh=refresh)
            out = get_settings().production_dir.parent / "charts"
            out.mkdir(parents=True, exist_ok=True)
            png = chart_png(rep, out / f"{vid}.png", lang)
            rows = [
                [
                    ("▶️ YouTube", f"url:https://youtu.be/{vid}"),
                    ("🔄 " + t("lib_refresh", lang), f"yr:{cid}:{vid}"),
                ],
                [("◀ " + t("lib_back", lang), f"yl:{cid}:0:an")],
            ]
            if url := _panel(f"yt/{cid}/{vid}"):
                rows[1].insert(0, ("📱 " + t("lib_open_app", lang), url))
            text = card_text(rep, lang)
            if len(text) <= 1024:
                tg.send_file(png, text, rows)
            else:
                tg.send_file(png, f"<b>{html.escape(rep['video']['title'])}</b>")
                tg.send(text, rows)
        except Exception as e:  # noqa: BLE001
            log.exception("video card %s", vid)
            tg.send(t("n_lib_failed", lang, error=html.escape(str(e)[:200])))

    threading.Thread(target=run, name=f"vcard-{vid}", daemon=True).start()


def handle_callback(user, action: str, arg: str, cq: dict) -> str:
    """yl:<cid>:<page>:<opt> list · yv:<cid>:<vid> card · yr:<cid>:<vid> card refreshed."""
    if user.status != "active":
        return "?"
    parts = arg.split(":")
    cid = parts[0]
    if action == "yl" and cid == "-":  # "📚 Videolarim" button: channel choice / the only channel
        send_list(user)
        return "📚"
    if cid not in _channels(user):
        return "?"
    if action == "yl":
        page = int(parts[1]) if len(parts) > 1 and parts[1].lstrip("-").isdigit() else 0
        opt = parts[2] if len(parts) > 2 else "an"
        mid = (cq.get("message") or {}).get("message_id") if (cq.get("message") or {}).get("text") else None
        send_list(user, cid, page, opt, message_id=mid)
        return "📚"
    if len(parts) < 2:
        return "?"
    send_card(user, cid, parts[1], refresh=action == "yr")
    return "⏳ " + t("lib_loading", user.language)
