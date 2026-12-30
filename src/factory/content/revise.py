"""Natural-language revisions: "yozuvlar chapdan kirsin", "musiqa baland", "2-sahnani boshiga qo'y" →
a list of changes → only the affected production steps are redone (pipeline steps cache by file, so
we delete exactly the files that depend on the change and run again from the earliest affected step).

The owner is never asked more than one question: if nothing is understood, one question with
ready-made fix buttons is returned instead."""

from __future__ import annotations

import json
import logging
import re
import threading
from typing import Any

from factory.content.llm import run_skill_json
from factory.media.subtitles import ANIMS, COLORS, POSITIONS
from factory.pipeline import STEPS, Production, _load, _save, save_slot
from factory.timeutil import utcnow

log = logging.getLogger("factory")
_lock = threading.Lock()

OPS = [
    "caption_anim",  # value: fade|pop|left|right|down|up|none
    "caption_pos",  # value: bottom|middle|top
    "caption_size",  # value: scale multiplier, e.g. 1.25 bigger, 0.8 smaller
    "caption_color",  # value: colour name
    "captions",  # value: true/false
    "music_vol",  # value: multiplier of current music level (0.5 = half as loud)
    "clip_vol",  # value: multiplier of the clips' own sound
    "voice_vol",  # value: multiplier of the voiceover
    "reorder",  # order: full list of scene numbers in the new order
    "drop",  # scene
    "trim",  # scene + value: new length in seconds (shorter only)
    "voiceover",  # scene + text: new spoken text of that scene
    "cover_intro",  # value: true/false
]
SCHEMA = {
    "type": "object",
    "required": ["understood", "changes", "summary"],
    "properties": {
        "understood": {"type": "boolean"},
        "question": {"type": "string"},
        "changes": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "required": ["op"],
                "properties": {
                    "op": {"enum": OPS},
                    "scene": {"type": "integer"},
                    "value": {},
                    "order": {"type": "array", "items": {"type": "integer"}},
                    "text": {"type": "string"},
                },
            },
        },
        "summary": {"type": "array", "items": {"type": "string"}, "maxItems": 12},
    },
}
# the step each change has to redo (everything after it is redone too)
FIRST_STEP = {
    "caption_anim": "captions",
    "caption_pos": "captions",
    "caption_size": "captions",
    "caption_color": "captions",
    "captions": "captions",
    "music_vol": "audio",
    "clip_vol": "audio",
    "voice_vol": "audio",
    "reorder": "voice",
    "drop": "voice",
    "voiceover": "voice",
    "trim": "visuals",
    "cover_intro": "intro",
}
# files produced by each step (deleted so that step runs again)
OUTPUTS = {
    "voice": ["voice.wav", "words.json"],
    "assemble": ["video_raw.mp4"],
    "captions": ["captions.ass", "captions.srt"],
    "audio": ["audio.wav", "clip_audio.wav", "audio_premix.wav"],
    "render": ["final.mp4", "final_body.mp4"],
    "qa": ["qa.json"],
}
# one-tap fixes offered with the "✏️ Tuzatish" button and when a request is not understood
PRESETS = {
    "1": ("rv_p_left", [{"op": "caption_anim", "value": "left"}]),
    "2": ("rv_p_pop", [{"op": "caption_anim", "value": "pop"}]),
    "3": ("rv_p_music_down", [{"op": "music_vol", "value": 0.6}]),
    "4": ("rv_p_music_up", [{"op": "music_vol", "value": 1.6}]),
    "5": ("rv_p_hook", [{"op": "reorder", "order": "payoff_first"}]),
    "6": ("rv_p_nocap", [{"op": "captions", "value": False}]),
}


# ---- understanding ---------------------------------------------------------
_CAP = r"(yozuv|subtit|matn|text|caption|title|титр|текст|надпис|субтит)"


def _num(s: str) -> int | None:
    m = re.search(r"\d+", s)
    return int(m.group()) if m else None


def rule_parse(text: str, scenes: list[int]) -> list[dict[str, Any]]:
    """Offline understanding of the common requests (uz / ru / en). Also the fallback if the model fails."""
    t = text.lower().replace("’", "'").replace("`", "'").replace("ʻ", "'")
    out: list[dict[str, Any]] = []
    cap = re.search(_CAP, t)
    if cap or re.search(r"\b(kir|chiq|enter|slide|выезж|появл)", t):
        for pat, val in (
            (r"chapdan|слева|from the left|left", "left"),
            (r"o'ngdan|ongdan|справа|from the right|right", "right"),
            (r"tepadan|yuqoridan|сверху|from the top|from above", "down"),
            (r"pastdan|снизу|from below|from the bottom", "up"),
            (r"sakra|pop|прыг|bounce|zoom", "pop"),
            (r"animatsiyasiz|без анимац|no anim|static", "none"),
        ):
            if re.search(pat, t):
                out.append({"op": "caption_anim", "value": val})
                break
        for pat, val in (
            (r"tepaga|yuqoriga|вверх|наверх|to the top|at the top", "top"),
            (r"o'rtaga|ortaga|markazga|по центру|в центр|middle|center", "middle"),
            (r"pastga|вниз|to the bottom|at the bottom", "bottom"),
        ):
            if re.search(pat, t):
                out.append({"op": "caption_pos", "value": val})
                break
        if re.search(r"kattaroq|kattalashtir|крупнее|больше|bigger|larger", t):
            out.append({"op": "caption_size", "value": 1.25})
        elif re.search(r"kichikroq|kichraytir|мельче|меньше|smaller", t):
            out.append({"op": "caption_size", "value": 0.8})
        colors = {"sariq": "yellow", "oq": "white", "qizil": "red", "yashil": "green", "ko'k": "blue",
                  "jigarrang": "orange", "pushti": "pink", "жёлт": "yellow", "желт": "yellow", "бел": "white",
                  "красн": "red", "зелен": "green", "син": "blue", "оранж": "orange", "розов": "pink"}  # fmt: skip
        colors |= {c: c for c in COLORS}
        for word, c in colors.items():
            if re.search(rf"\b{re.escape(word)}", t):
                out.append({"op": "caption_color", "value": c})
                break
        if re.search(
            r"o'chir|olib tashla|kerak emas|без субтитр|убери (субтитр|текст|титр)|remove|no caption|turn off",
            t,
        ) and not re.search(r"sahna|сцен|scene", t):  # noqa: E501
            out.append({"op": "captions", "value": False})
    for word, op in (("musiqa", "music_vol"), ("музык", "music_vol"), ("music", "music_vol"),
                     ("ovoz", "voice_vol"), ("голос", "voice_vol"), ("voice", "voice_vol")):  # fmt: skip
        if word in t:
            if re.search(r"balandroq|kuchaytir|eshitilmay|громче|louder|raise|too quiet|tihroq emas", t):
                out.append({"op": op, "value": 1.6})
            elif re.search(
                r"baland|pasaytir|pastroq|kamaytir|sekinroq|тише|громк|убав|too loud|quieter|lower", t
            ):
                out.append({"op": op, "value": 0.6})
            break
    m = re.search(
        r"(\d+)\s*-?\s*(sahna|сцен|scene)\w*\s*(ni)?\s*(boshiga|birinchi|в начало|первой|first|to the start)",
        t,
    ) or re.search(r"(сцен\w*|scene)\s*(\d+)\s*(в начало|первой|first)", t)  # noqa: E501
    if m and (n := _num(m.group(0))) in scenes:
        out.append({"op": "reorder", "order": [n] + [x for x in scenes if x != n]})
    for m in re.finditer(
        r"(\d+)\s*-?\s*(sahna|сцен|scene)\w*\s*(ni)?\s*(olib tashla|o'chir|kerak emas|убра|удал|remove|delete|cut)",
        t,
    ):  # noqa: E501
        if (n := _num(m.group(0))) in scenes:
            out.append({"op": "drop", "scene": n})
    for m in re.finditer(r"(убери|удали|remove|delete|cut)\s+(сцен\w*|scene)\s*(\d+)", t):
        if (n := int(m.group(3))) in scenes:
            out.append({"op": "drop", "scene": n})
    for m in re.finditer(
        r"(\d+)\s*-?\s*(sahna|сцен|scene)\w*\s*(ni)?\s*(\d+(?:[.,]\d+)?)\s*(s\b|soniya|сек|sec)", t
    ):
        out.append({"op": "trim", "scene": int(m.group(1)), "value": float(m.group(4).replace(",", "."))})
    if re.search(r"\bhook|хук|boshlanishi|начало скучн|zerikarli", t) and not any(
        c["op"] == "reorder" for c in out
    ):
        if len(scenes) > 1:  # strongest classic fix: open on the result / payoff scene
            out.append({"op": "reorder", "order": [scenes[-1], *scenes[:-1]]})
    if re.search(r"muqova|обложк|cover|thumbnail", t):
        off = re.search(r"o'chir|olib tashla|kerak emas|убери|без|remove|no cover|off", t)
        out.append({"op": "cover_intro", "value": not off})
    return out


def understand(prod: Production, text: str) -> dict[str, Any]:
    scenes = [sc["n"] for sc in prod.storyboard()["scenes"]]

    def fake() -> dict[str, Any]:
        ch = rule_parse(text, scenes)
        return {"understood": bool(ch), "changes": ch, "summary": [], "question": ""}

    sb = prod.storyboard()
    context = {
        "owner_request": text,
        "language": prod.cfg.language,
        "format": prod.slot.format,
        "scenes": [
            {k: sc.get(k) for k in ("n", "duration_s", "voiceover", "on_screen_text", "action")}
            for sc in sb["scenes"]
        ],
        "current_style": prod.style(),
        "intro_on": prod.intro_wanted(),
        "earlier_requests": [r["text"] for r in history(prod)[-5:]],
    }
    instr = (
        "You are the video editor. The owner reviewed the finished video and wrote a free-text revision "
        "(any language: Uzbek, Russian, English). Turn it into concrete edit operations. Ops: "
        "caption_anim(value: fade|pop|left|right|down=enters from the top|up=enters from below|none), "
        "caption_pos(value: bottom|middle|top), caption_size(value: multiplier), caption_color(value: "
        + "|".join(COLORS)
        + "), captions(value: bool), music_vol / clip_vol / voice_vol(value: multiplier of the current "
        "level, 0.6 = quieter, 1.6 = louder), reorder(order: ALL scene numbers in new order), drop(scene), "
        "trim(scene, value: new shorter length s), voiceover(scene, text: new exact spoken text in the "
        "video language — e.g. a stronger hook for scene 1, same length ±10%), cover_intro(value: bool). "
        "A weak hook: rewrite scene 1 voiceover as a curiosity/result-first line, or reorder to open on "
        "the most visual payoff scene. Uzbek nuance: a complaint states the CURRENT problem — 'musiqa baland' "
        "/ 'музыка громкая' = too loud → lower it (0.6); 'balandroq qil' / 'громче' = make louder (1.6). "
        "'tepadagi yozuvlar' / 'yozuvlar tepadan tushyapti' only names which captions or how they enter now "
        "— do not move them unless a new place is asked ('tepaga qo'y'). "
        "Use only listed ops; never invent scenes. summary = one short line "
        "per change in the owner's language (Uzbek unless they wrote otherwise). If the request cannot be "
        "mapped at all, understood=false and question = ONE short clarifying question."
    )
    try:
        return run_skill_json("storyboard-creator", instr, SCHEMA, context=context, fake=fake)
    except Exception as e:  # noqa: BLE001 - offline rules are better than nothing
        log.warning("revision model failed, rules used: %s", e)
        return fake()


# ---- applying ----------------------------------------------------------------
def history(prod: Production) -> list[dict[str, Any]]:
    p = prod.dir / "revisions.json"
    return _load(p) if p.exists() else []


def _clean(changes: list[dict[str, Any]], scenes: list[int]) -> list[dict[str, Any]]:
    out = []
    for c in changes:
        op, v = c.get("op"), c.get("value")
        try:
            if op == "caption_anim" and v in ANIMS or op == "caption_pos" and v in POSITIONS:
                out.append({"op": op, "value": v})
            elif op == "caption_color" and v in COLORS:
                out.append({"op": op, "value": v})
            elif op in ("caption_size", "music_vol", "clip_vol", "voice_vol"):
                out.append({"op": op, "value": min(max(float(v), 0.0 if op != "caption_size" else 0.5), 3.0)})
            elif op in ("captions", "cover_intro"):
                out.append({"op": op, "value": bool(v)})
            elif op == "reorder":
                order = c.get("order")
                if order == "payoff_first":
                    order = [scenes[-1]] + scenes[:-1]
                if sorted(order or []) == sorted(scenes) and order != scenes:
                    out.append({"op": op, "order": [int(x) for x in order]})
            elif op == "drop" and c.get("scene") in scenes and len(scenes) > 1:
                out.append({"op": op, "scene": int(c["scene"])})
            elif op == "trim" and c.get("scene") in scenes and float(v) >= 1:
                out.append({"op": op, "scene": int(c["scene"]), "value": float(v)})
            elif op == "voiceover" and c.get("scene") in scenes and (c.get("text") or "").strip():
                out.append({"op": op, "scene": int(c["scene"]), "text": c["text"].strip()[:600]})
        except (TypeError, ValueError):
            continue
    return out


def describe(c: dict[str, Any], lang: str) -> str:
    from factory.i18n import t

    v = c.get("value")
    if c["op"] in ("music_vol", "clip_vol", "voice_vol"):
        v = f"{'+' if v > 1 else '−'}{abs(round((v - 1) * 100))}%"
    elif c["op"] == "reorder":
        v = " → ".join(map(str, c["order"]))
    elif c["op"] in ("captions", "cover_intro"):
        v = "✅" if v else "❌"
    elif c["op"] in ("caption_anim", "caption_pos"):
        v = t(f"rv_{c['op']}_{v}", lang)
    return t(f"rv_{c['op']}", lang, v=v, n=c.get("scene", ""), text=(c.get("text") or "")[:120])


def apply(prod: Production, changes: list[dict[str, Any]], text: str = "") -> list[dict[str, Any]]:
    """Write the changes and redo only what depends on them. Returns the changes actually applied."""
    with _lock:
        sb = prod.storyboard()
        scenes = [sc["n"] for sc in sb["scenes"]]
        changes = _clean(changes, scenes)
        if not changes:
            return []
        stp = prod.dir / "style.json"
        style = _load(stp) if stp.exists() else {}
        cap, mix = style.setdefault("captions", {}), style.setdefault("mix", {})
        cur = prod.style()
        intro: bool | None = None
        trims: list[int] = []
        voiced: list[int] = []
        for c in changes:
            op, v = c["op"], c.get("value")
            if op.startswith("caption_"):
                key = op.removeprefix("caption_")
                cap[key] = round(cur["captions"]["size"] * v, 2) if key == "size" else v
                cur["captions"][key] = cap[key]
            elif op == "captions":
                cap["on"] = v
            elif op.endswith("_vol"):
                key = op.removesuffix("_vol")
                mix[key] = round(min(max(cur["mix"][key] * v, 0.0), 3.0), 2)
                cur["mix"][key] = mix[key]
            elif op == "reorder":
                by_n = {sc["n"]: sc for sc in sb["scenes"]}
                sb["scenes"] = [by_n[n] for n in c["order"]]
            elif op == "drop":
                sb["scenes"] = [sc for sc in sb["scenes"] if sc["n"] != c["scene"]]
            elif op == "trim":
                for sc in sb["scenes"]:
                    if sc["n"] == c["scene"] and v < float(sc["duration_s"]):
                        sc["duration_s"] = v
                        trims.append(sc["n"])
            elif op == "voiceover":
                for sc in sb["scenes"]:
                    if sc["n"] == c["scene"]:
                        sc["voiceover"] = c["text"]
                        voiced.append(sc["n"])
            elif op == "cover_intro":
                intro = v
        _save(stp, style)
        _save(prod.dir / "storyboard.json", sb)
        steps = [FIRST_STEP[c["op"]] for c in changes if c["op"] != "cover_intro"]
        if steps:
            first = min(steps, key=STEPS.index)
            for n in trims:
                (prod.dir / "clips" / f"norm_{n:02d}.mp4").unlink(missing_ok=True)
                (prod.dir / "clips" / f"ca_{n:02d}.wav").unlink(missing_ok=True)
            for n in voiced:
                for f in (prod.dir / "voice").glob(f"vo_{n:02d}*"):
                    f.unlink()
            if prod.montaged():  # Montaj Pro mixed everything into final.mp4 -> it has to edit again
                (prod.dir / "montaj.json").unlink(missing_ok=True)
                first = min(first, "assemble", key=STEPS.index)
            for name in STEPS[STEPS.index(first) :]:
                for f in OUTPUTS.get(name, []):
                    (prod.dir / f).unlink(missing_ok=True)
            st = prod.intro_state()
            if st.get("applied"):
                _save(prod.dir / "intro.json", {**st, "applied": False})
            prod.slot.step = STEPS[STEPS.index(first) - 1]
            prod.target = sum(
                float(sc["duration_s"]) for sc in sb["scenes"]
            )  # the owner decides the length now
            prod.run()
            save_slot(prod.slot)
        if intro is not None and intro != prod.intro_wanted():
            prod.set_intro(intro)
        hist = history(prod) + [
            {"text": text, "changes": changes, "at": utcnow().isoformat(timespec="seconds")}
        ]
        _save(prod.dir / "revisions.json", hist[-30:])
        return changes


def changes_text(changes: list[dict[str, Any]], lang: str) -> str:
    return "\n".join("• " + describe(c, lang) for c in changes)


def to_json(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False)
