"""Studio render engine: N clips -> one mastered video with overlays, in 1080p / 2K / 4K.

Fast by design:
  1. every main-track clip is normalised (trim, speed, denoise, fit, upscale, sharpen, fps, audio) into an
     intermediate IN PARALLEL, encoded on the GPU (NVENC) when there is one. Intermediates are cached by
     content hash, so moving an overlay re-renders only step 2.
  2. one final pass joins them. No transitions and no overlays -> the video stream is copied (seconds),
     only the audio is remixed/normalised. Otherwise a single filter graph does xfade/concat, overlays
     (images, covers, video picture-in-picture) with fades/slides, music ducking and -14 LUFS.

The builders (`clip_cmd`, `final_cmd`) are pure, so tests check the commands without ffmpeg."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from factory.media import ffmpeg
from factory.studio import enhance, store
from factory.studio.timeline import Clip, Output, Overlay, Timeline, layout, total_length

log = logging.getLogger("factory")
Progress = Callable[[float, str], None]


class RenderError(RuntimeError):
    pass


class Cancelled(RenderError):
    pass


# ---------------------------------------------------------------- encoder settings
def use_gpu_encoder(out: Output) -> bool:
    return out.encoder == "gpu" or (out.encoder == "auto" and enhance.nvenc())


def video_codec_args(out: Output, W: int, H: int, *, gpu: bool, boost: int = 0) -> list[str]:
    """H.264 settings sized to the frame. boost>0 = higher quality (intermediates)."""
    level = {"balanced": 0, "high": 1, "max": 2}[out.quality] + boost
    level = min(level, 3)
    mbps = (W * H) / (1920 * 1080) * [8, 12, 18, 26][level]
    rate = ["-maxrate", f"{mbps * 1.7:.1f}M", "-bufsize", f"{mbps * 2.4:.1f}M"]
    if gpu:
        cq = [23, 19, 17, 15][level]
        return ["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", str(cq),
                "-b:v", "0", *rate, "-spatial-aq", "1", "-temporal-aq", "1", "-profile:v", "high",
                "-pix_fmt", "yuv420p"]  # fmt: skip
    preset = ["veryfast", "fast", "medium", "medium"][level]
    crf = [20, 18, 16, 14][level]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), *rate, "-profile:v", "high",
            "-pix_fmt", "yuv420p"]  # fmt: skip


AUDIO_ARGS = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]


def _atempo(speed: float) -> list[str]:
    out, s = [], speed
    while s > 2.0:
        out.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) > 1e-3:
        out.append(f"atempo={s:.4f}")
    return out


# ---------------------------------------------------------------- step 1: one clip
def clip_cmd(asset: dict[str, Any], src: Path, clip: Clip, length: float, out: Output, dst: Path, *,
             gpu_scale: bool, gpu_enc: bool) -> list[str]:  # fmt: skip
    W, H = out.size()
    fps = out.fps
    is_img = asset["kind"] == "image"
    args: list[str] = []
    if gpu_scale:
        args += ["-init_hw_device", "vulkan"]
    if is_img:
        args += ["-loop", "1", "-framerate", str(fps), "-t", f"{length:.3f}", "-i", str(src)]
    else:
        span = length * clip.speed
        args += ["-ss", f"{clip.src_in:.3f}", "-t", f"{span:.3f}", "-i", str(src)]
    args += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    sw, sh = int(asset.get("w") or W), int(asset.get("h") or H)
    chain = enhance.video_chain(sw, sh, W, H, fit=out.fit, enhance=out.enhance, denoise=out.denoise,
                                sharpen=out.sharpen, color=out.color, gpu=gpu_scale)  # fmt: skip
    pre = "format=yuv420p," if gpu_scale else ""
    speed = f"setpts=PTS/{clip.speed:.4f}," if (not is_img and abs(clip.speed - 1) > 1e-3) else ""
    v = f"[0:v]{speed}{pre}{chain},fps={fps},format=yuv420p,setsar=1,trim=duration={length:.3f}[v]"
    if not is_img and asset.get("has_audio") and clip.volume > 0:
        a_chain = ",".join([*_atempo(clip.speed), f"volume={clip.volume:.3f}",
                            "aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo"])  # fmt: skip
        a = f"[0:a]{a_chain},apad,atrim=duration={length:.3f}[a]"
    else:
        a = "[1:a]anull[a]"
    args += ["-filter_complex", f"{v};{a}", "-map", "[v]", "-map", "[a]", "-r", str(fps)]
    args += video_codec_args(out, W, H, gpu=gpu_enc, boost=1) + AUDIO_ARGS
    args += ["-video_track_timescale", "90000", "-t", f"{length:.3f}", "-movflags", "+faststart", str(dst)]
    return args


def clip_key(asset: dict[str, Any], src: Path, clip: Clip, length: float, out: Output, gpu: bool) -> str:
    st = src.stat()
    blob = json.dumps({
        "f": [src.name, st.st_size, int(st.st_mtime)], "in": clip.src_in, "len": round(length, 3),
        "speed": clip.speed, "vol": clip.volume, "out": out.model_dump(exclude={"loudnorm"}), "gpu": gpu, "v": 3,
    }, sort_keys=True)  # fmt: skip
    return hashlib.sha1(blob.encode()).hexdigest()[:16]


# ---------------------------------------------------------------- step 2: final graph
def _q(path: Path) -> str:
    """Absolute path quoted for the concat demuxer list (paths there are relative to the list file)."""
    return path.resolve().as_posix().replace("'", "'\\''")


def _ov_size(a: dict[str, Any], o: Overlay, W: int, H: int) -> tuple[int, int]:
    if o.full:
        return W, H
    ow = max(2, int(round(o.w * W / 2)) * 2)
    aw, ah = int(a.get("w") or 16), int(a.get("h") or 9)
    oh = max(2, int(round(ow * ah / max(aw, 1) / 2)) * 2)
    return ow, oh


def _ease_offsets(o: Overlay, X: float, Y: float, ow: int, oh: int, W: int, H: int) -> tuple[str, str]:
    """Slide animations: in = from that frame edge to the spot (ease-out), out = to that edge (ease-in)."""
    s, e, d = o.start, o.start + o.dur, max(min(o.anim_dur, o.dur / 2), 0.01)
    pin = f"pow(1-min(max((t-{s:.3f})/{d:.3f},0),1),3)"
    pout = f"pow(min(max((t-{e - d:.3f})/{d:.3f},0),1),3)"
    edge = {"left": (-(X + ow), 0.0), "right": (W - X, 0.0), "up": (0.0, -(Y + oh)), "down": (0.0, H - Y)}
    xi, yi = edge.get(o.anim_in, (0.0, 0.0))
    xo, yo = edge.get(o.anim_out, (0.0, 0.0))
    x = f"{X:.1f}" + (f"+({xi:.1f})*{pin}" if xi else "") + (f"+({xo:.1f})*{pout}" if xo else "")
    y = f"{Y:.1f}" + (f"+({yi:.1f})*{pin}" if yi else "") + (f"+({yo:.1f})*{pout}" if yo else "")
    return x, y


def final_cmd(p: dict[str, Any], tl: Timeline, parts: list[Path], dst: Path, *, gpu_enc: bool,
              image_src: Callable[[dict[str, Any], int, int], Path] | None = None) -> tuple[list[str], bool]:  # fmt: skip
    """ffmpeg args for the join/overlay/master pass and whether the video is re-encoded."""
    out = tl.output
    W, H = out.size()
    durs = store.durations(p)
    lay, main_total = layout(tl, durs)
    total = total_length(tl, durs)
    media = store.pdir(p["id"]) / "media"
    has_trans = any(x["trans"] > 0 for x in lay)
    reencode = has_trans or bool(tl.overlays) or total > main_total + 0.01
    args: list[str] = []
    fc: list[str] = []
    n_in = 0
    if has_trans:
        for part in parts:
            args += ["-i", str(part)]
        n_in = len(parts)
        # xfade needs identical timebases on both inputs; concat outputs AVTB, so put every input on it
        for i in range(len(parts)):
            fc.append(f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[pv{i}]")
        v, a = "[pv0]", "[0:a]"
        for i in range(1, len(parts)):
            tr = lay[i]["trans"]
            ttype = tl.clips[i].transition.type
            if tr > 0:
                fc.append(
                    f"{v}[pv{i}]xfade=transition={ttype}:duration={tr:.3f}:offset={lay[i]['start']:.3f}[xv{i}]"
                )
                fc.append(f"{a}[{i}:a]acrossfade=d={tr:.3f}:c1=tri:c2=tri[xa{i}]")
            else:
                fc.append(f"{v}{a}[pv{i}][{i}:a]concat=n=2:v=1:a=1[xv{i}][xa{i}]")
            v, a = f"[xv{i}]", f"[xa{i}]"
    else:
        listing = dst.with_name(dst.stem + "_parts.txt")
        listing.write_text("".join(f"file '{_q(pp)}'\n" for pp in parts), "utf-8")
        args += ["-f", "concat", "-safe", "0", "-i", str(listing)]
        n_in = 1
        v, a = "[0:v]", "[0:a]"
    if total > main_total + 0.01:
        fc.append(f"{v}tpad=stop_mode=add:stop_duration={total - main_total + 0.1:.3f}:color=black[vpad]")
        v = "[vpad]"
    # overlays: lower lanes first so higher lanes draw on top
    for k, o in enumerate(sorted(tl.overlays, key=lambda o: (o.lane, o.start))):
        asset = p["assets"].get(o.asset)
        if not asset or asset["kind"] == "audio":
            continue
        ow, oh = _ov_size(asset, o, W, H)
        if asset["kind"] == "image":
            src = image_src(asset, ow, oh) if image_src else media / asset["file"]
            args += ["-loop", "1", "-framerate", str(out.fps), "-t", f"{o.dur:.3f}", "-i", str(src)]
        else:
            args += ["-ss", f"{o.src_in:.3f}", "-t", f"{o.dur:.3f}", "-i", str(media / asset["file"])]
        idx = n_in
        n_in += 1
        if o.full:
            sc = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}"
        else:
            sc = f"scale={ow}:{oh}:flags=lanczos"
        d = min(o.anim_dur, o.dur / 2)
        fades = []
        if o.anim_in != "none" and d > 0:
            fades.append(f"fade=t=in:st=0:d={d:.3f}:alpha=1")
        if o.anim_out != "none" and d > 0:
            fades.append(f"fade=t=out:st={max(o.dur - d, 0):.3f}:d={d:.3f}:alpha=1")
        op = f",colorchannelmixer=aa={o.opacity:.3f}" if o.opacity < 0.999 else ""
        chain = ",".join([f"fps={out.fps}", sc, "format=rgba", *fades]) + op
        fc.append(f"[{idx}:v]{chain},setpts=PTS-STARTPTS+{o.start:.3f}/TB[ov{k}]")
        X, Y = (0.0, 0.0) if o.full else (o.x * W - ow / 2, o.y * H - oh / 2)
        x, y = _ease_offsets(o, X, Y, ow, oh, W, H) if not o.full else ("0", "0")
        en = f"between(t,{o.start:.3f},{o.start + o.dur:.3f})"
        fc.append(f"{v}[ov{k}]overlay=x='{x}':y='{y}':eof_action=pass:enable='{en}'[vo{k}]")
        v = f"[vo{k}]"
        if asset["kind"] == "video" and o.volume > 0 and asset.get("has_audio"):
            ms = int(o.start * 1000)
            fc.append(f"[{idx}:a]volume={o.volume:.3f},adelay={ms}|{ms},apad[oa{k}]")
            fc.append(f"{a}[oa{k}]amix=inputs=2:normalize=0:duration=first[am{k}]")
            a = f"[am{k}]"
    # audio items (music, voice-over, SFX)
    ducked, plain = [], []
    for j, it in enumerate(tl.audio):
        asset = p["assets"].get(it.asset)
        if not asset or asset["kind"] not in ("audio", "video") or not asset.get("has_audio", True):
            continue
        span = it.dur or max(0.1, (asset.get("dur") or total) - it.src_in)
        span = min(span, max(0.1, total - it.start))
        args += ["-ss", f"{it.src_in:.3f}", "-t", f"{span:.3f}", "-i", str(media / asset["file"])]
        idx = n_in
        n_in += 1
        ms = int(it.start * 1000)
        fx = [f"volume={it.volume:.3f}", "aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
        if it.fade_in > 0:
            fx.append(f"afade=t=in:st=0:d={min(it.fade_in, span / 2):.3f}")
        if it.fade_out > 0:
            fo = min(it.fade_out, span / 2)
            fx.append(f"afade=t=out:st={span - fo:.3f}:d={fo:.3f}")
        fc.append(f"[{idx}:a]{','.join(fx)},adelay={ms}|{ms},apad[au{j}]")
        (ducked if it.duck else plain).append(f"[au{j}]")
    if ducked:
        fc.append(f"{a}asplit=2[amain][aside]")
        bed = ducked[0]
        if len(ducked) > 1:
            fc.append(f"{''.join(ducked)}amix=inputs={len(ducked)}:normalize=0[bed]")
            bed = "[bed]"
        fc.append(f"{bed}[aside]sidechaincompress=threshold=0.03:ratio=6:attack=25:release=450[ducked]")
        a_parts = ["[amain]", "[ducked]", *plain]
    else:
        a_parts = [a, *plain]
    if len(a_parts) > 1:
        fc.append(f"{''.join(a_parts)}amix=inputs={len(a_parts)}:normalize=0:duration=first[amix]")
        a = "[amix]"
    if total > main_total + 0.01:
        fc.append(f"{a}apad=whole_dur={total:.3f}[apd]")
        a = "[apd]"
    if out.loudnorm:
        fc.append(f"{a}loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
        a = "[aout]"
    if not fc:
        fc.append(f"{a}anull[aout]")
        a = "[aout]"
    if reencode:
        fc.append(f"{v}format=yuv420p[vout]")
        args += ["-filter_complex", ";".join(fc), "-map", "[vout]", "-map", a]
        args += video_codec_args(out, W, H, gpu=gpu_enc) + ["-r", str(out.fps)]
    else:
        args += ["-filter_complex", ";".join(fc), "-map", "0:v", "-map", a, "-c:v", "copy"]
    args += AUDIO_ARGS + ["-t", f"{total:.3f}", "-movflags", "+faststart", str(dst)]
    return args, reencode


# ---------------------------------------------------------------- runner
_OUT_TIME = re.compile(r"out_time_us=(\d+)")


class Job:
    def __init__(self) -> None:
        self.cancelled = False
        self.procs: list[subprocess.Popen] = []
        self.lock = threading.Lock()

    def cancel(self) -> None:
        self.cancelled = True
        with self.lock:
            for pr in self.procs:
                if pr.poll() is None:
                    pr.kill()


def _run(job: Job, args: list[str], expect_s: float, on_frac: Callable[[float], None], timeout: int) -> None:
    cmd = [*ffmpeg.ffmpeg_cmd(), "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1", "-y",
           *args]  # fmt: skip
    if job.cancelled:
        raise Cancelled("bekor qilindi")
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    with job.lock:
        job.procs.append(pr)
    err: list[str] = []
    t_err = threading.Thread(target=lambda: err.extend(pr.stderr.read().splitlines()[-30:]), daemon=True)
    t_err.start()
    t0 = time.time()
    for line in pr.stdout:  # type: ignore[union-attr]
        m = _OUT_TIME.match(line.strip())
        if m and expect_s > 0:
            on_frac(min(1.0, int(m.group(1)) / 1e6 / expect_s))
        if time.time() - t0 > timeout:
            pr.kill()
            raise RenderError("vaqt tugadi (timeout)")
    pr.wait()
    t_err.join(timeout=5)
    if job.cancelled:
        raise Cancelled("bekor qilindi")
    if pr.returncode != 0:
        raise RenderError("ffmpeg: " + " | ".join(err[-6:]))
    on_frac(1.0)


def _image_for(p: dict[str, Any], asset: dict[str, Any], ow: int, oh: int) -> Path:
    """Overlay images bigger than their source get an enhanced copy (sharper than a plain stretch)."""
    src = store.pdir(p["id"]) / "media" / asset["file"]
    w = int(asset.get("w") or 0)
    need = ow / max(w, 1)
    if need <= 1.15:
        return src
    ext = ".png" if asset.get("alpha") else ".jpg"
    dst = store.pdir(p["id"]) / "cache" / f"img_{asset['id']}_{ow}x{oh}{ext}"
    if not dst.exists():
        enhance.enhance_image(src, dst, scale=min(need, 4.0), ai=True, sharpen=0.4)
    return dst


def render(p: dict[str, Any], dst: Path, progress: Progress, job: Job | None = None) -> dict[str, Any]:
    job = job or Job()
    tl = Timeline.model_validate(p["timeline"])
    if not tl.clips:
        raise RenderError("timeline bo'sh: kamida bitta klip qo'shing")
    ffmpeg.require_encoder()
    out = tl.output
    durs = store.durations(p)
    lay, _ = layout(tl, durs)
    total = total_length(tl, durs)
    gpu_enc = use_gpu_encoder(out)
    gpu_scale = out.enhance == "ultra" and enhance.gpu_scaler()
    d = store.pdir(p["id"])
    media, cache = d / "media", d / "cache"
    cache.mkdir(exist_ok=True)
    t0 = time.time()

    jobs: list[tuple[Path, list[str], float, list[str] | None]] = []
    parts: list[Path] = []
    for c, L in zip(tl.clips, lay, strict=True):
        asset = p["assets"].get(c.asset)
        if not asset or asset["kind"] == "audio":
            raise RenderError(f"klip uchun fayl topilmadi: {c.asset}")
        src = media / asset["file"]
        key = clip_key(asset, src, c, L["len"], out, gpu_scale)
        part = cache / f"clip_{key}.mp4"
        parts.append(part)
        if part.exists() and part.stat().st_size > 1000:
            continue
        cmd = clip_cmd(asset, src, c, L["len"], out, part.with_suffix(".tmp.mp4"),
                       gpu_scale=gpu_scale, gpu_enc=gpu_enc)  # fmt: skip
        fallback = None
        if gpu_scale:
            fallback = clip_cmd(asset, src, c, L["len"], out, part.with_suffix(".tmp.mp4"),
                                gpu_scale=False, gpu_enc=gpu_enc)  # fmt: skip
        jobs.append((part, cmd, L["len"], fallback))

    work_clips = sum(j[2] for j in jobs)
    w_final = total
    done_s = [0.0]
    fracs: dict[Path, float] = {}
    lock = threading.Lock()

    def report_clip(part: Path, length: float) -> Callable[[float], None]:
        def f(x: float) -> None:
            with lock:
                fracs[part] = x * length
                cur = sum(fracs.values())
            progress(
                100 * cur / max(work_clips + w_final, 0.01) * 0.98, f"Kliplar tayyorlanmoqda ({len(jobs)})"
            )

        return f

    def do(job_item: tuple[Path, list[str], float, list[str] | None]) -> None:
        part, cmd, length, fallback = job_item
        tmp = part.with_suffix(".tmp.mp4")
        try:
            _run(job, cmd, length, report_clip(part, length), timeout=3600)
        except Cancelled:
            raise
        except RenderError:
            if not fallback:
                raise
            log.warning("studio: GPU scaler failed, CPU fallback for %s", part.name)
            _run(job, fallback, length, report_clip(part, length), timeout=3600)
        tmp.replace(part)

    workers = int(
        os.environ.get("STUDIO_JOBS") or (3 if gpu_enc else max(1, min(3, (os.cpu_count() or 2) // 3)))
    )
    if jobs:
        progress(1, f"Kliplar tayyorlanmoqda ({len(jobs)})")
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(do, j) for j in jobs]
            try:
                for f in futs:
                    f.result()
            except Exception:
                job.cancel()
                raise
    done_s[0] = work_clips

    progress(100 * work_clips / max(work_clips + w_final, 0.01), "Birlashtirish va yakuniy sifat")
    tmp_out = dst.with_suffix(".tmp.mp4")
    args, reencode = final_cmd(p, tl, parts, tmp_out, gpu_enc=gpu_enc,
                               image_src=lambda a, ow, oh: _image_for(p, a, ow, oh))  # fmt: skip

    def report_final(x: float) -> None:
        progress(
            100 * (work_clips + x * w_final) / max(work_clips + w_final, 0.01),
            "Birlashtirish va yakuniy sifat",
        )

    try:
        _run(job, args, total, report_final, timeout=4 * 3600)
    except RenderError:
        if not (reencode and gpu_enc):
            raise
        log.warning("studio: NVENC final pass failed, retrying on CPU")
        args, _ = final_cmd(p, tl, parts, tmp_out, gpu_enc=False,
                            image_src=lambda a, ow, oh: _image_for(p, a, ow, oh))  # fmt: skip
        _run(job, args, total, report_final, timeout=4 * 3600)
    tmp_out.replace(dst)
    W, H = out.size()
    progress(100, "Tayyor")
    return {
        "file": dst.name, "w": W, "h": H, "duration": total, "clips": len(tl.clips), "overlays": len(tl.overlays),
        "encoder": "nvenc" if gpu_enc else "x264", "scaler": "libplacebo" if gpu_scale else "lanczos",
        "seconds": round(time.time() - t0, 1), "size": dst.stat().st_size, "reencoded": reencode,
    }  # fmt: skip


def prune_cache(pid: str, keep_mb: int = 4000) -> None:
    """Keep the clip cache under a size budget (oldest first)."""
    files = sorted((store.pdir(pid) / "cache").glob("*"), key=lambda f: f.stat().st_mtime)
    total = sum(f.stat().st_size for f in files)
    for f in files:
        if total <= keep_mb * 1024 * 1024:
            break
        total -= f.stat().st_size
        f.unlink(missing_ok=True)
