"""Assemble scene clips + voiceover + captions into final.mp4."""

from pathlib import Path

from factory.media import ffmpeg
from factory.media.specs import FPS


def normalize_clip(
    src: Path, dur: float, size: tuple[int, int], out: Path, zoom: bool = True, audio_out: Path | None = None
) -> Path:
    """Scale/crop to frame, loop or trim to exact scene length, light zoom for Veo footage.
    audio_out: also keep the clip's own sound (trimmed/looped to the scene), silence if it has none."""
    if audio_out is not None:
        has_audio = any(st["codec_type"] == "audio" for st in ffmpeg.probe(src)["streams"])
        if has_audio:
            ffmpeg.run(
                [
                    "-stream_loop",
                    "-1",
                    "-i",
                    str(src),
                    "-vn",
                    "-t",
                    f"{dur:.3f}",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    str(audio_out),
                ]
            )
        else:
            from factory.media.audio import silence

            silence(dur, audio_out)
    w, h = size
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={FPS}"
    if zoom:  # gentle 4% push-in over the scene
        vf += f",scale=w='trunc({w}*(1+0.04*t/{dur:.3f})/2)*2':h=-2:eval=frame,crop={w}:{h}"
    ffmpeg.run(
        [
            "-stream_loop",
            "-1",
            "-i",
            str(src),
            "-vf",
            vf + ",setsar=1",
            "-t",
            f"{dur:.3f}",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(out),
        ]
    )
    return out


def concat_video(clips: list[Path], out: Path) -> Path:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips), encoding="utf-8")
    ffmpeg.run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    return out


def concat_audio(parts: list[Path], out: Path) -> Path:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts), encoding="utf-8")
    ffmpeg.run(["-f", "concat", "-safe", "0", "-i", str(lst), "-ar", "44100", "-ac", "1", str(out)])
    return out


def final_render(video: Path, audio: Path, ass: Path | None, out: Path) -> Path:
    vf = []
    if ass:
        p = str(ass.resolve()).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        vf = ["-vf", f"ass='{p}'"]
    ffmpeg.run(
        [
            "-i",
            str(video),
            "-i",
            str(audio),
            *vf,
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(out),
        ]
    )
    return out
