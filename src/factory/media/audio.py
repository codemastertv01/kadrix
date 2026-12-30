import json
import random
import re
from pathlib import Path

from factory.media import ffmpeg

TARGET_LUFS = -14
TP = -1.5
LRA = 11


def pick_music(music_dir: Path, seed: str) -> Path | None:
    """Only licensed tracks the owner placed in assets/music/."""
    if not music_dir.exists():
        return None
    tracks = sorted(p for p in music_dir.iterdir() if p.suffix.lower() in (".mp3", ".wav", ".m4a"))
    return random.Random(seed).choice(tracks) if tracks else None


def _measure(path: Path) -> dict[str, str]:
    err = ffmpeg.run_stderr(
        [
            "-i",
            str(path),
            "-af",
            f"loudnorm=I={TARGET_LUFS}:TP={TP}:LRA={LRA}:print_format=json",
            "-f",
            "null",
            "-",
        ]
    )
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", err, re.S)
    if not m:
        raise ffmpeg.FFmpegError("loudnorm o'lchovi topilmadi")
    return json.loads(m.group(0))


def measure_lufs(path: Path) -> float | None:
    try:
        return float(_measure(path)["input_i"])
    except (ffmpeg.FFmpegError, ValueError):
        return None


def silence(dur: float, out: Path) -> Path:
    ffmpeg.run(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{dur:.3f}", str(out)])
    return out


def mix_and_normalize(
    voice: Path,
    music: Path | None,
    total_s: float,
    out: Path,
    bed: Path | None = None,
    narration: bool = True,
    music_gain: float = 1.0,
    bed_gain: float = 1.0,
    voice_gain: float = 1.0,
) -> Path:
    """Voice + ducked music (+ the clips' own sound as a bed), then 2-pass loudnorm to -14 LUFS.
    Without narration the clip sound is the main track (ASMR / Veo / Flow audio)."""
    pre = out.with_name(out.stem + "_premix.wav")
    if bed is not None:
        bed_vol = round((0.35 if narration else 1.0) * bed_gain, 3)
        inputs = ["-i", str(voice), "-i", str(bed)]
        fc = (
            f"[0:a]aresample=44100,aformat=channel_layouts=stereo,volume={voice_gain}[v];"
            f"[1:a]aresample=44100,volume={bed_vol}[b];"
        )
        mix = "[v][b]"
        n = 2
        if music:
            inputs += ["-stream_loop", "-1", "-i", str(music)]
            fc += f"[2:a]aresample=44100,volume={round(0.18 * music_gain, 3)}[m];"
            mix += "[m]"
            n = 3
        fc += f"{mix}amix=inputs={n}:duration=first:normalize=0[a]"
        args = [*inputs, "-filter_complex", fc, "-map", "[a]"]
    elif music:
        fc = (
            f"[1:a]aloop=loop=-1:size=2e9,volume={round(0.35 * music_gain, 3)},aresample=44100[m];"
            f"[0:a]aresample=44100,volume={voice_gain},asplit=2[v][vsc];"
            "[m][vsc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[duck];"
            "[v][duck]amix=inputs=2:duration=first:normalize=0[a]"
        )
        args = [
            "-i",
            str(voice),
            "-stream_loop",
            "-1",
            "-i",
            str(music),
            "-filter_complex",
            fc,
            "-map",
            "[a]",
        ]
    else:
        args = ["-i", str(voice)]
    ffmpeg.run([*args, "-t", f"{total_s:.3f}", "-ar", "44100", "-ac", "2", str(pre)])
    m = _measure(pre)
    if "inf" in str(m.get("input_i", "")):  # complete silence: nothing to normalise
        ffmpeg.run(["-i", str(pre), "-ar", "44100", "-ac", "2", "-t", f"{total_s:.3f}", str(out)])
        return out
    ln = (
        f"loudnorm=I={TARGET_LUFS}:TP={TP}:LRA={LRA}:measured_I={m['input_i']}:"
        f"measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
        f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true"
    )
    ffmpeg.run(["-i", str(pre), "-af", ln, "-ar", "44100", "-ac", "2", "-t", f"{total_s:.3f}", str(out)])
    return out
