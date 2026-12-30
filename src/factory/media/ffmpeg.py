"""Small FFmpeg/ffprobe wrapper.

Finds an ffmpeg that can encode H.264 (libx264). Inside a Flatpak sandbox (e.g. the integrated
terminal of Flatpak VS Code) the sandbox's own ffmpeg usually lacks libx264, so the host's ffmpeg is
used through `flatpak-spawn --host`. FFMPEG_BIN in .env overrides the choice."""

import functools
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

ENCODER = "libx264"


class FFmpegError(RuntimeError):
    pass


def in_flatpak() -> bool:
    return os.path.exists("/.flatpak-info") or bool(os.environ.get("FLATPAK_ID"))


def _host(tool: str) -> list[str]:
    return ["flatpak-spawn", "--host", "--watch-bus", tool]


def _candidates() -> list[tuple[str, list[str], list[str]]]:
    env = os.environ.get("FFMPEG_BIN", "").strip()
    out: list[tuple[str, list[str], list[str]]] = []
    if env and env != "host":
        probe_bin = str(Path(env).with_name("ffprobe")) if "/" in env else "ffprobe"
        out.append((env, [env], [probe_bin]))
    if in_flatpak() and shutil.which("flatpak-spawn"):
        out.append(("host (flatpak-spawn)", _host("ffmpeg"), _host("ffprobe")))
    if env != "host" and shutil.which("ffmpeg"):
        out.append(("ffmpeg", ["ffmpeg"], ["ffprobe"]))
    return out


def _has_encoder(cmd: list[str]) -> bool:
    try:
        r = subprocess.run([*cmd, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and f" {ENCODER} " in r.stdout


@functools.lru_cache(maxsize=1)
def resolve() -> tuple[str, tuple[str, ...], tuple[str, ...], bool]:
    """(label, ffmpeg cmd, ffprobe cmd, has_libx264). First candidate with libx264 wins."""
    cands = _candidates()
    for label, ff, fp in cands:
        if _has_encoder(ff):
            return label, tuple(ff), tuple(fp), True
    if cands:
        label, ff, fp = cands[0]
        return label, tuple(ff), tuple(fp), False
    return "none", ("ffmpeg",), ("ffprobe",), False


def _with_cwd(cmd: tuple[str, ...]) -> list[str]:
    """flatpak-spawn must run in our cwd so relative paths (production/...) resolve on the host."""
    if cmd[:2] == ("flatpak-spawn", "--host"):
        return [cmd[0], cmd[1], f"--directory={os.getcwd()}", *cmd[2:]]
    return list(cmd)


def ffmpeg_cmd() -> list[str]:
    return _with_cwd(resolve()[1])


def ffprobe_cmd() -> list[str]:
    return _with_cwd(resolve()[2])


def encoder_ok() -> bool:
    return resolve()[3]


def require_encoder() -> None:
    if not encoder_ok():
        hint = (
            " Flatpak ichida ishlayapti: tizim terminalidan ishga tushiring"
            " yoki flatpak-spawn ruxsatini bering."
            if in_flatpak()
            else " To'liq ffmpeg o'rnating (Fedora: sudo dnf swap ffmpeg-free ffmpeg --allowerasing)."
        )
        raise FFmpegError(f"ffmpeg'da {ENCODER} (H.264) encoder yo'q ({resolve()[0]}).{hint}")


def run(args: list[str], timeout: int = 1800) -> str:
    cmd = [*ffmpeg_cmd(), "-hide_banner", "-loglevel", "error", "-y", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if r.returncode != 0:
        raise FFmpegError(f"ffmpeg xato: {r.stderr[-800:]}")
    return r.stderr


def pcm16k(src: Path, timeout: int = 1800):
    """Decode any media to 16 kHz mono float32 (numpy) for faster-whisper. Its own decoder (PyAV) breaks
    across av versions ("unexpected keyword metadata_errors"), so we decode with our ffmpeg."""
    import numpy as np

    cmd = [*ffmpeg_cmd(), "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar",
           "16000", "-f", "s16le", "-"]  # fmt: skip
    r = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    if r.returncode != 0:
        raise FFmpegError(f"ffmpeg xato: {r.stderr[-800:].decode(errors='replace')}")
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def run_stderr(args: list[str], timeout: int = 1800) -> str:
    """Run with info logging (for filters like blackdetect that log to stderr)."""
    cmd = [*ffmpeg_cmd(), "-hide_banner", "-nostats", "-y", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if r.returncode != 0:
        raise FFmpegError(f"ffmpeg xato: {r.stderr[-800:]}")
    return r.stderr


def probe(path: Path) -> dict[str, Any]:
    r = subprocess.run(
        [*ffprobe_cmd(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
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
