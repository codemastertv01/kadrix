"""Long video → Shorts. Free: faster-whisper transcript, claude -p picks the moments (rules offline), FFmpeg
cuts each to 9:16 (blurred full-frame background, nothing cropped away), burns karaoke captions and a hook
line for the first seconds. Output files + meta; the panel/bot put them in a Studio project for a final touch."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from factory.content.llm import run_skill_json
from factory.media import ffmpeg, subtitles

log = logging.getLogger("factory")
Word = dict[str, Any]
SIZE = (1080, 1920)
MIN_S, MAX_S, IDEAL_S = 15.0, 58.0, 35.0
HOOK_S = 2.8

SCHEMA = {
    "type": "object",
    "required": ["clips"],
    "properties": {
        "clips": {
            "type": "array",
            "minItems": 1,
            "maxItems": 8,
            "items": {
                "type": "object",
                "required": ["start", "end", "title", "hook"],
                "properties": {
                    "start": {"type": "number", "minimum": 0},
                    "end": {"type": "number", "minimum": 0},
                    "title": {"type": "string", "maxLength": 100},
                    "hook": {"type": "string", "maxLength": 60},
                    "why": {"type": "string"},
                },
            },
        }
    },
}


# ------------------------------------------------------------------------------- transcript
def transcribe(src: Path, language: str | None = None) -> list[Word]:
    """Word timings of the whole video ([] when faster-whisper is missing or there is no speech)."""
    heard = subtitles.whisper_words(src, language or None, vad=True)
    if heard is None:
        log.info("faster-whisper yo'q: shorts faqat vaqt bo'yicha kesiladi")
        return []
    return [
        {"word": w.word.strip(), "start": round(float(w.start), 2), "end": round(float(w.end), 2)}
        for w in heard
        if w.word.strip()
    ]


def sentences(words: list[Word]) -> list[dict[str, Any]]:
    """Group words into sentences (by punctuation or a pause ≥ 0.8 s)."""
    out: list[dict[str, Any]] = []
    cur: list[Word] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if re.search(r"[.!?…]$", w["word"]) or nxt is None or nxt["start"] - w["end"] >= 0.8:
            out.append(
                {"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["word"] for x in cur)}
            )
            cur = []
    return out


# ------------------------------------------------------------------------------- choosing moments
HOOKY = re.compile(
    r"\?|!|\d|\b(how|why|what|secret|never|best|worst|nega|qanday|sir|hech|eng|почему|как|секрет)\b", re.I
)


def rule_pick(words: list[Word], duration: float, n: int = 3) -> list[dict[str, Any]]:
    """Offline choice: windows made of whole sentences, ~35 s, scored by hook words in the first sentence
    and speech density; no overlaps. Silent videos are cut into even parts."""
    sents = sentences(words)
    if not sents:
        step = max(duration / max(n, 1), MIN_S)
        out = []
        for i in range(n):
            a = i * step
            if a + MIN_S > duration:
                break
            out.append(
                {"start": round(a, 2), "end": round(min(a + IDEAL_S, duration), 2), "title": "", "hook": ""}
            )
        return out
    cands = []
    for i, s in enumerate(sents):
        j, end = i, s["end"]
        while j + 1 < len(sents) and sents[j + 1]["end"] - s["start"] <= MAX_S and end - s["start"] < IDEAL_S:
            j += 1
            end = sents[j]["end"]
        length = end - s["start"]
        if length < MIN_S:
            continue
        body = [w for w in words if s["start"] <= w["start"] <= end]
        score = len(HOOKY.findall(s["text"])) * 3 + len(body) / length - abs(length - IDEAL_S) / 20
        cands.append({"start": s["start"], "end": end, "score": score, "text": s["text"]})
    chosen: list[dict[str, Any]] = []
    for c in sorted(cands, key=lambda c: -c["score"]):
        if all(c["end"] <= x["start"] or c["start"] >= x["end"] for x in chosen):
            chosen.append(c)
        if len(chosen) >= n:
            break
    chosen.sort(key=lambda c: c["start"])
    return [
        {
            "start": round(c["start"], 2),
            "end": round(c["end"], 2),
            "title": c["text"][:80],
            "hook": _hook(c["text"]),
        }
        for c in chosen
    ]


def _hook(text: str) -> str:
    words = text.split()
    return " ".join(words[:6]).strip(" ,.;:") if words else ""


def fix(clips: list[dict[str, Any]], words: list[Word], duration: float) -> list[dict[str, Any]]:
    """Clamp to the video, MIN..MAX length, snap edges to word boundaries, drop overlaps."""
    out: list[dict[str, Any]] = []
    for c in sorted(clips, key=lambda c: float(c["start"])):
        a = max(0.0, min(float(c["start"]), duration))
        b = max(a, min(float(c["end"]), duration))
        if words:  # never cut a word in half
            before = [w["start"] for w in words if w["start"] <= a + 0.05]
            a = max(before) if before and a - max(before) < 1.5 else a
            after = [w["end"] for w in words if w["end"] >= b - 0.05]
            b = min(after) if after and min(after) - b < 1.5 else b
        if b - a > MAX_S:
            b = a + MAX_S
        if b - a < MIN_S:
            b = min(duration, a + MIN_S)
            if b - a < MIN_S:
                continue
        if out and a < out[-1]["end"]:
            continue
        out.append({**c, "start": round(max(a - 0.1, 0), 2), "end": round(min(b + 0.25, duration), 2)})
    return out


def pick(words: list[Word], duration: float, n: int, language: str, brief: str = "") -> list[dict[str, Any]]:
    lines = [f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in sentences(words)]
    instr = (
        f"REPURPOSE A LONG VIDEO INTO {n} YOUTUBE SHORTS. Below is the transcript with seconds. Pick the {n} "
        f"strongest self-contained moments, each {MIN_S:.0f}–{MAX_S:.0f} s (ideal ~{IDEAL_S:.0f} s): it must make "
        "sense without the rest of the video, open with a hook in the first 2 seconds (a question, a bold claim, "
        "a surprising number, the payoff shown first) and end on a payoff, not mid-thought. No overlaps. Start "
        "and end on sentence boundaries from the transcript. `hook` = ≤ 6 words shown on screen for the first "
        f"seconds; `title` = a searchable Shorts title. Language of hook/title: `{language}`."
        + (f" Owner's note: {brief}" if brief else "")
    )
    if not lines:
        return rule_pick(words, duration, n)
    try:
        res = run_skill_json(
            "content-strategist",
            instr,
            SCHEMA,
            context={"duration_s": round(duration, 1), "transcript": "\n".join(lines)[:60000]},
            fake=lambda: {
                "clips": rule_pick(words, duration, n)
                or [{"start": 0, "end": min(duration, IDEAL_S), "title": "", "hook": ""}]
            },
        )
        clips = res["clips"]
    except Exception as e:  # noqa: BLE001 - never fail the job because of the chooser
        log.warning("shorts tanlovi claude orqali bo'lmadi, qoidalar: %s", e)
        clips = rule_pick(words, duration, n)
    return clips[:n]


# ------------------------------------------------------------------------------- cutting
def _ass_with_hook(words: list[Word], hook: str, out: Path, style: dict | None = None) -> Path | None:
    if not words and not hook:
        return None
    subtitles.write_ass(words, out, SIZE, style=style or {"pos": "bottom", "anim": "pop"})
    if hook:
        w, h = SIZE
        txt = hook.upper().replace("{", "(").replace("}", ")")
        line = (
            f"Dialogue: 1,0:00:00.00,0:00:0{HOOK_S:.2f},Cap,,0,0,0,,"
            f"{{\\an8\\pos({w // 2},{int(h * 0.12)})\\fs{int(w / 13)}\\fad(80,200)}}{txt}"
        )
        out.write_text(out.read_text("utf-8") + line + "\n", "utf-8")
    return out


def cut(src: Path, start: float, end: float, words: list[Word], hook: str, out: Path) -> Path:
    """One 1080x1920 short: blurred cover background + the whole frame fitted on top + captions."""
    w, h = SIZE
    local = [
        {"word": x["word"], "start": round(x["start"] - start, 3), "end": round(x["end"] - start, 3)}
        for x in words
        if x["start"] >= start - 0.01 and x["end"] <= end + 0.01
    ]
    ass = _ass_with_hook(local, hook, out.with_suffix(".ass"))
    chain = (
        f"[0:v]split=2[a][b];[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
        f"boxblur=24:2,eq=brightness=-0.08[bg];[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30"
    )
    if ass:
        p = str(ass.resolve()).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        chain += f",ass='{p}'"
    chain += "[v]"
    info = ffmpeg.probe(src)
    has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
    ffmpeg.run(
        [
            "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(src),
            "-filter_complex", chain, "-map", "[v]", *(["-map", "0:a:0"] if has_audio else []),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            *(["-c:a", "aac", "-b:a", "160k", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11"] if has_audio else []),
            "-movflags", "+faststart", str(out),
        ]
    )  # fmt: skip
    return out


def make_shorts(
    src: Path,
    out_dir: Path,
    *,
    language: str = "",
    n: int = 3,
    brief: str = "",
    words: list[Word] | None = None,
) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    duration = ffmpeg.duration(src)
    if duration < MIN_S + 5:
        raise ValueError("video juda qisqa (Shorts uchun uzun video kerak)")
    tr = out_dir / "transcript.json"
    if words is None:
        words = json.loads(tr.read_text("utf-8")) if tr.exists() else transcribe(src, language or None)
        tr.write_text(json.dumps(words, ensure_ascii=False), "utf-8")
    clips = fix(pick(words, duration, n, language or "en", brief), words, duration)
    if not clips:
        clips = fix(rule_pick(words, duration, n), words, duration)
    result = []
    for i, c in enumerate(clips, 1):
        out = out_dir / f"short_{i:02d}.mp4"
        cut(src, c["start"], c["end"], words, c.get("hook", ""), out)
        result.append({**c, "n": i, "file": out.name, "seconds": round(c["end"] - c["start"], 1)})
    (out_dir / "shorts.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    return result


# ------------------------------------------------------------------------------- sources
def from_slot(slot_id: str, n: int = 3) -> tuple[Path, list[dict[str, Any]]]:
    from factory.pipeline import Production, get_slot

    prod = Production(get_slot(slot_id))
    src = prod.dir / "final.mp4"
    if not src.exists():
        raise ValueError("final.mp4 yo'q")
    words = None
    wp = prod.dir / "words.json"
    if wp.exists() and not prod.intro_state().get("applied"):
        words = json.loads(wp.read_text("utf-8"))  # exact script words, no transcription needed
    out_dir = prod.dir / "shorts"
    return out_dir, make_shorts(src, out_dir, language=prod.cfg.language, n=n, words=words)


def to_studio(owner_id: int, name: str, out_dir: Path, shorts: list[dict[str, Any]]) -> dict[str, Any]:
    """A Studio project holding every short as a media file (first one on the timeline) for a final touch."""
    import shutil

    from factory.studio import store
    from factory.studio.timeline import Timeline

    p = store.create(owner_id, f"Shorts — {name}"[:80])
    media = store.pdir(p["id"]) / "media"
    first = None
    for s in shorts:
        tmp = media / f"_up_{s['file']}"
        shutil.copyfile(out_dir / s["file"], tmp)
        a = store.add_asset(p, tmp, f"short_{s['n']:02d}.mp4")
        first = first or a
    if first:
        p["timeline"] = Timeline.model_validate(
            {
                "clips": [{"id": "c01", "asset": first["id"]}],
                "output": {"aspect": "9:16", "resolution": "1080p"},
            }
        ).model_dump(by_alias=True)
    p["shorts"] = [{k: s.get(k) for k in ("n", "title", "hook", "start", "end", "seconds")} for s in shorts]
    store.save(p)
    return p
