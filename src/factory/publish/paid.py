"""Paid generation from Telegram (Veo clips, Nano Banana start frames, ElevenLabs voice).

Nothing is spent until all of these hold:
1. DRY_RUN=false and the service key is in .env,
2. the owner pressed the button, saw the price and replied with the word «ruxsat» within 10 minutes,
3. the monthly cap (budget.py) still covers it.
The «ruxsat» becomes a one-off budget grant for that service, that channel and that amount (+5 %),
revoked when the job ends. Every real request still goes through budget.authorize/record."""

from __future__ import annotations

import html
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from factory import budget
from factory.db import kv_get, kv_set
from factory.i18n import t
from factory.notify.telegram import TelegramClient, TelegramError
from factory.pipeline import Production, flow_clip, get_slot, save_slot, slot_dir
from factory.settings import get_settings

log = logging.getLogger("factory")
KINDS = {"veo": "veo", "img": "nano-banana", "vo": "elevenlabs"}  # button code -> budget service
OFFER_TTL = 600
MARGIN = 1.05
YES = {"ruxsat", "ruhsat", "разрешаю", "разрешение", "allow", "approve"}


# ------------------------------------------------------------------------------- what / how much
def _scenes(slot_id: str) -> list[dict[str, Any]]:
    return json.loads((slot_dir(slot_id) / "storyboard.json").read_text("utf-8"))["scenes"]


def targets(slot_id: str, kind: str) -> list[dict[str, Any]]:
    """Scenes (or the whole voiceover) the paid job would make."""
    d = slot_dir(slot_id)
    if not (d / "storyboard.json").exists():
        return []
    scenes = _scenes(slot_id)
    if kind == "veo":  # only clips the video is waiting for
        return [sc for sc in scenes if sc["kind"] == "flow" and not flow_clip(d, sc["n"]).exists()]
    if kind == "img":
        need = [sc for sc in scenes if sc["kind"] in ("flow", "veo")]
        return need or scenes
    if kind == "vo":
        return [sc for sc in scenes if sc.get("voiceover", "").strip() and not sc.get("veo_speech")]
    return []


def quote(slot_id: str, kind: str) -> float:
    from factory.media.images import NANO_BANANA_PRICE
    from factory.media.veo import estimate_cost

    items = targets(slot_id, kind)
    s = get_settings()
    if kind == "veo":
        return estimate_cost([min(float(sc["duration_s"]), 8.0) for sc in items])
    if kind == "img":
        return round(len(items) * NANO_BANANA_PRICE, 2)
    chars = sum(len(sc["voiceover"]) for sc in items)
    return round(chars / 1000 * s.elevenlabs_price_per_1k_chars + 0.005, 2)


def blockers(slot_id: str, kind: str, usd: float, lang: str) -> list[str]:
    s = get_settings()
    why = []
    if s.dry_run:
        why.append(t("pd_why_dry", lang))
    key_ok = {
        "veo": bool(s.gemini_api_key),
        "img": bool(s.gemini_api_key),
        "vo": bool(s.elevenlabs_api_key and s.elevenlabs_voice_id),
    }[kind]
    if not key_ok:
        names = "ELEVENLABS_API_KEY / ELEVENLABS_VOICE_ID" if kind == "vo" else "GEMINI_API_KEY"
        why.append(t("pd_why_key", lang, name=names))
    if not targets(slot_id, kind) or usd <= 0:
        why.append(t("pd_why_nothing", lang))
    if kind == "vo" and not (slot_dir(slot_id) / "final.mp4").exists():
        why.append(t("pd_why_nothing", lang))
    cid = get_slot(slot_id).channel_id
    from factory.channel_config import load_config

    left = load_config(cid).budget.monthly_cap_usd - budget.month_spent(cid)
    if usd * MARGIN > left:
        why.append(t("pd_why_budget", lang, left=f"{max(left, 0):.2f}", usd=f"{usd:.2f}"))
    return list(dict.fromkeys(why))


def button(slot_id: str, kind: str, lang: str) -> tuple[str, str] | None:
    """Offer button with the price, or None when there is nothing to make."""
    try:
        if not targets(slot_id, kind):
            return None
        usd = quote(slot_id, kind)
    except (OSError, KeyError, ValueError):
        return None
    return (t(f"btn_pd_{kind}", lang, usd=f"{usd:.2f}"), f"pq:{slot_id}:{kind}")


# ------------------------------------------------------------------------------- Telegram flow
def _may_pay(user, slot) -> bool:
    from factory.users import owner_chat

    if user.status != "active":
        return False
    return user.role == "admin" or str(user.telegram_id) == str(owner_chat(slot.channel_id))


def _pending_key(chat: str) -> str:
    return f"paid_pending:{chat}"


def handle_callback(user, action: str, arg: str) -> str:
    """pq:<slot>:<kind> = show price and ask for «ruxsat»; px:<slot> = cancel the offer."""
    lang = user.language
    slot_id, _, kind = arg.partition(":")
    try:
        slot = get_slot(slot_id)
    except KeyError:
        return "?"
    if not _may_pay(user, slot):
        return t("pd_owner_only", lang)
    chat = str(user.telegram_id)
    tg = TelegramClient(chat_id=chat)
    if action == "px":
        kv_set(_pending_key(chat), "")
        return t("pd_cancelled", lang)
    if kind not in KINDS:
        return "?"
    usd = quote(slot_id, kind)
    why = blockers(slot_id, kind, usd, lang)
    if why:
        tg.send(t("pd_blocked", lang, what=t(f"pd_{kind}", lang)) + "\n" + "\n".join(why))
        return "⛔"
    from factory.channel_config import load_config

    cap = load_config(slot.channel_id).budget.monthly_cap_usd
    n = len(targets(slot_id, kind))
    kv_set(
        _pending_key(chat),
        json.dumps({"slot": slot_id, "kind": kind, "usd": usd, "exp": time.time() + OFFER_TTL}),
    )
    tg.send(
        t(
            "pd_offer",
            lang,
            what=t(f"pd_{kind}", lang),
            n=n,
            usd=f"{usd:.2f}",
            spent=f"{budget.month_spent(slot.channel_id):.2f}",
            cap=f"{cap:.2f}",
        ),
        [[(t("btn_cancel", lang), f"px:{slot_id}")]],
    )
    return t("pd_wait_word", lang)


def handle_text(user, msg: dict, text: str) -> bool:
    """The owner's «ruxsat» answer to a pending offer. Returns True when it was that answer."""
    chat = str(msg["chat"]["id"])
    raw = kv_get(_pending_key(chat))
    if not raw or text.strip().lower().strip(".!« »\"'") not in YES:
        return False
    kv_set(_pending_key(chat), "")  # one word = one job, never reused
    lang = user.language
    tg = TelegramClient(chat_id=chat)
    offer = json.loads(raw)
    if offer["exp"] < time.time():
        tg.send(t("pd_expired", lang))
        return True
    slot = get_slot(offer["slot"])
    if not _may_pay(user, slot):
        tg.send(t("pd_owner_only", lang))
        return True
    kind = offer["kind"]
    usd = quote(slot.id, kind)  # re-check: the video may have changed since the offer
    why = blockers(slot.id, kind, usd, lang)
    if usd > offer["usd"] * MARGIN:
        why.append(t("pd_why_changed", lang, usd=f"{usd:.2f}"))
    if why:
        tg.send(t("pd_blocked", lang, what=t(f"pd_{kind}", lang)) + "\n" + "\n".join(why))
        return True
    start_job(slot.id, kind, usd, chat, lang)
    return True


def start_job(slot_id: str, kind: str, usd: float, chat: str, lang: str) -> threading.Thread:
    slot = get_slot(slot_id)
    service = KINDS[kind]
    budget.grant(slot.channel_id, service, usd * MARGIN, ttl_s=3 * 3600)
    tg = TelegramClient(chat_id=chat)
    try:
        tg.send(t("pd_started", lang, what=t(f"pd_{kind}", lang), usd=f"{usd * MARGIN:.2f}"))
    except TelegramError:
        pass

    def run() -> None:
        before = budget.month_spent(slot.channel_id)
        try:
            {"veo": _run_veo, "img": _run_images, "vo": _run_voice}[kind](slot_id, tg, lang)
            spent = budget.month_spent(slot.channel_id) - before
            tg.send(t("pd_done", lang, what=t(f"pd_{kind}", lang), spent=f"{spent:.2f}"))
        except Exception as e:  # noqa: BLE001
            log.exception("paid %s %s", kind, slot_id)
            spent = budget.month_spent(slot.channel_id) - before
            try:
                tg.send(
                    t(
                        "pd_failed",
                        lang,
                        what=t(f"pd_{kind}", lang),
                        err=html.escape(str(e)[:300]),
                        spent=f"{spent:.2f}",
                    )
                )
            except TelegramError:
                pass
        finally:
            budget.revoke(slot.channel_id, service)

    th = threading.Thread(target=run, name=f"paid-{kind}-{slot_id}", daemon=True)
    th.start()
    return th


# ------------------------------------------------------------------------------- the jobs
def _prompt(slot_id: str, sc: dict[str, Any], kind: str) -> str:
    from factory.content.prompts import current, load_pack

    pack = load_pack(slot_dir(slot_id)) or {}
    try:
        return current(pack, f"{kind}:{sc['n']}") or sc["visual_prompt"]
    except (KeyError, IndexError, TypeError):
        return sc["visual_prompt"]


def _run_veo(slot_id: str, tg: TelegramClient, lang: str) -> None:
    """Make the scene clips the video waits for; the last one resumes production (save_clip)."""
    from factory.characters import ref_images
    from factory.media.specs import aspect_for
    from factory.media.veo import VeoClient
    from factory.publish.flow import save_clip

    slot = get_slot(slot_id)
    prod = Production(slot)
    veo = VeoClient(slot.channel_id)
    for sc in targets(slot_id, "veo"):
        n = sc["n"]
        tmp = prod.dir / "clips" / f"_paid_veo_{n:02d}.mp4"
        tmp.parent.mkdir(exist_ok=True)
        veo.generate(
            _prompt(slot_id, sc, "video"),
            prod.size,
            aspect_for(slot.format),
            tmp,
            label=sc.get("on_screen_text", ""),
            duration_s=min(float(sc["duration_s"]), 8.0),
            reference_images=ref_images(slot.channel_id, sc.get("characters")),
        )
        _, missing = save_clip(slot_id, n, tmp)
        tg.send(t("pd_clip_saved", lang, n=n, left=len(missing)))


def _run_images(slot_id: str, tg: TelegramClient, lang: str) -> None:
    """Start frames for Flow/Veo (image-to-video keeps the look exact)."""
    from factory.media.images import _nano_banana

    slot = get_slot(slot_id)
    prod = Production(slot)
    out_dir = prod.dir / "frames"
    out_dir.mkdir(exist_ok=True)
    for sc in targets(slot_id, "img"):
        out = out_dir / f"start_{sc['n']:02d}.png"
        _nano_banana(slot.channel_id, _prompt(slot_id, sc, "image"), prod.size, out)
        tg.send_file(out, t("pd_frame_caption", lang, n=sc["n"]))


def revoice(slot_id: str, engine: str) -> Path:
    """Redo the voice (and everything after it) with another TTS engine, keep the clips."""
    slot = get_slot(slot_id)
    prod = Production(slot)
    prod.tts_engine = engine
    d = prod.dir
    for name in (
        "voice.wav", "words.json", "captions.srt", "captions.ass", "audio.wav", "final.mp4",
        "final_body.mp4", "qa.json",
    ):  # fmt: skip
        (d / name).unlink(missing_ok=True)
    for f in (d / "voice").glob("vo_*"):
        f.unlink()
    intro = d / "intro.json"
    if intro.exists():
        st = json.loads(intro.read_text("utf-8"))
        st["applied"] = False
        intro.write_text(json.dumps(st), "utf-8")
    slot.step = "visuals"
    prod.run(until="qa")
    prod.run()  # package/thumbnail are cached; the intro is applied again
    save_slot(slot)
    return d / "final.mp4"


def _run_voice(slot_id: str, tg: TelegramClient, lang: str) -> None:
    from factory.publish.approval import send_for_review

    revoice(slot_id, "elevenlabs")
    send_for_review(slot_id)
