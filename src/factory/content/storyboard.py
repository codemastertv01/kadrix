import json
from pathlib import Path
from typing import Any

from factory.content.llm import run_skill_json
from factory.content.schemas import STORYBOARD

VEO_MAX_LONG_S = 80  # hybrid long: 60-80 s of Veo, rest image scenes


def make_storyboard(
    ctx: dict[str, Any], script: dict[str, Any], out_dir: Path, economy: bool = False
) -> dict[str, Any]:
    fmt = ctx["slot"]["format"]
    mode = ctx["channel"].get("visual_mode", "veo")
    rules = (
        "Short 9:16: every scene kind=veo, each scene <= 8 s."
        if fmt == "short"
        else f"Long 16:9 hybrid: at most {VEO_MAX_LONG_S} s total of kind=veo key scenes (each 8 s); "
        "all other scenes kind=image (still image with slow motion), 10-30 s each."
    )
    if economy:
        rules += " ECONOMY MODE: all scenes kind=image (no Veo)."
    if mode == "motion":
        rules = (
            "MOTION MODE (free animated scenes, no AI footage): every scene kind=motion with a "
            "`motion` object: type=title (opening hook / outro: title<=8 words, subtitle), "
            "type=code (title + REAL, correct, runnable code <= 12 lines, <= 38 chars per line, "
            "language, filename) or type=bullets (title + 2-5 short bullets). Prefer code scenes "
            "for programming topics; code must match what the voiceover explains. "
            "Scenes 3-10 s each (long videos: up to 30 s). visual_prompt = short scene description."
        )
    res = run_skill_json(
        "storyboard-creator",
        "Split the script into scenes. Scene durations must sum to script.target_s. Each scene: "
        "visual_prompt (English, cinematic, Veo/image-ready, no text in frame, no real people "
        "or brands), voiceover (exact script text for the scene), on_screen_text (<= 6 words), "
        f"realistic (true if photoreal AI footage). {rules}",
        STORYBOARD,
        context=dict(ctx, script=script),
        fake=lambda: _fake(ctx, script, economy),
    )
    res = normalize(res, fmt, economy, mode)
    (out_dir / "storyboard.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), "utf-8")
    return res


def normalize(sb: dict[str, Any], fmt: str, economy: bool, mode: str = "veo") -> dict[str, Any]:
    veo_total = 0.0
    for i, sc in enumerate(sb["scenes"], 1):
        sc["n"] = i
        if mode == "motion" or sc.get("kind") == "motion":
            sc["kind"] = "motion"
            sc.setdefault("motion", {"type": "title", "title": sc.get("on_screen_text", "")})
            sc["realistic"] = False
            continue
        if mode == "image":
            sc["kind"], sc["realistic"] = "image", False
            continue
        kind = sc.get("kind") or ("veo" if fmt == "short" else "image")
        if economy:
            kind = "image"
        if kind == "veo":
            sc["duration_s"] = min(float(sc["duration_s"]), 8.0)
            if fmt == "long" and veo_total + sc["duration_s"] > VEO_MAX_LONG_S:
                kind = "image"
            else:
                veo_total += sc["duration_s"]
        sc["kind"] = kind
        sc.setdefault("realistic", kind == "veo")
    return sb


def _fake(ctx: dict[str, Any], script: dict[str, Any], economy: bool) -> dict[str, Any]:
    fmt = ctx["slot"]["format"]
    if ctx["channel"].get("visual_mode") == "motion":
        return _fake_motion(script)
    scenes = []
    for i, sec in enumerate(script["sections"]):
        dur = sec["end_s"] - sec["start_s"]
        if fmt == "short":
            kind = "veo"
        else:
            kind = "veo" if i in (0, 3, 6) else "image"
        if kind == "veo" and dur > 8:
            # split: one 8 s veo scene + the rest as image
            scenes.append(_scene(sec, 8.0, "veo"))
            scenes.append(_scene(sec, dur - 8.0, "image", voice=False))
        else:
            scenes.append(_scene(sec, dur, kind))
    for i, sc in enumerate(scenes, 1):
        sc["n"] = i
    return {"scenes": scenes}


def _scene(sec: dict[str, Any], dur: float, kind: str, voice: bool = True) -> dict[str, Any]:
    return {
        "n": 0,
        "duration_s": round(dur, 2),
        "kind": kind,
        "visual_prompt": f"Cinematic close-up food shot, warm light, {sec['title']}",
        "voiceover": sec["text"] if voice else "",
        "on_screen_text": sec["title"],
        "realistic": kind == "veo",
    }


def _fake_motion(script: dict[str, Any]) -> dict[str, Any]:
    specs = [
        {"type": "title", "title": "Python: 3 ta sir", "subtitle": "oxirigacha ko'ring"},
        {
            "type": "code",
            "title": "Ro'yxatni teskari qilish",
            "language": "python",
            "code": "sonlar = [1, 2, 3, 4]\nprint(sonlar[::-1])\n# [4, 3, 2, 1]",
        },
        {
            "type": "bullets",
            "title": "Eslab qoling",
            "bullets": ["[::-1] nusxa yaratadi", "reverse() joyida o'zgartiradi"],
        },
    ]
    scenes = []
    for i, sec in enumerate(script["sections"]):
        scenes.append(
            {
                "n": i + 1,
                "duration_s": round(sec["end_s"] - sec["start_s"], 2),
                "kind": "motion",
                "motion": specs[i % len(specs)],
                "visual_prompt": "animated code scene",
                "voiceover": sec["text"],
                "on_screen_text": sec["title"],
                "realistic": False,
            }
        )
    return {"scenes": scenes}
