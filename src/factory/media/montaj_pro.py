"""Montaj Pro (vendored in ./montaj) as an alternative editor.

The factory makes scene clips + per-scene voice; Montaj Pro cuts them into a styled edit
(subtitle templates, camera moves, transitions, colour look, music ducking, -14 LUFS master).
It is run as a separate process (stdlib-only script) so its code stays independent."""

import hashlib
import json
import logging
import subprocess
from pathlib import Path
from typing import Any

from factory.settings import get_settings

log = logging.getLogger("factory")

SUBS = [
    "auto", "karaoke", "hormozi", "beast", "boxed", "bounce", "reveal", "sweep",
    "slide", "neon", "comic", "classic", "elegant", "minimal", "pop",
]  # fmt: skip
PACKS = ["auto", "minimal", "documentary", "cinematic", "dynamic", "energetic", "dreamy"]
LOOKS = ["auto", "natural", "cinematic", "warm", "cool", "vivid", "matte", "vintage", "bw"]
TRANSITIONS = ["auto", "cuts", "few", "many"]
PROGRESS = ["none", "top", "bottom"]


class MontajError(RuntimeError):
    pass


VENDORED = Path(__file__).resolve().parents[3] / "montaj"


def home() -> Path:
    custom = get_settings().montaj_pro_dir.strip()
    return Path(custom).expanduser() if custom else VENDORED


def available() -> bool:
    from factory.media import ffmpeg

    return (home() / "montaj.py").exists() and ffmpeg.resolve()[0] != "none"


def options() -> dict[str, Any]:
    return {
        "available": available(),
        "subs": SUBS,
        "packs": PACKS,
        "looks": LOOKS,
        "transitions": TRANSITIONS,
        "progress": PROGRESS,
    }


def seed_for(slot_id: str) -> int:
    """Same slot -> same edit (reproducible re-renders); different slots differ."""
    return int(hashlib.sha1(slot_id.encode()).hexdigest()[:8], 16) % 1_000_000


def _abs(p: Path) -> str:
    return str(Path(p).expanduser().resolve())  # Montaj runs with cwd = output folder


def build_cmd(
    *,
    clips: list[Path],
    voices: list[Path],
    texts: list[Path],
    out: Path,
    fmt: str,
    language: str,
    style: dict[str, Any],
    seed: int,
    music: Path | None = None,
    title: str = "",
    motion: bool = False,
) -> list[str]:
    if not (len(clips) == len(voices) == len(texts)) or not clips:
        raise MontajError("clips/voices/texts soni teng bo'lishi kerak")
    s = get_settings()
    pack = style.get("pack") or "auto"
    if motion and pack == "auto":
        pack = "minimal"  # code/text scenes: calm camera so text stays readable
    transitions = style.get("transitions") or "auto"
    if motion and transitions == "auto":
        transitions = "few"
    cmd = [
        s.montaj_python, str(home() / "montaj.py"),
        "--clips", *map(_abs, clips),
        "--audio", *map(_abs, voices),
        "--texts", *map(_abs, texts),
        "--out", _abs(out),
        "--formats", "shorts" if fmt == "short" else "youtube",
        "--link", "match",       # scene n video <-> scene n voice
        "--gap", "0",            # voices are already fitted to scene length -> keep exact timing
        "--subs", style.get("subs") or "auto",
        "--pack", pack,
        "--look", style.get("look") or "auto",
        "--transitions", transitions,
        "--accent", style.get("accent") or "#F4B740",
        "--lang", "uz" if language == "uz" else "other",
        "--progress-bar", style.get("progress_bar") or "none",
        "--seed", str(seed),
        "--quality", "standard",
    ]  # fmt: skip
    if motion:
        cmd += ["--no-punch", "--letterbox", "off", "--grain", "0"]
    if music:
        cmd += ["--music", _abs(music)]
    if title:
        cmd += ["--title", title[:100]]
    if style.get("hook") and title:
        cmd += ["--hook", title[:60]]
    if style.get("cta"):
        cmd += ["--cta", str(style["cta"])[:60]]
    return cmd


def render(cmd: list[str], out: Path, timeout_s: int = 1800) -> dict[str, Any]:
    """Run Montaj Pro; returns its manifest. Raises MontajError with the log tail on failure."""
    if not available():
        raise MontajError(f"Montaj Pro topilmadi: {home()}")
    log_path = out.with_name("montaj.log")
    with open(log_path, "w", encoding="utf-8") as lf:
        try:
            r = subprocess.run(
                cmd,
                cwd=out.resolve().parent,
                stdout=lf,
                stderr=subprocess.STDOUT,
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise MontajError(f"Montaj Pro {timeout_s}s ichida tugamadi") from None
    if r.returncode != 0 or not out.exists():
        tail = log_path.read_text("utf-8", "replace").strip().splitlines()[-6:]
        raise MontajError(f"Montaj Pro xato (kod {r.returncode}): " + " | ".join(tail))
    man = out.with_suffix(".json")
    return json.loads(man.read_text("utf-8")) if man.exists() else {}
