"""Captions. Words are spelled from the script; timings from TTS or faster-whisper."""

import logging
import re
from pathlib import Path
from typing import Any

log = logging.getLogger("factory")
Word = dict[str, Any]


def _ts_srt(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _ts_ass(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def group(words: list[Word], max_words: int = 3, max_gap: float = 0.6) -> list[list[Word]]:
    chunks: list[list[Word]] = []
    for w in words:
        if (
            chunks
            and len(chunks[-1]) < max_words
            and w["start"] - chunks[-1][-1]["end"] < max_gap
            and not re.search(r"[.!?]$", chunks[-1][-1]["word"])
        ):
            chunks[-1].append(w)
        else:
            chunks.append([w])
    return chunks


def write_srt(words: list[Word], out: Path) -> Path:
    lines = []
    for i, ch in enumerate(group(words), 1):
        text = " ".join(w["word"] for w in ch)
        lines += [str(i), f"{_ts_srt(ch[0]['start'])} --> {_ts_srt(ch[-1]['end'])}", text, ""]
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


COLORS = {  # ASS colours are &HBBGGRR
    "yellow": "&H0000E6FF",
    "white": "&H00FFFFFF",
    "red": "&H003C3CFF",
    "green": "&H0050E650",
    "blue": "&H00FFA040",
    "orange": "&H00008CFF",
    "pink": "&H00B469FF",
}
ANIMS = ("fade", "pop", "left", "right", "down", "up", "none")
POSITIONS = ("bottom", "middle", "top")


def write_ass(
    words: list[Word],
    out: Path,
    size: tuple[int, int],
    font: str = "Liberation Sans",
    style: dict | None = None,
) -> Path:
    """Karaoke captions. style: anim (how each line enters: fade|pop|left|right|down=from the top|up=from
    below|none), pos (bottom|middle|top), size (scale), color (name from COLORS)."""
    st = style or {}
    w, h = size
    vertical = h > w
    fs = int(w / (11 if vertical else 22) * min(max(float(st.get("size", 1.0)), 0.5), 2.0))
    margin_v = int(h * (0.28 if vertical else 0.08))  # above Shorts UI, never on the face center
    pos = st.get("pos", "bottom") if st.get("pos") in POSITIONS else "bottom"
    an, x, y = {
        "bottom": (2, w // 2, h - margin_v),
        "middle": (5, w // 2, h // 2),
        "top": (8, w // 2, int(h * 0.14)),
    }[pos]
    color = COLORS.get(str(st.get("color", "yellow")), COLORS["yellow"])
    anim = st.get("anim", "fade") if st.get("anim") in ANIMS else "fade"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{fs},{color},&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{max(fs // 12, 3)},2,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    dx, dy = int(w * 0.6), int(h * 0.12)
    enter = {
        "fade": "{\\fad(60,40)}",
        "pop": f"{{\\an{an}\\pos({x},{y})\\fad(40,40)\\fscx70\\fscy70\\t(0,140,\\fscx100\\fscy100)}}",
        "left": f"{{\\an{an}\\move({x - dx},{y},{x},{y},0,180)\\fad(0,40)}}",
        "right": f"{{\\an{an}\\move({x + dx},{y},{x},{y},0,180)\\fad(0,40)}}",
        "down": f"{{\\an{an}\\move({x},{y - dy},{x},{y},0,180)\\fad(60,40)}}",
        "up": f"{{\\an{an}\\move({x},{y + dy},{x},{y},0,180)\\fad(60,40)}}",
        "none": "",
    }[anim]
    if anim in ("fade", "none") and pos != "bottom":
        enter = f"{{\\an{an}\\pos({x},{y})}}" + enter
    events = []
    for ch in group(words):
        parts = []
        for wd in ch:
            k = max(int(round((wd["end"] - wd["start"]) * 100)), 1)
            parts.append(f"{{\\k{k}}}{wd['word'].upper()}")
        txt = enter + " ".join(parts)
        events.append(f"Dialogue: 0,{_ts_ass(ch[0]['start'])},{_ts_ass(ch[-1]['end'])},Cap,,0,0,0,,{txt}")
    out.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out


def whisper_words(audio: Path, language: str | None = None, vad: bool = False) -> list[Any] | None:
    """faster-whisper word timestamps (None when it is not installed). Tries the GPU, falls back to CPU
    when CUDA libraries are missing (the error only shows up while decoding, so segments are consumed here)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        log.info("faster-whisper o'rnatilmagan (uv sync --extra media)")
        return None
    from factory.media.ffmpeg import pcm16k

    pcm = pcm16k(audio)
    for device, ctype in (("auto", "int8"), ("cpu", "int8")):
        try:
            model = WhisperModel("small", device=device, compute_type=ctype)
            segs, _ = model.transcribe(pcm, language=language or None, word_timestamps=True, vad_filter=vad)
            return [w for s in segs for w in (s.words or [])]
        except RuntimeError as e:
            if device == "cpu":
                raise
            log.info("whisper GPU ishlamadi, CPU: %s", str(e)[:120])
    return None


def whisper_align(audio: Path, script_words: list[Word], language: str) -> list[Word]:
    """Replace estimated timings with faster-whisper word timestamps when word counts line up."""
    heard = whisper_words(audio, language)
    if heard is None:
        return script_words
    if abs(len(heard) - len(script_words)) > max(3, len(script_words) * 0.1):
        log.warning("whisper so'z soni mos emas (%d vs %d); TTS vaqtlari", len(heard), len(script_words))
        return script_words
    out = []
    for i, sw in enumerate(script_words):
        hw = heard[min(i, len(heard) - 1)]
        out.append({"word": sw["word"], "start": float(hw.start), "end": float(hw.end)})
    return out
