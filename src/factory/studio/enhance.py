"""Quality: upscale 480p -> 1080p/2K/4K, denoise, sharpen, and still-image enhancement.

Video: per-clip ffmpeg filter chains. 'hq' scales with lanczos on the CPU (fast); 'ultra' uses libplacebo's
ewa_lanczossharp (the mpv high-quality scaler) on a Vulkan GPU — a little sharper, ~3x slower per clip.
Before the upscale a light temporal denoise (hqdn3d) removes compression noise so it is not
magnified; after it, contrast adaptive sharpening (cas) restores edge detail.

Images: Pillow LANCZOS + unsharp mask, or Real-ESRGAN (realesrgan-ncnn-vulkan) when it is installed —
an actual AI super-resolution model, best for photos and covers."""

from __future__ import annotations

import functools
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from factory.media import ffmpeg


@functools.lru_cache(maxsize=1)
def gpu_scaler() -> bool:
    """libplacebo + Vulkan usable (tested once with a tiny render)."""
    if os.environ.get("STUDIO_NO_GPU"):
        return False
    try:
        r = subprocess.run(
            [*ffmpeg.ffmpeg_cmd(), "-v", "error", "-init_hw_device", "vulkan", "-f", "lavfi",
             "-i", "testsrc2=s=160x90:d=0.2", "-vf", "libplacebo=w=320:h=180:format=yuv420p",
             "-f", "null", "-"],
            capture_output=True, timeout=40, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


@functools.lru_cache(maxsize=1)
def nvenc() -> bool:
    if os.environ.get("STUDIO_NO_GPU"):
        return False
    try:
        r = subprocess.run(
            [*ffmpeg.ffmpeg_cmd(), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=256x144:d=0.2",
             "-c:v", "h264_nvenc", "-f", "null", "-"],
            capture_output=True, timeout=40, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def esrgan_bin() -> str | None:
    return os.environ.get("REALESRGAN_BIN") or shutil.which("realesrgan-ncnn-vulkan")


def capabilities() -> dict:
    return {"gpu_scaler": gpu_scaler(), "nvenc": nvenc(), "ai_images": bool(esrgan_bin())}


def fit_chain(sw: int, sh: int, W: int, H: int, fit: str) -> tuple[str, int, int]:
    """Crop/pad decisions before scaling. Returns (filters, width, height) of the picture to scale to
    the box; 'blur' is handled by the caller (needs a split)."""
    if fit != "cover" and abs((sw / max(sh, 1)) / (W / H) - 1) < 0.02:
        fit = "cover"  # 480x854 vs 9:16 etc.: crop a few pixels instead of a 1-px blurred/black border
    if fit == "cover":
        # crop the source to the output aspect, then scale to fill
        if sw * H > sh * W:
            cw, ch = int(sh * W / H) // 2 * 2, sh // 2 * 2
        else:
            cw, ch = sw // 2 * 2, int(sw * H / W) // 2 * 2
        return f"crop={cw}:{ch}", W, H
    # fit/blur: scale inside the box
    k = min(W / sw, H / sh)
    return "", int(sw * k) // 2 * 2, int(sh * k) // 2 * 2


def _scale(w: int, h: int, enhance: str, gpu: bool) -> str:
    if enhance == "ultra" and gpu:
        return f"libplacebo=w={w}:h={h}:upscaler=ewa_lanczossharp:downscaler=ewa_lanczos:format=yuv420p"
    flags = "lanczos+accurate_rnd+full_chroma_int" if enhance != "off" else "bicubic"
    return f"scale={w}:{h}:flags={flags}"


def video_chain(sw: int, sh: int, W: int, H: int, *, fit: str, enhance: str, denoise: float,
                sharpen: float, color: float, gpu: bool) -> str:  # fmt: skip
    """One filter chain [in] -> [out] for a main-track clip: denoise, fit, upscale, sharpen, colour."""
    pre: list[str] = []
    up = max(W / max(sw, 1), H / max(sh, 1))
    if enhance != "off" and denoise > 0 and up > 1.05:
        s = round(1.0 + 3.0 * denoise, 2)  # stronger when we enlarge noise more
        pre.append(f"hqdn3d={s}:{s * 0.75:.2f}:{s * 2:.2f}:{s * 1.5:.2f}")
    post: list[str] = []
    if enhance != "off" and sharpen > 0:
        post.append(f"cas={min(1.0, 0.15 + 0.6 * sharpen * (1.3 if up > 1.5 else 1.0)):.2f}")
    if color > 0:
        post.append(f"eq=contrast={1 + 0.08 * color:.3f}:saturation={1 + 0.18 * color:.3f}")
    if abs((sw / max(sh, 1)) / (W / H) - 1) < 0.02:
        fit = "cover"  # same shape: fill the frame exactly
    crop, w, h = fit_chain(sw, sh, W, H, fit)
    if crop:
        pre.append(crop)
    if fit == "blur":
        bg = (
            f"scale={W // 8}:{H // 8}:force_original_aspect_ratio=increase,crop={W // 8}:{H // 8},"
            f"gblur=sigma=6,eq=brightness=-0.06,scale={W}:{H}:flags=bilinear"
        )
        fg = ",".join([*pre, _scale(w, h, enhance, gpu), *post])
        return f"split=2[bgs][fgs];[bgs]{bg}[bgo];[fgs]{fg}[fgo];[bgo][fgo]overlay=(W-w)/2:(H-h)/2"
    chain = [*pre, _scale(w, h, enhance, gpu), *post]
    if fit == "fit" and (w, h) != (W, H):
        chain.append(f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black")
    return ",".join(chain)


# ---------------------------------------------------------------- images
def enhance_image(src: Path, dst: Path, *, scale: float = 2.0, ai: bool = True, sharpen: float = 0.5,
                  max_side: int = 4096) -> dict:  # fmt: skip
    """Upscale + clean an image. Uses Real-ESRGAN when available (ai=True), else Pillow."""
    with Image.open(src) as im0:
        im0 = ImageOps.exif_transpose(im0)
        sw, sh = im0.size
    tw, th = int(sw * scale), int(sh * scale)
    k = min(1.0, max_side / max(tw, th))
    tw, th = int(tw * k), int(th * k)
    method = "pillow"
    if ai and esrgan_bin() and scale > 1.01:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "x4.png"
            r = subprocess.run(
                [esrgan_bin(), "-i", str(src), "-o", str(tmp), "-n", "realesrgan-x4plus", "-s", "4"],
                capture_output=True, timeout=600, check=False,
            )  # fmt: skip
            if r.returncode == 0 and tmp.exists():
                with Image.open(tmp) as big:
                    out = big.convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
                method = "realesrgan"
    if method == "pillow":
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            mode = "RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB"
            im = im.convert(mode)
            if scale > 1.01:
                # two-step resize keeps edges cleaner than one big jump
                mid = (int(sw + (tw - sw) * 0.5), int(sh + (th - sh) * 0.5))
                im = im.resize(mid, Image.Resampling.LANCZOS).filter(ImageFilter.UnsharpMask(1.2, 40, 2))
                im = im.resize((tw, th), Image.Resampling.LANCZOS)
            else:
                im = im.resize((tw, th), Image.Resampling.LANCZOS) if (tw, th) != (sw, sh) else im
            out = im
    if sharpen > 0:
        out = out.filter(ImageFilter.UnsharpMask(radius=1.6, percent=int(60 + 120 * sharpen), threshold=2))
    if out.mode == "RGB":
        out = ImageEnhance.Contrast(out).enhance(1.03)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.suffix.lower() in (".jpg", ".jpeg"):
        out.convert("RGB").save(dst, quality=95, subsampling=0, optimize=True)
    else:
        out.save(dst, optimize=True)
    return {"w": out.width, "h": out.height, "method": method}
