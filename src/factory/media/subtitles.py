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


def write_ass(words: list[Word], out: Path, size: tuple[int, int], font: str = "Liberation Sans") -> Path:
    w, h = size
    vertical = h > w
    fs = int(w / (11 if vertical else 22))
    margin_v = int(h * (0.28 if vertical else 0.08))  # above Shorts UI, never on the face center
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{fs},&H0000E6FF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{max(fs // 12, 3)},2,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for ch in group(words):
        parts = []
        for wd in ch:
            k = max(int(round((wd["end"] - wd["start"]) * 100)), 1)
            parts.append(f"{{\\k{k}}}{wd['word'].upper()}")
        txt = "{\\fad(60,40)}" + " ".join(parts)
        events.append(f"Dialogue: 0,{_ts_ass(ch[0]['start'])},{_ts_ass(ch[-1]['end'])},Cap,,0,0,0,,{txt}")
    out.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out


def whisper_align(audio: Path, script_words: list[Word], language: str) -> list[Word]:
    """Replace estimated timings with faster-whisper word timestamps when word counts line up."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        log.info("faster-whisper o'rnatilmagan; TTS vaqtlari ishlatiladi (uv sync --extra media)")
        return script_words
    model = WhisperModel("small", device="auto", compute_type="int8")
    segs, _ = model.transcribe(str(audio), language=language, word_timestamps=True)
    heard = [w for s in segs for w in (s.words or [])]
    if abs(len(heard) - len(script_words)) > max(3, len(script_words) * 0.1):
        log.warning("whisper so'z soni mos emas (%d vs %d); TTS vaqtlari", len(heard), len(script_words))
        return script_words
    out = []
    for i, sw in enumerate(script_words):
        hw = heard[min(i, len(heard) - 1)]
        out.append({"word": sw["word"], "start": float(hw.start), "end": float(hw.end)})
    return out
