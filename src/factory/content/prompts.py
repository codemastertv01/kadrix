"""Production pack: a short brief (owner's language) + per-scene video and start-frame image prompts +
a thumbnail prompt, each with versions. "🔄 Stronger" makes the agent critique the current version and
write a better one; 👍/👎 and the owner's notes become channel preferences used by every next pack.

Stored in `production/<slot>/pack.json`:
  {"lang": "uz", "brief": {...}, "items": {"video:3": {"versions": [{"text", "at", "note"}], "cur": 1}, ...}}
Video prompts are the storyboard's `visual_prompt` (v1); a new video version is written back there, so the
clip the owner makes in Flow (or Veo) uses it.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from factory.content.llm import run_skill_json
from factory.db import kv_get, kv_set
from factory.timeutil import utcnow

log = logging.getLogger("factory")
_lock = threading.Lock()
PREFS_MAX = 30
KINDS = ("video", "image", "thumb")

BRIEF_KEYS = ("hook", "story", "look", "sound", "ending", "why")

PACK = {
    "type": "object",
    "required": ["brief", "scenes", "thumbnail_prompt"],
    "properties": {
        "brief": {
            "type": "object",
            "required": list(BRIEF_KEYS),
            "properties": {k: {"type": "string", "minLength": 3} for k in BRIEF_KEYS},
        },
        "scenes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["n", "image_prompt"],
                "properties": {"n": {"type": "integer"}, "image_prompt": {"type": "string", "minLength": 20}},
            },
        },
        "thumbnail_prompt": {"type": "string", "minLength": 20},
    },
}

REGEN = {
    "type": "object",
    "required": ["critique", "prompt"],
    "properties": {
        "critique": {"type": "string", "minLength": 3},
        "prompt": {"type": "string", "minLength": 20},
    },
}

# What makes a prompt professional — given to the model on every write/rewrite.
CRAFT = {
    "video": (
        "Google Veo 3.1 clip of at most 8 seconds. Write ONE dense paragraph in English covering, in order: "
        "subject and the single main action with 2-3 timed beats (0-3 s, 3-6 s, 6-8 s); shot size and lens "
        "(e.g. macro 100mm, 35mm medium); camera movement (slow dolly-in, orbit, locked-off, top-down); "
        "lighting (key direction, quality, colour temperature); setting and props; texture and micro-detail "
        "(steam, sizzle, glossy cheese pull); colour palette and mood; film look (shallow depth of field, "
        "24 fps cinematic, natural motion blur); then 'Audio:' with concrete sound effects. Keep any character "
        "description and style suffix that is already in the prompt word for word (character consistency). "
        "Continuity: match lighting/palette of the neighbouring scenes. No on-screen text, logos, watermarks, "
        "real people or brands; avoid morphing hands and extra fingers."
    ),
    "image": (
        "Photoreal start frame (first frame of this scene's clip) for an image model (Nano Banana / Flow "
        "'Frames to video'). English, one paragraph: exact composition and framing for the target aspect, "
        "subject placement, lens and depth of field, lighting, materials and textures, palette, mood; the "
        "frozen moment just before the scene's action starts. Same character/style text kept verbatim. "
        "No text, logos or watermarks."
    ),
    "thumb": (
        "YouTube thumbnail image (16:9, 1280x720) for an image model. English, one paragraph: ONE bold hero "
        "subject filling ~60% of the frame, extreme appetite/curiosity appeal, high contrast and saturated "
        "but natural colours, clean background with depth, rim light, clear negative space on one side for "
        "3-4 words of text (the text itself is added later — do not render text), readable at phone size. "
        "No logos, watermarks or real people."
    ),
}


# ------------------------------------------------------------------ storage
def pack_path(d: Path) -> Path:
    return d / "pack.json"


def load_pack(d: Path) -> dict[str, Any] | None:
    p = pack_path(d)
    return json.loads(p.read_text("utf-8")) if p.exists() else None


def _save(d: Path, pack: dict[str, Any]) -> None:
    pack_path(d).write_text(json.dumps(pack, ensure_ascii=False, indent=2), "utf-8")


def current(pack: dict[str, Any], key: str) -> str:
    it = pack["items"].get(key)
    return it["versions"][it["cur"]]["text"] if it else ""


def version(pack: dict[str, Any], key: str) -> int:
    it = pack["items"].get(key)
    return (it["cur"] + 1) if it else 0


def _item(text: str, note: str = "") -> dict[str, Any]:
    return {"versions": [{"text": text.strip(), "at": utcnow().isoformat(), "note": note}], "cur": 0}


# ------------------------------------------------------------------ owner preferences (feedback memory)
def prefs(channel_id: str) -> list[dict[str, Any]]:
    try:
        return json.loads(kv_get(f"prompt_prefs:{channel_id}") or "[]")
    except ValueError:
        return []


def add_pref(channel_id: str, kind: str, note: str, good: bool) -> None:
    note = (note or "").strip()[:300]
    if not note:
        return
    items = [p for p in prefs(channel_id) if p.get("note") != note]
    items.append({"kind": kind, "note": note, "good": good, "at": utcnow().isoformat()})
    kv_set(f"prompt_prefs:{channel_id}", json.dumps(items[-PREFS_MAX:], ensure_ascii=False))


def _prefs_text(channel_id: str) -> list[str]:
    return [("LIKES: " if p["good"] else "AVOID: ") + f"[{p['kind']}] {p['note']}" for p in prefs(channel_id)]


# ------------------------------------------------------------------ pack
def make_pack(ctx: dict[str, Any], storyboard: dict[str, Any], d: Path, lang: str) -> dict[str, Any]:
    """Create pack.json once (idempotent). Never raises: on LLM failure the pack falls back to templates."""
    existing = load_pack(d)
    if existing:
        return existing
    scenes = storyboard["scenes"]
    channel_id = ctx.get("channel", {}).get("id", "")
    try:
        res = run_skill_json(
            "storyboard-creator",
            "Write the PRODUCTION PACK for this video. 1) `brief`: what the finished video must be, written "
            f"in the owner's language ({lang}), each field 1-2 short sentences: hook (first 1-2 s), story (scene "
            "flow), look (visual style, colour, camera), sound (music/SFX/voice), ending (payoff, loop or "
            "CTA), why (why viewers will watch to the end). 2) `scenes`: for EVERY storyboard scene n an "
            f"`image_prompt` (start frame). Craft rules for image prompts: {CRAFT['image']} "
            f"3) `thumbnail_prompt`. Craft rules: {CRAFT['thumb']} "
            "Respect owner_preferences (LIKES = do more of it, AVOID = never).",
            PACK,
            context=dict(ctx, storyboard=storyboard, owner_preferences=_prefs_text(channel_id)),
            fake=lambda: _fake_pack(ctx, scenes, lang),
        )
    except Exception as e:  # noqa: BLE001 - a pack must never block production
        log.warning("pack: LLM ishlamadi, shablon ishlatiladi: %s", e)
        res = _fake_pack(ctx, scenes, lang)
    by_n = {s["n"]: s["image_prompt"] for s in res["scenes"]}
    items: dict[str, Any] = {}
    for sc in scenes:
        items[f"video:{sc['n']}"] = _item(sc["visual_prompt"])
        items[f"image:{sc['n']}"] = _item(by_n.get(sc["n"]) or _image_from_video(sc["visual_prompt"]))
    items["thumb"] = _item(res["thumbnail_prompt"])
    pack = {"lang": lang, "brief": res["brief"], "items": items, "created": utcnow().isoformat()}
    with _lock:
        _save(d, pack)
    return pack


def regenerate(d: Path, ctx: dict[str, Any], key: str, note: str = "") -> tuple[dict[str, Any], str]:
    """Critique the current version of `key` ("video:3", "image:3", "thumb") and write a stronger one.
    Returns (pack, critique). A video version is written into storyboard.json too."""
    pack = load_pack(d)
    if not pack or key not in pack["items"]:
        raise KeyError(key)
    kind = key.split(":")[0]
    n = int(key.split(":")[1]) if ":" in key else None
    sb_path = d / "storyboard.json"
    sb = json.loads(sb_path.read_text("utf-8")) if sb_path.exists() else {"scenes": []}
    scene = next((s for s in sb["scenes"] if s["n"] == n), None)
    it = pack["items"][key]
    old = it["versions"][it["cur"]]["text"]
    channel_id = ctx.get("channel", {}).get("id", "")
    if note:
        add_pref(channel_id, kind, note, good=False)
    neighbours = {
        f"scene_{s['n']}": s.get("action") or s["visual_prompt"][:300]
        for s in sb["scenes"]
        if n is not None and abs(s["n"] - n) == 1
    }
    res = run_skill_json(
        "storyboard-creator",
        f"REWRITE ONE {kind.upper()} PROMPT so it is clearly stronger and more professional. First write "
        f"`critique`: in the owner's language ({pack['lang']}), 1-2 sentences naming exactly what was weak in "
        "the current version (vague camera? no light? generic words? character drift? off-topic?). Then "
        f"`prompt`: the new version. Craft rules: {CRAFT[kind]} "
        + (f"The owner's note about what to change (highest priority): «{note}». " if note else "")
        + "Do not repeat earlier versions; respect owner_preferences (LIKES/AVOID).",
        REGEN,
        context={
            "channel": ctx.get("channel", {}),
            "idea": ctx.get("idea") or ctx.get("slot", {}),
            "brief": pack.get("brief"),
            "scene": scene,
            "neighbour_scenes": neighbours,
            "current_prompt": old,
            "earlier_versions": [v["text"] for v in it["versions"]][-4:],
            "owner_preferences": _prefs_text(channel_id),
        },
        fake=lambda: _fake_regen(kind, old, note, pack["lang"]),
    )
    with _lock:
        pack = load_pack(d) or pack
        it = pack["items"][key]
        it["versions"].append({"text": res["prompt"].strip(), "at": utcnow().isoformat(), "note": note})
        it["cur"] = len(it["versions"]) - 1
        _save(d, pack)
        if kind == "video" and scene is not None:
            scene["visual_prompt"] = res["prompt"].strip()
            sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=2), "utf-8")
    return pack, res["critique"]


def rate(d: Path, channel_id: str, key: str, good: bool) -> None:
    """👍/👎 on a prompt: remembered as a preference (the liked/disliked prompt's gist)."""
    pack = load_pack(d)
    if not pack or key not in pack["items"]:
        return
    text = current(pack, key)
    add_pref(channel_id, key.split(":")[0], text[:200], good)


# ------------------------------------------------------------------ offline templates (LLM_MODE=fake)
_BRIEF_FAKE = {
    "uz": {
        "hook": "Birinchi soniyada eng mazali lahza: natijani ko'rsatamiz.",
        "story": "Har sahnada yangi ko'rinadigan o'zgarish, tayyorlanish ketma-ketligi.",
        "look": "Iliq yorug'lik, makro kadrlar, sekin kamera harakati.",
        "sound": "Tabiiy ASMR ovozlar, musiqa yengil.",
        "ending": "Oxirgi kadr birinchisiga ulanadi (loop).",
        "why": "Natija boshida va'da qilinadi, oxirida to'liq ko'rsatiladi.",
    },
    "ru": {
        "hook": "В первую секунду — самый аппетитный момент результата.",
        "story": "В каждой сцене новое видимое изменение.",
        "look": "Тёплый свет, макро, медленное движение камеры.",
        "sound": "Натуральные ASMR-звуки, лёгкая музыка.",
        "ending": "Последний кадр совпадает с первым (луп).",
        "why": "Результат обещан в начале и показан полностью в конце.",
    },
}


def _fake_pack(ctx: dict[str, Any], scenes: list[dict[str, Any]], lang: str) -> dict[str, Any]:
    brief = _BRIEF_FAKE.get(lang, _BRIEF_FAKE["uz"])
    return {
        "brief": dict(brief),
        "scenes": [{"n": s["n"], "image_prompt": _image_from_video(s["visual_prompt"])} for s in scenes],
        "thumbnail_prompt": "Hero close-up of the finished dish filling 60% of the frame, glossy texture, "
        "warm rim light, dark blurred kitchen background, empty space on the left for text, high contrast.",
    }


def _image_from_video(video_prompt: str) -> str:
    base = video_prompt.split(" Audio:")[0].strip().rstrip(".")
    return f"Photoreal still frame, first moment of the scene: {base}. Sharp focus, no motion blur, no text."


def _fake_regen(kind: str, old: str, note: str, lang: str) -> dict[str, Any]:
    extra = {
        "video": " Macro 100mm, slow dolly-in, warm key light from the left at 3200K, shallow depth of field.",
        "image": " Rule-of-thirds composition, 85mm lens, soft window light, rich texture detail.",
        "thumb": " Even higher contrast, subject larger, cleaner background.",
    }[kind]
    crit = (
        "Kamera, linza va yorug'lik aniq yozilmagan edi."
        if lang == "uz"
        else "Camera, lens and lighting were not specific."
    )
    if note:
        crit += f" ({note})"
    body, _, audio = old.partition(" Audio:")
    return {"critique": crit, "prompt": body.rstrip(".") + "." + extra + (" Audio:" + audio if audio else "")}
