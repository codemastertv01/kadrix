"""Auto-edit helpers ("Avto-montaj"): order clips naturally, trim black/frozen edges, pick transitions,
place a cover card at the start. Rule-based and offline (no paid API)."""

from __future__ import annotations

import re
import secrets
from pathlib import Path
from typing import Any

from factory.media import ffmpeg
from factory.studio import store

_BLACK = re.compile(r"black_start:([\d.]+)\s+black_end:([\d.]+)")


def natural_key(name: str) -> list[Any]:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def black_edges(src: Path, dur: float) -> tuple[float, float]:
    """(trim_in, trim_out_seconds_from_end) for black frames touching the clip edges."""
    try:
        err = ffmpeg.run_stderr(
            ["-i", str(src), "-vf", "blackdetect=d=0.05:pix_th=0.10", "-an", "-f", "null", "-"], timeout=300
        )
    except ffmpeg.FFmpegError:
        return 0.0, 0.0
    t_in = t_out = 0.0
    for a, b in ((float(x), float(y)) for x, y in _BLACK.findall(err)):
        if a <= 0.05 and b < dur * 0.4:
            t_in = max(t_in, b)
        if b >= dur - 0.05 and a > dur * 0.6:
            t_out = max(t_out, dur - a)
    return round(t_in, 3), round(t_out, 3)


def auto_arrange(
    p: dict[str, Any], *, transition: str = "auto", trim_black: bool = True, cover_s: float = 0.5
) -> dict[str, Any]:
    """Rebuild the main track from all video assets (natural filename order) and return the timeline."""
    tl = p["timeline"]
    vids = sorted(
        (a for a in p["assets"].values() if a["kind"] == "video"), key=lambda a: natural_key(a["name"])
    )
    media = store.pdir(p["id"]) / "media"
    clips = []
    for i, a in enumerate(vids):
        t_in, t_out = black_edges(media / a["file"], a["dur"]) if trim_black else (0.0, 0.0)
        out = round(a["dur"] - t_out, 3) if t_out > 0 else 0.0
        if transition == "auto":
            # short clips cut hard (rhythm), longer ones dissolve; every 6th clip a dip to black
            tr = "none" if a["dur"] < 2.5 else ("fadeblack" if i and i % 6 == 0 else "dissolve")
        else:
            tr = transition
        clips.append(
            {
                "id": "c" + secrets.token_hex(4),
                "asset": a["id"],
                "in": t_in,
                "out": out,
                "volume": 1.0,
                "speed": 1.0,
                "still": 4.0,
                "transition": {"type": tr if i else "none", "dur": 0.4},
            }
        )
    tl["clips"] = clips
    imgs = sorted(
        (a for a in p["assets"].values() if a["kind"] == "image"), key=lambda a: natural_key(a["name"])
    )
    has_cover = any(o.get("full") and o.get("start", 0) < 0.05 for o in tl.get("overlays", []))
    if imgs and cover_s > 0 and not has_cover:
        tl.setdefault("overlays", []).append(
            {
                "id": "o" + secrets.token_hex(4),
                "asset": imgs[0]["id"],
                "start": 0.0,
                "dur": cover_s,
                "full": True,
                "lane": 0,
                "x": 0.5,
                "y": 0.5,
                "w": 1.0,
                "opacity": 1.0,
                "anim_in": "none",
                "anim_out": "fade",
                "anim_dur": 0.15,
                "in": 0.0,
                "volume": 0.0,
            }
        )
    # pick the output shape from the majority of clips
    if vids:
        vertical = sum(1 for a in vids if (a.get("h") or 0) > (a.get("w") or 0))
        tl.setdefault("output", {})["aspect"] = "9:16" if vertical * 2 > len(vids) else "16:9"
    return tl
