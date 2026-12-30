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
    dna = ctx.get("dna") or {}
    plan = ctx["slot"].get("scene_plan") or []
    if mode in ("veo", "flow") and fmt == "short":
        rules = "Short 9:16: every scene kind=veo, each scene <= 8 s."
    if dna.get("character"):
        rules += (
            " CHANNEL CHARACTER: the recurring character (dna.character.prompt) appears in most scenes; "
            "describe only action, framing and props in visual_prompt — the character description and "
            "style suffix are added automatically, do not paraphrase them."
        )
    if plan:
        rules += f" EXACT RHYTHM: exactly {len(plan)} scenes with durations {plan} seconds, in this order."
    if fmt == "short":
        rules += (
            " RETENTION (Shorts are judged on the first 2 seconds and on rewatches): scene 1 is the HOOK — "
            "open mid-action on the most satisfying or surprising moment of the payoff (the ooze, the "
            "sizzle, the reveal), never a greeting, logo, empty set-up or still ingredients. Every next "
            "scene shows a new visible change and cuts on motion; build curiosity toward the result. "
            "The last scene "
            "is the payoff hero shot and ends on a frame that visually matches scene 1 so the Short loops "
            "seamlessly. No fades to black, no outro."
        )
    chars = ctx.get("characters") or []
    if chars:
        rules += (
            " CHARACTER LIBRARY (context.characters): for every scene set `characters` = ids of the "
            "characters visible in it (empty for pure close-ups of objects/food) and `speaker` = id of the "
            "character who says the scene's voiceover line ('' = narrator). Lines a character says follow "
            "its speech_style and may use its catchphrases. Describe only actions in visual_prompt — the "
            "looks are added later."
        )
    if not ctx["channel"].get("voiceover", True):
        rules += " NO NARRATION: voiceover must be an empty string in every scene; tell the story visually."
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
    voice = ctx["channel"].get("character_voice", "")
    cards = _cards(ctx["channel"].get("id", ""), chars)
    res = normalize(
        res, fmt, economy, mode, dna=dna, voiceover=ctx["channel"].get("voiceover", True), characters=cards
    )
    if mode in ("veo", "flow"):
        add_audio_direction(res, dna, voice, characters=cards)
    if plan:
        res = apply_plan(res, plan)
    (out_dir / "storyboard.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), "utf-8")
    return res


def _cards(cid: str, brief: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Full approved cards (with look) for the characters the writers saw."""
    if not brief or not cid:
        return []
    from factory.characters import approved

    return approved(cid)


def scene_characters(sc: dict[str, Any], cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    want = {str(x).lower() for x in sc.get("characters") or []}
    found = [c for c in cards if c["id"] in want or c["name"].lower() in want]
    if not found and not sc.get("characters") and len(cards) == 1 and "characters" not in sc:
        return cards  # one main character and the writer said nothing: keep it consistent
    return found


def add_audio_direction(
    sb: dict[str, Any],
    dna: dict[str, Any],
    character_voice: str = "",
    characters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Veo/Flow generate sound with the picture: say what to hear. A scene line becomes the character's own
    speech when the owner described the voice (TTS is then skipped for that scene)."""
    au = (dna or {}).get("audio") or {}
    sfx = au.get("sfx") or "natural close-up sound effects of the action"
    for sc in sb["scenes"]:
        if sc.get("kind") not in ("veo", "flow"):
            continue
        line = (sc.get("voiceover") or "").strip()
        spk = next(
            (
                c
                for c in characters or []
                if sc.get("speaker") and sc["speaker"].lower() in (c["id"], c["name"].lower())
            ),
            None,
        )
        if line and spk and spk.get("voice"):
            sc["visual_prompt"] += (
                f' Audio: {spk["name"]} says "{line}" in a {spk["voice"]}; {sfx}; no music.'
            )
            sc["veo_speech"] = True
        elif line and character_voice:
            sc["visual_prompt"] += (
                f' Audio: the character says "{line}" in a {character_voice}; {sfx}; no music.'
            )
            sc["veo_speech"] = True
        else:
            sc["visual_prompt"] += f" Audio: {sfx}; no speech, no music, no on-screen text."
    return sb


def apply_plan(sb: dict[str, Any], plan: list[float]) -> dict[str, Any]:
    """Force the owner's rhythm: scene i gets plan[i] seconds; extra scenes are dropped."""
    scenes = sb["scenes"][: len(plan)]
    while len(scenes) < len(plan) and scenes:  # too few scenes: repeat the payoff angle
        scenes.append(dict(scenes[-1], n=len(scenes) + 1))
    for i, (sc, d) in enumerate(zip(scenes, plan, strict=False), 1):
        sc["n"], sc["duration_s"] = i, float(d)
    sb["scenes"] = scenes
    return sb


def compose_prompt(
    scene_prompt: str, dna: dict[str, Any] | None, characters: list[dict[str, Any]] | None = None
) -> str:
    """Character bible + scene action + channel style suffix, so every clip shows the same character.
    With the character library, exactly the looks of the characters in this scene are used."""
    dna = dna or {}
    ch = dna.get("character") or {}
    suffix = ((dna.get("visual_style") or {}).get("prompt_suffix") or "").strip()
    parts = []
    if characters is not None:
        from factory.characters import look_prompt

        look = look_prompt(characters)
        if look and look[:40] not in scene_prompt:
            parts.append(look)
    elif ch.get("prompt") and ch["prompt"][:40] not in scene_prompt:
        parts.append(ch["prompt"].rstrip(". "))
    parts.append(scene_prompt.rstrip(". "))
    if suffix and suffix[:30] not in scene_prompt:
        parts.append(suffix.rstrip(". "))
    return ". ".join(parts) + "."


def normalize(
    sb: dict[str, Any],
    fmt: str,
    economy: bool,
    mode: str = "veo",
    dna: dict[str, Any] | None = None,
    voiceover: bool = True,
    characters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    veo_total = 0.0
    character = bool((dna or {}).get("character"))
    for i, sc in enumerate(sb["scenes"], 1):
        sc["n"] = i
        if not voiceover:
            sc["voiceover"] = ""
        if mode == "motion" or (sc.get("kind") == "motion" and mode != "flow"):
            sc["kind"] = "motion"
            sc.setdefault("motion", {"type": "title", "title": sc.get("on_screen_text", "")})
            sc["realistic"] = False
            continue
        if characters:
            sc.setdefault("action", sc["visual_prompt"])
            here = scene_characters(sc, characters)
            sc["characters"] = [c["id"] for c in here]
            sc["visual_prompt"] = compose_prompt(sc["visual_prompt"], dna, here)
        elif dna:
            sc.setdefault("action", sc["visual_prompt"])  # what happens in this scene (shown first in UI)
            sc["visual_prompt"] = compose_prompt(sc["visual_prompt"], dna)
        if mode == "flow":  # owner makes the clip in Google Flow from this prompt
            sc["kind"] = "flow"
            sc["duration_s"] = min(float(sc["duration_s"]), 8.0)
            sc.setdefault("realistic", False)
            continue
        if mode == "image":
            sc["kind"], sc["realistic"] = "image", False
            continue
        kind = sc.get("kind") or ("veo" if fmt == "short" else "image")
        if economy and not character:  # character channels keep veo -> Flow fallback, never stills
            kind = "image"
        if kind == "veo":
            sc["duration_s"] = min(float(sc["duration_s"]), 8.0)
            if fmt == "long" and veo_total + sc["duration_s"] > VEO_MAX_LONG_S and not character:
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
