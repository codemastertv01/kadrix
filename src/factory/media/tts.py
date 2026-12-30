"""Voiceover. Default free: edge-tts (neural, per-channel voice) -> Piper -> espeak-ng -> silence.
Gemini TTS / ElevenLabs are optional and paid (behind budget + DRY_RUN); refused -> edge-tts."""

import base64
import json
import logging
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

from factory import budget
from factory.budget import PaidCallRefused
from factory.media import ffmpeg
from factory.media.voices import VOICES, resolve_rate, resolve_voice
from factory.settings import get_settings

log = logging.getLogger("factory")
Word = dict[str, Any]  # {"word": str, "start": float, "end": float}


def _espeak_voice(lang: str) -> str:
    return {"uz": "uz", "ru": "ru", "en": "en-us"}.get(lang, "en-us")


def synth_raw(
    text: str, out: Path, lang: str, channel_id: str, voice: str = "", rate: str = "", engine: str = ""
) -> tuple[Path, list[Word] | None]:
    """Render `text` to WAV. Returns (path, exact word timings or None).
    `engine` overrides TTS_ENGINE for one job (e.g. ElevenLabs the owner paid for in Telegram)."""
    s = get_settings()
    engine = engine or s.tts_engine
    voice, rate = resolve_voice(lang, voice), resolve_rate(rate)
    if not text.strip():
        ffmpeg.run(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "0.5", str(out)])
        return out, []
    if engine == "gemini" and not s.dry_run:
        try:
            return _gemini(text, out, channel_id)
        except PaidCallRefused as e:
            log.info("gemini tts refused, bepul TTS: %s", e)
    if engine == "elevenlabs" and not s.dry_run:
        try:
            return _elevenlabs(text, out, channel_id)
        except PaidCallRefused as e:
            log.info("elevenlabs refused, bepul TTS: %s", e)
    if engine in ("edge", "auto", "gemini", "elevenlabs"):
        # The service sometimes returns no audio for one voice+sentence: try the same voice once more,
        # then the language's other voices, before falling back to robotic local TTS.
        alts = [v for v, _ in VOICES.get(lang, []) if v != voice]
        for v in [voice, voice, *alts]:
            try:
                return _edge(text, out, v, rate)
            except Exception as e:  # noqa: BLE001 - offline / service change -> next voice
                log.warning("edge-tts (%s) ishlamadi: %s", v, e)
    if engine in ("auto", "piper") and s.piper_model and shutil.which("piper"):
        subprocess.run(
            ["piper", "--model", s.piper_model, "--output_file", str(out)],
            input=text,
            text=True,
            check=True,
            capture_output=True,
        )
        return out, None
    if engine in ("auto", "espeak", "piper", "elevenlabs", "gemini") and shutil.which("espeak-ng"):
        subprocess.run(
            ["espeak-ng", "-v", _espeak_voice(lang), "-s", "165", "-w", str(out), text],
            check=True,
            capture_output=True,
        )
        return out, None
    words = len(text.split())
    ffmpeg.run(
        [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:sample_rate=44100",
            "-af",
            "volume=0.05",
            "-t",
            f"{max(words / 2.5, 0.5):.2f}",
            str(out),
        ]
    )
    return out, None


def _edge(text: str, out: Path, voice: str, rate: str) -> tuple[Path, list[Word]]:
    """Free Microsoft neural TTS with exact word timings."""
    import asyncio

    import edge_tts

    async def run() -> tuple[bytes, list[Word]]:
        com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
        audio, words = bytearray(), []
        async for ch in com.stream():
            if ch["type"] == "audio":
                audio += ch["data"]
            elif ch["type"] == "WordBoundary":
                st = ch["offset"] / 1e7
                words.append({"word": ch["text"], "start": st, "end": st + ch["duration"] / 1e7})
        return bytes(audio), words

    audio, words = asyncio.run(run())
    if not audio:
        raise RuntimeError("edge-tts bo'sh audio qaytardi")
    mp3 = out.with_suffix(".mp3")
    mp3.write_bytes(audio)
    ffmpeg.run(["-i", str(mp3), "-ar", "44100", "-ac", "1", str(out)])
    # Captions must be spelled from the script: map script words onto service timings.
    script_words = text.split()
    if len(words) == len(script_words):
        words = [dict(w, word=sw) for w, sw in zip(words, script_words, strict=True)]
    else:
        words = []  # mismatch -> caller falls back to proportional timings
    return out, words


def gemini_cost(text: str) -> float:
    """~2.5 words/s, 25 audio tokens/s, $10 per 1M output tokens (+ tiny input cost)."""
    secs = max(len(text.split()) / 2.5, 1.0)
    return round(secs * 25 * get_settings().gemini_tts_price_per_1m / 1_000_000 + 0.001, 4)


def _gemini(text: str, out: Path, channel_id: str) -> tuple[Path, list[Word] | None]:
    s = get_settings()
    cost = gemini_cost(text)
    budget.authorize(channel_id, "gemini-tts", cost)
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=s.gemini_api_key)
    prompt = f"{s.gemini_tts_style}\n\n{text}" if s.gemini_tts_style else text
    r = client.models.generate_content(
        model=s.gemini_tts_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=s.gemini_tts_voice)
                )
            ),
        ),
    )
    pcm = out.with_suffix(".pcm")
    pcm.write_bytes(r.candidates[0].content.parts[0].inline_data.data)  # s16le 24 kHz mono
    ffmpeg.run(["-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(pcm), str(out)])
    budget.record(channel_id, "gemini-tts", cost, text[:60])
    return out, None


def _elevenlabs(text: str, out: Path, channel_id: str) -> tuple[Path, list[Word]]:
    s = get_settings()
    cost = len(text) / 1000 * s.elevenlabs_price_per_1k_chars
    budget.authorize(channel_id, "elevenlabs", cost)
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{s.elevenlabs_voice_id}/with-timestamps",
        data=json.dumps({"text": text, "model_id": "eleven_multilingual_v2"}).encode(),
        headers={"xi-api-key": s.elevenlabs_api_key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        data = json.loads(r.read())
    mp3 = out.with_suffix(".mp3")
    mp3.write_bytes(base64.b64decode(data["audio_base64"]))
    ffmpeg.run(["-i", str(mp3), str(out)])
    budget.record(channel_id, "elevenlabs", cost, text[:60])
    al = data["alignment"]
    return out, _chars_to_words(
        al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]
    )


def _chars_to_words(chars: list[str], starts: list[float], ends: list[float]) -> list[Word]:
    words: list[Word] = []
    cur, st, prev_end = "", 0.0, 0.0
    for c, a, b in zip(chars, starts, ends, strict=False):
        if c.isspace():
            if cur:
                words.append({"word": cur, "start": st, "end": prev_end})
                cur = ""
            continue
        if not cur:
            st = a
        cur += c
        prev_end = b
    if cur:
        words.append({"word": cur, "start": st, "end": prev_end})
    return words


def estimate_timings(text: str, total_s: float, offset: float = 0.0) -> list[Word]:
    """Distribute words over duration proportionally to length."""
    words = text.split()
    if not words:
        return []
    weights = [len(w) + 1 for w in words]
    scale = total_s / sum(weights)
    out, t = [], offset
    for w, k in zip(words, weights, strict=True):
        d = k * scale
        out.append({"word": w, "start": round(t, 3), "end": round(t + d, 3)})
        t += d
    return out


def fit_to_duration(src: Path, target_s: float, out: Path) -> float:
    """Speed up (max 1.35x) if too long, pad silence if short. Returns speech length after fit."""
    d = ffmpeg.duration(src)
    usable = max(target_s - 0.15, 0.3)
    tempo = min(max(d / usable, 1.0), 1.35)
    af = f"atempo={tempo:.4f}," if tempo > 1.0 else ""
    ffmpeg.run(
        ["-i", str(src), "-af", f"{af}aresample=44100,apad", "-ac", "1", "-t", f"{target_s:.3f}", str(out)]
    )
    return min(d / tempo, target_s)


def scene_voice(
    text: str,
    target_s: float,
    workdir: Path,
    n: int,
    lang: str,
    channel_id: str,
    voice: str = "",
    rate: str = "",
    engine: str = "",
) -> tuple[Path, list[Word]]:
    raw, exact = synth_raw(text, workdir / f"vo_{n:02d}_raw.wav", lang, channel_id, voice, rate, engine)
    fitted = workdir / f"vo_{n:02d}.wav"
    raw_len = ffmpeg.duration(raw)
    speech = fit_to_duration(raw, target_s, fitted)
    if exact:  # non-empty exact timings
        k = speech / raw_len if raw_len else 1
        words = [{"word": w["word"], "start": w["start"] * k, "end": w["end"] * k} for w in exact]
    else:
        words = estimate_timings(text, speech)
    return fitted, words
