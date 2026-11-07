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


def send_flow_request(slot_id: str, scenes: list[int]) -> None:
    """One intro message, the character reference frames, then one copyable prompt per scene."""
    from factory.analysis.dna import ref_images
    from factory.users import owner_chat

    slot = get_slot(slot_id)
    sb = json.loads((slot_dir(slot_id) / "storyboard.json").read_text("utf-8"))
    by_n = {sc["n"]: sc for sc in sb["scenes"]}
    chat = owner_chat(slot.channel_id)
    lang = owner_lang(slot.channel_id)
    tg = TelegramClient(chat_id=chat)
    idea = json.loads((slot_dir(slot_id) / "idea.json").read_text("utf-8"))
    title = idea["ideas"][idea["best"]]["title"]
    try:
        _, intro = render(
            "flow_request",
            slot.channel_id,
            title=html.escape(title),
            n=len(scenes),
            when=fmt_local(slot.publish_at),
            aspect="9:16" if slot.format == "short" else "16:9",
        )
        m = tg.send(intro, panel_button(lang, f"slot/{slot_id}"))
        if m:
            kv_set(_map_key(chat, m["message_id"]), json.dumps({"slot": slot_id}))
        for i, ref in enumerate(ref_images(slot.channel_id), 1):
            tg.send_file(ref, t("n_flow_ref", lang, i=i))
        for n in scenes:
            sc = by_n[n]
            body = t(
                "n_flow_scene",
                lang,
                n=n,
                total=len(by_n),
                dur=f"{float(sc['duration_s']):g}",
                prompt=html.escape(sc["visual_prompt"]),
            )
            if sc.get("action"):
                body = body.replace("\n", f"\n<i>{html.escape(sc['action'][:300])}</i>\n", 1)
            m = tg.send(body)
            if m:
                kv_set(_map_key(chat, m["message_id"]), json.dumps({"slot": slot_id, "n": n}))
        kv_set(f"flowlast:{chat}", slot_id)
    except TelegramError as e:
        log.warning("flow so'rovi yuborilmadi: %s", e)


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
        tg.send(t("n_flow_got", lang, n=got, have=len(need) - len(missing), total=len(need), next=missing[0]))
    else:
        tg.send(t("n_flow_done", lang, total=len(need)))
    return True
