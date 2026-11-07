"""Scene images + thumbnails. Pillow templates are free; Nano Banana is optional & paid."""

import hashlib
import logging
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from factory import budget
from factory.budget import PaidCallRefused
from factory.media import ffmpeg
from factory.media.specs import FPS
from factory.settings import get_settings

log = logging.getLogger("factory")
NANO_BANANA_MODEL = "gemini-2.5-flash-image"
NANO_BANANA_PRICE = 0.04

PALETTES = [
    ((32, 18, 8), (196, 92, 28)),
    ((10, 30, 40), (40, 150, 140)),
    ((40, 10, 30), (200, 60, 90)),
    ((20, 20, 20), (220, 170, 40)),
]


def _font(size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(get_settings().font_path, size)
    except OSError:
        return ImageFont.load_default(size)


def _gradient(size: tuple[int, int], seed: str) -> Image.Image:
    a, b = PALETTES[int(hashlib.md5(seed.encode()).hexdigest(), 16) % len(PALETTES)]
    w, h = size
    img = Image.new("RGB", size)
    px = img.load()
    for y in range(h):
        t = y / max(h - 1, 1)
        c = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
        for x in range(w):
            px[x, y] = c
    return img


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def template_image(text: str, size: tuple[int, int], out: Path, seed: str = "") -> Path:
    img = _gradient((size[0] // 4, size[1] // 4), seed or text).resize(size)
    img = img.filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(img)
    f = _font(size[0] // 14)
    lines = _wrap(d, text, f, int(size[0] * 0.85))
    y = size[1] // 2 - len(lines) * f.size // 2
    for line in lines:
        w = d.textlength(line, font=f)
        d.text(((size[0] - w) / 2, y), line, font=f, fill="white", stroke_width=4, stroke_fill="black")
        y += int(f.size * 1.2)
    img.save(out)
    return out


def scene_image(channel_id: str, prompt: str, size: tuple[int, int], out: Path, use_ai: bool = False) -> Path:
    s = get_settings()
    if use_ai and not s.dry_run:
        try:
            return _nano_banana(channel_id, prompt, size, out)
        except PaidCallRefused as e:
            log.info("nano banana refused, template ishlatiladi: %s", e)
    return template_image(prompt[:60], size, out, seed=prompt)


def _nano_banana(channel_id: str, prompt: str, size: tuple[int, int], out: Path) -> Path:
    budget.authorize(channel_id, "nano-banana", NANO_BANANA_PRICE)
    from io import BytesIO

    from google import genai

    client = genai.Client(api_key=get_settings().gemini_api_key)
    aspect = "9:16" if size[1] > size[0] else "16:9"
    r = client.models.generate_content(
        model=NANO_BANANA_MODEL, contents=f"{prompt}. Aspect ratio {aspect}. No text."
    )
    for part in r.candidates[0].content.parts:
        if part.inline_data:
            img = Image.open(BytesIO(part.inline_data.data)).convert("RGB")
            img = _cover(img, size)
            img.save(out)
            budget.record(channel_id, "nano-banana", NANO_BANANA_PRICE, prompt[:80])
            return out
    raise RuntimeError("Nano Banana rasm qaytarmadi")


def _cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    sw, sh = size
    scale = max(sw / img.width, sh / img.height)
    img = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1))
    left, top = (img.width - sw) // 2, (img.height - sh) // 2
    return img.crop((left, top, left + sw, top + sh))


def image_to_clip(
    img: Path, duration_s: float, size: tuple[int, int], out: Path, zoom_in: bool = True
) -> Path:
    """Ken-Burns slow zoom on a still image."""
    w, h = size
    frames = max(int(duration_s * FPS), 1)
    z = "min(1+0.0008*on,1.15)" if zoom_in else "max(1.15-0.0008*on,1)"
    vf = (
        f"scale={w * 2}:{h * 2},zoompan=z='{z}':d={frames}:s={w}x{h}:fps={FPS}"
        ":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)',setsar=1"
    )
    ffmpeg.run(
        [
            "-loop",
            "1",
            "-i",
            str(img),
            "-vf",
            vf,
            "-t",
            f"{duration_s:.3f}",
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


def thumbnail(
    text: str, size: tuple[int, int], out: Path, background: Path | None = None, variant: int = 0
) -> Path:
    if background and background.exists():
        img = _cover(Image.open(background).convert("RGB"), size)
    else:
        img = _gradient((size[0] // 4, size[1] // 4), text + str(variant)).resize(size)
    img = Image.blend(img, Image.new("RGB", size, (0, 0, 0)), 0.25)
    d = ImageDraw.Draw(img)
    f = _font(int(min(size) * (0.16 if variant % 2 == 0 else 0.12)))
    colors = ["#FFE600", "#FFFFFF", "#00E5FF"]
    lines = _wrap(d, text.upper(), f, int(size[0] * 0.9))
    total = len(lines) * int(f.size * 1.1)
    y = (size[1] - total) * (0.5 if variant % 2 == 0 else 0.8)
    for line in lines:
        w = d.textlength(line, font=f)
        x = (size[0] - w) / 2 if variant % 2 == 0 else size[0] * 0.05
        d.text(
            (x, y),
            line,
            font=f,
            fill=colors[variant % 3],
            stroke_width=max(f.size // 12, 3),
            stroke_fill="black",
        )
        y += int(f.size * 1.1)
    img.save(out, quality=90)
    if out.stat().st_size > 2 * 1024 * 1024:  # YouTube thumbnail limit
        img.save(out, quality=70)
    return out
