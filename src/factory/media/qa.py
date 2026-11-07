"""Automatic QA -> qa.json (pass/fail with reasons)."""

import json
import re
from pathlib import Path
from typing import Any

from factory.content.llm import run_skill_json
from factory.content.schemas import POLICY
from factory.media import ffmpeg
from factory.media.audio import measure_lufs


def _norm_words(text: str) -> list[str]:
    return re.findall(r"[\w'ʻʼ’-]+", text.lower())


def caption_match(srt: Path, script_text: str) -> float:
    cap = []
    for line in srt.read_text(encoding="utf-8").splitlines():
        if line and not line.isdigit() and "-->" not in line:
            cap += _norm_words(line)
    ref = _norm_words(script_text)
    if not ref:
        return 1.0
    hits = sum(1 for a, b in zip(cap, ref, strict=False) if a == b)
    return hits / max(len(ref), len(cap))


def black_segments(video: Path, min_s: float = 1.0) -> list[tuple[float, float]]:
    err = ffmpeg.run_stderr(
        ["-i", str(video), "-vf", f"blackdetect=d={min_s}:pix_th=0.10", "-an", "-f", "null", "-"]
    )
    return [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)]


def sample_frames(video: Path, out_dir: Path, n: int = 6) -> list[Path]:
    d = ffmpeg.duration(video)
    frames = []
    for i in range(n):
        t = d * (i + 0.5) / n
        p = out_dir / f"frame_{i}.jpg"
        ffmpeg.run(["-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=540:-2", str(p)])
        frames.append(p)
    return frames


def run_qa(
    video: Path,
    srt: Path,
    script_text: str,
    target_s: float,
    size: tuple[int, int],
    out_dir: Path,
    tolerance_s: float = 2.0,
) -> dict[str, Any]:
    info = ffmpeg.probe(video)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    dur = float(info["format"]["duration"])
    checks: dict[str, dict[str, Any]] = {}

    def add(name: str, ok: bool, detail: Any) -> None:
        checks[name] = {"pass": bool(ok), "detail": detail}

    add(
        "duration",
        abs(dur - target_s) <= tolerance_s,
        f"{dur:.1f}s (maqsad {target_s:.0f}±{tolerance_s:.0f}s)",
    )
    res = (int(v["width"]), int(v["height"])) if v else (0, 0)
    add("resolution", res == tuple(size), f"{res[0]}x{res[1]} (kerak {size[0]}x{size[1]})")
    add("audio", a is not None, "bor" if a else "audio yo'q")
    lufs = measure_lufs(video) if a else None
    add("loudness", lufs is not None and abs(lufs + 14) <= 2.0, f"{lufs} LUFS (maqsad -14)")
    blacks = black_segments(video)
    add("black_frames", not blacks, blacks or "yo'q")
    cm = caption_match(srt, script_text)
    add("captions", cm >= 0.95, f"{cm:.0%} script bilan mos")

    frames = sample_frames(video, out_dir)
    policy = run_skill_json(
        "video-editor",
        "QA review: look at these 6 frames and the script. Check YouTube policy risks: "
        "misleading/inauthentic claims, real people or brands, violence, medical/financial "
        "claims, unreadable on-screen text, low-effort repetitive content. "
        "Return pass=false only for real problems; list each issue in Uzbek.",
        POLICY,
        context={"script": script_text},
        attachments=frames,
        fake=lambda: {"pass": True, "issues": []},
    )
    add("policy", policy["pass"], policy["issues"] or "muammo yo'q")
    result = {
        "pass": all(c["pass"] for c in checks.values()),
        "checks": checks,
        "reasons": [f"{k}: {c['detail']}" for k, c in checks.items() if not c["pass"]],
    }
    (out_dir / "qa.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), "utf-8")
    return result
