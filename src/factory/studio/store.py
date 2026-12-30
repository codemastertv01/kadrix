"""Studio projects on disk: production/_studio/<pid>/{project.json, media/, thumbs/, cache/, out/}."""

from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from factory.media import ffmpeg
from factory.settings import get_settings
from factory.studio.timeline import Timeline

log = logging.getLogger(__name__)

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".ts", ".3gp"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"}
BROWSER_CODECS = {"h264", "vp8", "vp9", "av1"}
PID_RE = re.compile(r"^[a-z0-9]{12}$")
AID_RE = re.compile(r"^[a-z0-9]{10}$")
_lock = threading.RLock()


class StudioError(RuntimeError):
    pass


def root() -> Path:
    return get_settings().production_dir / "_studio"


def pdir(pid: str) -> Path:
    if not PID_RE.fullmatch(pid):
        raise StudioError("bad project id")
    return root() / pid


def _now() -> float:
    return round(time.time(), 3)


def create(owner: int, name: str = "") -> dict[str, Any]:
    pid = secrets.token_hex(6)
    d = pdir(pid)
    for sub in ("media", "thumbs", "cache", "out"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    p = {
        "id": pid, "owner": owner, "name": name.strip()[:80] or "Yangi loyiha",
        "created": _now(), "updated": _now(), "assets": {},
        "timeline": Timeline().model_dump(by_alias=True), "renders": [],
    }  # fmt: skip
    save(p)
    return p


def load(pid: str) -> dict[str, Any]:
    f = pdir(pid) / "project.json"
    if not f.exists():
        raise StudioError("not_found")
    return json.loads(f.read_text("utf-8"))


def save(p: dict[str, Any]) -> None:
    with _lock:
        p["updated"] = _now()
        f = pdir(p["id"]) / "project.json"
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(f)


def list_for(owner: int | None) -> list[dict[str, Any]]:
    out = []
    if not root().exists():
        return out
    for f in root().glob("*/project.json"):
        try:
            p = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        if owner is not None and p.get("owner") != owner:
            continue
        thumb = next((a["thumb"] for a in p["assets"].values() if a.get("thumb")), None)
        out.append({
            "id": p["id"], "name": p["name"], "updated": p["updated"], "clips": len(p["timeline"]["clips"]),
            "assets": len(p["assets"]), "thumb": thumb, "renders": len(p.get("renders", [])),
        })  # fmt: skip
    return sorted(out, key=lambda x: x["updated"], reverse=True)


def delete(pid: str) -> None:
    import shutil

    shutil.rmtree(pdir(pid), ignore_errors=True)


def kind_of(name: str) -> str | None:
    ext = Path(name).suffix.lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in IMAGE_EXT:
        return "image"
    if ext in AUDIO_EXT:
        return "audio"
    return None


def safe_name(name: str) -> str:
    base = re.sub(r"[^\w.\- ]+", "_", Path(name).name).strip() or "file"
    return base[-80:]


def add_asset(p: dict[str, Any], tmp: Path, original: str) -> dict[str, Any]:
    """Move an uploaded file into the project, probe it and make its thumbnails."""
    kind = kind_of(original)
    if not kind:
        raise StudioError("unsupported_file")
    aid = secrets.token_hex(5)
    ext = Path(original).suffix.lower()
    dst = pdir(p["id"]) / "media" / f"{aid}{ext}"
    tmp.replace(dst)
    a: dict[str, Any] = {"id": aid, "kind": kind, "name": safe_name(original), "file": dst.name,
                         "size": dst.stat().st_size, "added": _now()}  # fmt: skip
    try:
        if kind == "image":
            with Image.open(dst) as im:
                im = ImageOps.exif_transpose(im)
                a.update(w=im.width, h=im.height, alpha=im.mode in ("RGBA", "LA", "P"), dur=None)
                t = im.convert("RGB")
                t.thumbnail((320, 320))
                t.save(pdir(p["id"]) / "thumbs" / f"{aid}.jpg", quality=82)
                a["thumb"] = f"{aid}.jpg"
        else:
            info = ffmpeg.probe(dst)
            v = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
            au = next((s for s in info["streams"] if s.get("codec_type") == "audio"), None)
            dur = float(info["format"].get("duration") or 0)
            if kind == "video" and not v:
                kind = a["kind"] = "audio"
            a.update(dur=round(dur, 3), has_audio=bool(au))
            if v:
                w, h = int(v.get("width") or 0), int(v.get("height") or 0)
                rot = _rotation(v)
                if rot in (90, 270):
                    w, h = h, w
                a.update(w=w, h=h, codec=v.get("codec_name"), fps=_fps(v.get("avg_frame_rate")))
                a["thumb"], a["strip"] = _video_thumbs(p["id"], aid, dst, dur)
                a["needs_proxy"] = v.get("codec_name") not in BROWSER_CODECS or ext not in (
                    ".mp4",
                    ".webm",
                    ".m4v",
                    ".mov",
                )
            else:
                a["wave"] = _waveform(dst)
    except Exception as e:  # noqa: BLE001
        dst.unlink(missing_ok=True)
        raise StudioError(f"bad_media: {e}") from None
    with _lock:
        p["assets"][aid] = a
    return a


def _fps(r: str | None) -> float:
    try:
        n, d = (r or "0/1").split("/")
        return round(float(n) / float(d), 3) if float(d) else 0.0
    except ValueError:
        return 0.0


def _rotation(v: dict) -> int:
    rot = v.get("tags", {}).get("rotate")
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = sd["rotation"]
    try:
        return abs(int(float(rot or 0))) % 360
    except ValueError:
        return 0


def _grab(src: Path, at: float, out: Path, height: int, key_only: bool = True) -> bool:
    """One frame by fast seek; key_only decodes just the nearest keyframe (never the whole file)."""
    try:
        seek = ["-skip_frame", "nokey"] if key_only else []
        ffmpeg.run([*seek, "-ss", f"{max(at, 0):.2f}", "-i", str(src), "-frames:v", "1", "-an", "-sn",
                    "-vf", f"scale=-2:{height}", "-q:v", "4", str(out)], timeout=60)  # fmt: skip
    except ffmpeg.FFmpegError:
        if key_only:
            return _grab(src, at, out, height, key_only=False)
        return False
    return out.exists() and out.stat().st_size > 0


def _video_thumbs(pid: str, aid: str, src: Path, dur: float) -> tuple[str, str]:
    """Poster + a filmstrip of 10 frames (for the timeline), each a fast seek — a few hundred ms per
    video regardless of its length (decoding the whole file took minutes on long phone videos)."""
    from concurrent.futures import ThreadPoolExecutor

    th = pdir(pid) / "thumbs"
    poster, strip = th / f"{aid}.jpg", th / f"{aid}_strip.jpg"
    _grab(src, min(dur * 0.3, max(dur - 0.1, 0)), poster, 320, key_only=False)
    n = 10
    times = [min((i + 0.5) * dur / n, max(dur - 0.1, 0)) for i in range(n)]
    tmp = [th / f"_{aid}_{i}.jpg" for i in range(n)]
    try:
        with ThreadPoolExecutor(5) as ex:
            ok = list(ex.map(lambda i: _grab(src, times[i], tmp[i], 72), range(n)))
        frames = [Image.open(t) for t, good in zip(tmp, ok, strict=True) if good]
        if frames:
            w, h = frames[0].size
            sheet = Image.new("RGB", (w * n, h))
            for i in range(n):  # missing frames repeat their neighbour
                sheet.paste(frames[min(i, len(frames) - 1)].convert("RGB").resize((w, h)), (i * w, 0))
            sheet.save(strip, quality=78)
    except Exception:  # noqa: BLE001
        log.exception("filmstrip %s", aid)
    finally:
        for t in tmp:
            t.unlink(missing_ok=True)
    if not poster.exists() and strip.exists():
        poster = strip
    return poster.name, (strip.name if strip.exists() else poster.name)


def _waveform(src: Path, points: int = 160) -> list[float]:
    """Peak envelope (0..1) for drawing audio in the timeline."""
    import subprocess

    r = subprocess.run(
        [*ffmpeg.ffmpeg_cmd(), "-v", "error", "-i", str(src), "-ac", "1", "-ar", "2000", "-f", "s16le", "-"],
        capture_output=True, timeout=180, check=False,
    )  # fmt: skip
    data = r.stdout
    if not data:
        return []
    import array

    a = array.array("h")
    a.frombytes(data[: len(data) // 2 * 2])
    step = max(1, len(a) // points)
    peaks = [max((abs(x) for x in a[i : i + step]), default=0) / 32768 for i in range(0, len(a), step)]
    top = max(peaks) or 1
    return [round(x / top, 3) for x in peaks[:points]]


def make_proxy(pid: str, a: dict[str, Any]) -> None:
    """720p H.264 copy for browser preview of files the browser cannot play (HEVC, MKV, ...)."""
    d = pdir(pid)
    out = d / "thumbs" / f"{a['id']}_proxy.mp4"
    if out.exists():
        return
    ffmpeg.run(["-i", str(d / "media" / a["file"]), "-vf", "scale=-2:'min(720,ih)'", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "26", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                str(out)], timeout=3600)  # fmt: skip
    a["proxy"] = out.name


def durations(p: dict[str, Any]) -> dict[str, float | None]:
    return {k: (None if a["kind"] == "image" else a.get("dur")) for k, a in p["assets"].items()}
