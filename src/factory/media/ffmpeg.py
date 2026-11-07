"""Small FFmpeg/ffprobe wrapper."""

import json
import subprocess
from pathlib import Path
from typing import Any


class FFmpegError(RuntimeError):
    pass


def run(args: list[str], timeout: int = 1800) -> str:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if r.returncode != 0:
        raise FFmpegError(f"ffmpeg xato: {r.stderr[-800:]}")
    return r.stderr


def run_stderr(args: list[str], timeout: int = 1800) -> str:
    """Run with info logging (for filters like blackdetect that log to stderr)."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-y", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if r.returncode != 0:
        raise FFmpegError(f"ffmpeg xato: {r.stderr[-800:]}")
    return r.stderr


def probe(path: Path) -> dict[str, Any]:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode != 0:
        raise FFmpegError(f"ffprobe xato: {r.stderr[-300:]}")
    return json.loads(r.stdout)


def duration(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def esc_text(t: str) -> str:
    """Escape text for drawtext."""
    return (
        t.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%").replace(",", "\\,")
    )
