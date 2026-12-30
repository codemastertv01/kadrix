"""Google Flow hand-off: the agent writes scene prompts, the owner makes the clips in Flow
(their Gemini subscription) and sends them back to the bot or the panel; the agent finishes the video."""

import html
import json
import logging
import threading
from pathlib import Path

from factory.db import kv_get, kv_set
from factory.i18n import t
from factory.notify.events import owner_lang, panel_button, render
from factory.notify.telegram import TelegramClient, TelegramError
from factory.pipeline import Production, flow_clip, get_slot, slot_dir
from factory.timeutil import fmt_local

log = logging.getLogger("factory")
MAX_TG_BYTES = 20 * 1024 * 1024


def _map_key(chat: str, message_id: int) -> str:
    return f"flowmsg:{chat}:{message_id}"


def _ctx(slot_id: str) -> dict:
    return Production(get_slot(slot_id)).ctx


def scene_body(pack: dict, sc: dict, total: int, lang: str, critique: str = "") -> str:
    from factory.content.prompts import current, version

    n = sc["n"]
    action = f"<i>{html.escape(sc['action'][:300])}</i>\n" if sc.get("action") else ""
    body = t(
        "n_pack_scene",
        lang,
        n=n,
        total=total,
        dur=f"{float(sc['duration_s']):g}",
        action=action,
        vv=version(pack, f"video:{n}"),
        iv=version(pack, f"image:{n}"),
        video=html.escape(current(pack, f"video:{n}")[:1600]),
        image=html.escape(current(pack, f"image:{n}")[:1200]),
    )
    return body + (f"\n\n💬 <i>{html.escape(critique[:400])}</i>" if critique else "")


def thumb_body(pack: dict, lang: str, critique: str = "") -> str:
    from factory.content.prompts import current, version

    body = t(
        "n_pack_thumb", lang, v=version(pack, "thumb"), prompt=html.escape(current(pack, "thumb")[:1600])
    )
    return body + (f"\n\n💬 <i>{html.escape(critique[:400])}</i>" if critique else "")


def scene_buttons(slot_id: str, n: int, lang: str) -> list[list[tuple[str, str]]]:
    return [
        [(t("btn_pv", lang), f"pv:{slot_id}:{n}"), (t("btn_pi", lang), f"pi:{slot_id}:{n}")],
        [(t("btn_like", lang), f"pu:{slot_id}:{n}"), (t("btn_dislike", lang), f"pd:{slot_id}:{n}")],
    ]


def thumb_buttons(slot_id: str, lang: str) -> list[list[tuple[str, str]]]:
    return [[(t("btn_pt", lang), f"pt:{slot_id}:0")]]


def send_flow_request(slot_id: str, scenes: list[int]) -> None:
    """Intro, the brief, character reference frames, one message per scene (video + start-frame prompt with
    🔄/👍/👎 buttons; a text reply rewrites it) and the thumbnail prompt."""
    from factory.characters import ref_images
    from factory.content.prompts import make_pack
    from factory.users import owner_chat

    slot = get_slot(slot_id)
    d = slot_dir(slot_id)
    sb = json.loads((d / "storyboard.json").read_text("utf-8"))
    by_n = {sc["n"]: sc for sc in sb["scenes"]}
    chat = owner_chat(slot.channel_id)
    lang = owner_lang(slot.channel_id)
    tg = TelegramClient(chat_id=chat)
    idea = json.loads((d / "idea.json").read_text("utf-8"))
    title = idea["ideas"][idea["best"]]["title"]
    pack = make_pack(_ctx(slot_id), sb, d, lang)
    try:
        _, intro = render(
            "flow_request",
            slot.channel_id,
            title=html.escape(title),
            n=len(scenes),
            when=fmt_local(slot.publish_at),
            aspect="9:16" if slot.format == "short" else "16:9",
        )
        from factory.publish.paid import button as paid_button

        paid = [b for b in (paid_button(slot_id, "veo", lang), paid_button(slot_id, "img", lang)) if b]
        rows = ([paid] if paid else []) + (panel_button(lang, f"slot/{slot_id}") or [])
        m = tg.send(intro + "\n\n" + t("n_pack_hint", lang), rows or None)
        if m:
            kv_set(_map_key(chat, m["message_id"]), json.dumps({"slot": slot_id}))
        b = pack["brief"]
        tg.send(t("n_pack_brief", lang, **{k: html.escape(str(b.get(k, ""))) for k in b}))
        for i, ref in enumerate(ref_images(slot.channel_id), 1):
            tg.send_file(ref, t("n_flow_ref", lang, i=i))
        for n in scenes:
            m = tg.send(scene_body(pack, by_n[n], len(by_n), lang), scene_buttons(slot_id, n, lang))
            if m:
                kv_set(_map_key(chat, m["message_id"]), json.dumps({"slot": slot_id, "n": n}))
        m = tg.send(thumb_body(pack, lang), thumb_buttons(slot_id, lang))
        if m:
            kv_set(_map_key(chat, m["message_id"]), json.dumps({"slot": slot_id, "thumb": True}))
        kv_set(f"flowlast:{chat}", slot_id)
    except TelegramError as e:
        log.warning("flow so'rovi yuborilmadi: %s", e)


# ------------------------------------------------------------------ 🔄 stronger / 👍 / 👎 / reply notes
IMAGE_PREFIXES = ("rasm", "image", "img", "изоб", "картин", "фото", "photo")


def _rewrite_async(slot_id: str, key: str, note: str, chat: str, message_id: int, lang: str) -> None:
    """Rewrite one prompt in the background and edit the Telegram message in place."""
    from factory.content.prompts import load_pack, regenerate

    tg = TelegramClient(chat_id=chat)

    def run() -> None:
        d = slot_dir(slot_id)
        try:
            pack, critique = regenerate(d, _ctx(slot_id), key, note)
        except Exception as e:  # noqa: BLE001
            log.exception("prompt rewrite %s %s", slot_id, key)
            tg.send(t("n_pack_failed", lang) + f"\n<code>{html.escape(str(e)[:200])}</code>")
            return
        try:
            if key == "thumb":
                tg.edit_text(message_id, thumb_body(pack, lang, critique), thumb_buttons(slot_id, lang))
            else:
                n = int(key.split(":")[1])
                sb = json.loads((d / "storyboard.json").read_text("utf-8"))
                sc = next(s for s in sb["scenes"] if s["n"] == n)
                tg.edit_text(
                    message_id,
                    scene_body(pack, sc, len(sb["scenes"]), lang, critique),
                    scene_buttons(slot_id, n, lang),
                )
        except TelegramError as e:
            log.warning("prompt xabari yangilanmadi: %s", e)
            pack = load_pack(d) or pack

    threading.Thread(target=run, name=f"prompt-{slot_id}", daemon=True).start()


def _allowed(user, slot_id: str):
    from factory.users import can_access_channel

    try:
        slot = get_slot(slot_id)
    except KeyError:
        return None
    if user.status != "active" or not (user.role == "admin" or can_access_channel(user, slot.channel_id)):
        return None
    return slot


def handle_prompt_callback(user, action: str, arg: str, cq: dict) -> str:
    """pv/pi/pt = rewrite video/image/thumbnail prompt; pu/pd = like/dislike the scene's prompts."""
    from factory.content.prompts import rate

    slot_id, _, n_s = arg.partition(":")
    slot = _allowed(user, slot_id)
    if not slot or not n_s.isdigit():
        return "?"
    n, lang = int(n_s), user.language
    msg = cq.get("message") or {}
    chat, mid = str((msg.get("chat") or {}).get("id", "")), msg.get("message_id")
    if action in ("pu", "pd"):
        for kind in ("video", "image"):
            rate(slot_dir(slot_id), slot.channel_id, f"{kind}:{n}", good=action == "pu")
        return t("pack_liked" if action == "pu" else "pack_disliked", lang)
    key = "thumb" if action == "pt" else f"{'video' if action == 'pv' else 'image'}:{n}"
    if chat and mid:
        _rewrite_async(slot_id, key, "", chat, mid, lang)
    return t("pack_working", lang)


def handle_prompt_reply(user, msg: dict, text: str) -> bool:
    """A text reply to a scene/thumbnail message = "change it like this" → rewrite with that note."""
    reply = msg.get("reply_to_message") or {}
    if not text or text.startswith("/") or not reply.get("message_id"):
        return False
    chat = str(msg["chat"]["id"])
    raw = kv_get(_map_key(chat, reply["message_id"]))
    target = json.loads(raw) if raw else None
    if not target or not (target.get("n") or target.get("thumb")):
        return False
    if not _allowed(user, target["slot"]):
        return False
    note = text.strip()
    if target.get("thumb"):
        key = "thumb"
    else:
        low = note.lower()
        kind = "image" if low.startswith(IMAGE_PREFIXES) else "video"
        if kind == "image":
            note = note.split(":", 1)[1].strip() if ":" in note else note
        key = f"{kind}:{target['n']}"
    TelegramClient(chat_id=chat).send(t("pack_working", user.language))
    _rewrite_async(target["slot"], key, note, chat, reply["message_id"], user.language)
    return True


def save_clip(slot_id: str, n: int | None, data_path: Path) -> tuple[int, list[int]]:
    """Store an uploaded clip for scene n (or the next missing scene). Returns (n, still missing)."""
    prod = Production(get_slot(slot_id))
    need, missing = prod.flow_status()
    if not need:
        raise ValueError("no_flow_scenes")
    if n is None or n not in need:
        if not missing:
            raise ValueError("all_received")
        n = missing[0]
    dest = flow_clip(prod.dir, n)
    dest.parent.mkdir(parents=True, exist_ok=True)
    data_path.replace(dest)
    (prod.dir / "clips" / f"norm_{n:02d}.mp4").unlink(missing_ok=True)  # re-upload replaces the scene
    _, missing = prod.flow_status()
    if not missing:
        resume_async(slot_id)
    return n, missing


def resume_async(slot_id: str) -> None:
    """All clips are in: finish the video now (run-due would also pick it up within 10 minutes)."""

    def run() -> None:
        from factory.orchestrator import AlreadyRunning, advance, run_lock

        try:
            with run_lock():
                advance(slot_id)
        except AlreadyRunning:
            log.info("run-due band: %s keyingi tekshiruvda davom etadi", slot_id)
        except Exception:  # noqa: BLE001
            log.exception("flow resume %s", slot_id)

    threading.Thread(target=run, name=f"flow-{slot_id}", daemon=True).start()


def handle_clip_message(user, msg: dict) -> bool:
    """Bot: a video sent by the owner. Returns True when the message was a clip (handled)."""
    from factory.users import can_access_channel

    media = msg.get("video") or (
        msg.get("document") if (msg.get("document") or {}).get("mime_type", "").startswith("video/") else None
    )
    if not media:
        return False
    chat = str(msg["chat"]["id"])
    lang = user.language
    tg = TelegramClient(chat_id=chat)
    target = None
    reply = msg.get("reply_to_message") or {}
    if reply.get("message_id"):
        raw = kv_get(_map_key(chat, reply["message_id"]))
        target = json.loads(raw) if raw else None
    if not target and kv_get(f"flowlast:{chat}"):
        target = {"slot": kv_get(f"flowlast:{chat}")}
    caption = (msg.get("caption") or "").strip()
    n = int(caption) if caption.isdigit() else (target or {}).get("n")
    if n is None:
        n = scene_from_name(media.get("file_name") or "")
    try:
        slot = get_slot(target["slot"]) if target else None
    except Exception:  # noqa: BLE001
        slot = None
    if (
        not slot
        or slot.status not in ("awaiting", "producing", "planned")
        or not (user.role == "admin" or can_access_channel(user, slot.channel_id))
    ):
        tg.send(t("n_flow_noslot", lang))
        return True
    if (media.get("file_size") or 0) > MAX_TG_BYTES:
        tg.send(t("n_flow_toobig", lang), panel_button(lang, f"slot/{slot.id}"))
        return True
    tmp = slot_dir(slot.id) / "clips" / f"_upload_{media['file_id'][-12:]}.mp4"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        tg.download_file(media["file_id"], tmp)
        got, missing = save_clip(slot.id, n, tmp)
    except (TelegramError, ValueError) as e:
        tmp.unlink(missing_ok=True)
        tg.send(t("n_flow_noslot", lang) + f"\n<code>{html.escape(str(e))}</code>")
        return True
    need, _ = Production(slot).flow_status()
    if missing:
        tg.send(
            t(
                "n_flow_got",
                lang,
                n=got,
                have=len(need) - len(missing),
                total=len(need),
                next=missing[0],
                missing=", ".join(map(str, missing)),
            )
        )
    else:
        tg.send(t("n_flow_done", lang, total=len(need)))
    return True


def scene_from_name(name: str) -> int | None:
    """Scene number from an uploaded file name: '3.mp4', 'scene_03.mov', 'sahna-3 (1).mp4' -> 3.
    Names with several numbers (dates, camera ids) are ambiguous -> None."""
    import re

    stem = re.sub(r"\s*\(\d+\)$", "", Path(name).stem)  # browser duplicate suffix "(1)"
    nums = re.findall(r"\d+", stem)
    if len(nums) == 1 and 1 <= int(nums[0]) <= 99:
        return int(nums[0])
    return None
