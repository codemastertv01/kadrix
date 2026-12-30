"""Multi-language dubbing of a finished video (free: claude -p translation + edge-tts voices).

The clips, music and the clips' own sound stay; only the voiceover, the captions and the metadata change.
Output: production/<slot>/dub/<lang>/{text.json, voice.wav, captions.ass, final.mp4}. The translated title
and description are also added to package.json `localizations`, so the private upload carries them."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from factory.content.llm import run_skill_json
from factory.media import audio, edit, subtitles, tts
from factory.media.voices import LANGUAGES, resolve_voice
from factory.pipeline import Production, get_slot
from factory.settings import get_settings

log = logging.getLogger("factory")
WORDS_PER_S = 2.6

SCHEMA = {
    "type": "object",
    "required": ["scenes", "title", "description"],
    "properties": {
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["n", "text"],
                "properties": {"n": {"type": "integer"}, "text": {"type": "string"}},
            },
        },
        "title": {"type": "string", "minLength": 1, "maxLength": 100},
        "description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 30},
    },
}


class DubError(RuntimeError):
    pass


def possible(prod: Production) -> bool:
    return bool(prod.cfg.voiceover) and (prod.dir / "video_raw.mp4").exists()


def languages_for(channel_lang: str) -> list[str]:
    """Languages our caption font and free voices cover, minus the video's own."""
    return [c for c in LANGUAGES if c != channel_lang]


def dub_dir(prod: Production, lang: str) -> Path:
    d = prod.dir / "dub" / lang
    d.mkdir(parents=True, exist_ok=True)
    return d


def _meta(prod: Production) -> dict[str, Any]:
    try:
        return json.loads((prod.dir / "package.json").read_text("utf-8"))["metadata"]
    except (OSError, KeyError, ValueError):
        return {"title": prod.slot.title or prod.slot.id, "description": "", "tags": []}


def translate(prod: Production, lang: str) -> dict[str, Any]:
    d = dub_dir(prod, lang)
    cache = d / "text.json"
    if cache.exists():
        return json.loads(cache.read_text("utf-8"))
    scenes = prod.storyboard()["scenes"]
    meta = _meta(prod)
    src = [
        {
            "n": sc["n"],
            "text": sc.get("voiceover", ""),
            "seconds": float(sc["duration_s"]),
            "max_words": max(2, int(float(sc["duration_s"]) * WORDS_PER_S)),
        }
        for sc in scenes
    ]
    instr = (
        f"DUBBING. Translate this finished video from `{prod.cfg.language}` into `{lang}` "
        f"({LANGUAGES.get(lang, lang)}). For every scene write what the narrator says in `{lang}`: natural "
        "spoken language a native would use (not word for word), same meaning, same hook energy, and never "
        "more than `max_words` words so it fits the scene's seconds. A scene with empty text stays empty. "
        "Also write an SEO title (≤ 70 characters, searchable in that language), a description adapted for "
        "that audience (keep links/hashtags), and tags people really search in that language."
    )

    def fake() -> dict[str, Any]:
        return {
            "scenes": [{"n": s["n"], "text": f"[{lang}] {s['text']}" if s["text"] else ""} for s in src],
            "title": f"[{lang}] {meta['title']}"[:100],
            "description": meta.get("description", ""),
            "tags": list(meta.get("tags", []))[:30],
        }

    res = run_skill_json(
        "script-writer",
        instr,
        SCHEMA,
        context={"scenes": src, "title": meta["title"], "description": meta.get("description", "")},
        fake=fake,
    )
    by_n = {s["n"]: s for s in res["scenes"]}
    for s in src:  # keep the word budget even when the model ignored it
        text = (by_n.get(s["n"]) or {}).get("text", "").strip() if s["text"].strip() else ""
        words = text.split()
        if len(words) > s["max_words"] * 1.3:
            text = " ".join(words[: int(s["max_words"] * 1.3)])
        by_n[s["n"]] = {"n": s["n"], "text": text}
    res["scenes"] = [by_n[s["n"]] for s in src]
    cache.write_text(json.dumps(res, ensure_ascii=False, indent=2), "utf-8")
    return res


def dub(slot_id: str, lang: str, on_step: Callable[[str], None] | None = None) -> Path:
    prod = Production(get_slot(slot_id))
    if lang == prod.cfg.language or lang not in LANGUAGES:
        raise DubError(f"til: {lang}")
    if not prod.cfg.voiceover:
        raise DubError("bu kanal videolarida ovoz (diktor) yo'q — dublyaj qiladigan narsa yo'q")
    raw = prod.dir / "video_raw.mp4"
    if not raw.exists():
        raise DubError("video_raw.mp4 yo'q (Montaj Pro videosi yoki hali yig'ilmagan)")
    d = dub_dir(prod, lang)
    out = d / "final.mp4"
    if out.exists():
        return out
    step = on_step or (lambda _s: None)
    step("translate")
    tr = translate(prod, lang)
    texts = {s["n"]: s["text"] for s in tr["scenes"]}
    step("voice")
    work = d / "voice"
    work.mkdir(exist_ok=True)
    voice = resolve_voice(lang)
    parts, words, t = [], [], 0.0
    for sc in prod.storyboard()["scenes"]:
        dur = float(sc["duration_s"])
        text = texts.get(sc["n"], "")
        if not prod.cfg.voiceover or not text or sc.get("veo_speech"):
            wav = work / f"vo_{sc['n']:02d}.wav"
            audio.silence(dur, wav)
        else:
            wav, w = tts.scene_voice(
                text, dur, work, sc["n"], lang, prod.slot.channel_id, voice, prod.cfg.voice_rate,
                engine="edge" if get_settings().tts_engine in ("elevenlabs", "gemini") else "",
            )  # fmt: skip
            words += [
                {"word": x["word"], "start": round(x["start"] + t, 3), "end": round(x["end"] + t, 3)}
                for x in w
            ]
        parts.append(wav)
        t += dur
    edit.concat_audio(parts, d / "voice.wav")
    step("captions")
    style = prod.style()
    ass = None
    if prod.cfg.captions and style["captions"].get("on", True) and words:
        subtitles.write_srt(words, d / "captions.srt")
        ass = subtitles.write_ass(words, d / "captions.ass", prod.size, style=style["captions"])
    step("render")
    clip_audio = prod.dir / "clip_audio.wav"
    mix = style["mix"]
    audio.mix_and_normalize(
        d / "voice.wav",
        audio.pick_music(get_settings().music_dir, prod.slot.id),  # same track as the original
        t,
        d / "audio.wav",
        bed=clip_audio if clip_audio.exists() else None,
        narration=prod.cfg.voiceover,
        music_gain=mix["music"],
        bed_gain=mix["clip"],
        voice_gain=mix["voice"],
    )
    body = d / "final_body.mp4" if prod.intro_state().get("applied") else out
    edit.final_render(raw, d / "audio.wav", ass, body)
    if body != out:
        from factory.media import cover

        cover.prepend_cover(
            body, prod.dir / "cover_frame.jpg", float(prod.intro_state().get("s", 0.4)), prod.size, out
        )
    _localize(prod, lang, tr)
    return out


def _localize(prod: Production, lang: str, tr: dict[str, Any]) -> None:
    p = prod.dir / "package.json"
    if not p.exists():
        return
    pkg = json.loads(p.read_text("utf-8"))
    locs = pkg.setdefault("metadata", {}).setdefault("localizations", {})
    locs.setdefault(lang, {"title": tr["title"][:100], "description": tr.get("description", "")})
    p.write_text(json.dumps(pkg, ensure_ascii=False, indent=2), "utf-8")


def dubs(slot_id: str) -> list[dict[str, Any]]:
    """Finished and started dubs of a video."""
    from factory.pipeline import slot_dir

    root = slot_dir(slot_id) / "dub"
    out = []
    for d in sorted(root.glob("*")) if root.exists() else []:
        if not d.is_dir():
            continue
        title = ""
        if (d / "text.json").exists():
            title = json.loads((d / "text.json").read_text("utf-8")).get("title", "")
        out.append({"lang": d.name, "ready": (d / "final.mp4").exists(), "title": title})
    return out
