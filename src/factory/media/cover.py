"""Cover intro: the thumbnail shown for a split second at the very start of the video (≤ 0.5 s).

Shorts have no reliable custom thumbnail through the API, and the first frame is what the feed shows,
so a short cover flash works as the "muqova". It gently zooms and cross-fades into the first scene; the
video's own sound starts right after it (delayed by the cover length), nothing is cut."""

from __future__ import annotations

from pathlib import Path

from factory.media import ffmpeg

MAX_S = 0.5
DEFAULT_S = 0.4


def clamp(seconds: float) -> float:
    return round(min(max(float(seconds or 0), 0.1), MAX_S), 2)


def prepend_cover(video: Path, cover: Path, seconds: float, size: tuple[int, int], out: Path) -> Path:
    w, h = size
    d = clamp(seconds)
    fade = round(min(0.15, d / 2), 3)
    info = ffmpeg.probe(video)
    v = next(s for s in info["streams"] if s.get("codec_type") == "video")
    has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
    num, _, den = (v.get("avg_frame_rate") or "30/1").partition("/")
    fps = round(float(num) / float(den or 1), 3) if float(den or 1) else 30.0
    fps = fps if 10 <= fps <= 120 else 30.0
    zoom = f"1+0.05*t/{d + fade:.3f}"
    graph = (
        f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
        f"scale=w='trunc({w}*({zoom})/2)*2':h='trunc({h}*({zoom})/2)*2':eval=frame,crop={w}:{h},"
        f"fps={fps},format=yuv420p,setsar=1,settb=AVTB,setpts=PTS-STARTPTS[c];"
        f"[1:v]scale={w}:{h},fps={fps},format=yuv420p,setsar=1,settb=AVTB,setpts=PTS-STARTPTS[v];"
        f"[c][v]xfade=transition=fade:duration={fade}:offset={d:.3f}[vo]"
    )
    ms = int(d * 1000)
    if has_audio:
        graph += f";[1:a]adelay={ms}:all=1,apad=pad_dur=0.05[ao]"
        amap = ["-map", "[ao]"]
    else:
        amap = []
    ffmpeg.run(
        [
            "-loop", "1", "-t", f"{d + fade:.3f}", "-i", str(cover),
            "-i", str(video),
            "-filter_complex", graph,
            "-map", "[vo]", *amap,
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            *(["-c:a", "aac", "-b:a", "192k"] if has_audio else []),
            "-shortest", "-movflags", "+faststart", str(out),
        ]
    )  # fmt: skip
    return out
