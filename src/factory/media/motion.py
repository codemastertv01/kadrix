"""Free animated scenes rendered locally (Pillow frames -> FFmpeg). No AI video needed.

Scene `motion` spec (written by the storyboard-creator skill):
  {"type": "code",    "title": "...", "code": "print('salom')", "language": "python"}
  {"type": "bullets", "title": "...", "bullets": ["...", "..."]}
  {"type": "title",   "title": "...", "subtitle": "..."}
"""

import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from pygments import lex
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.token import Comment, Keyword, Name, Number, Operator, String, Token

from factory.media import ffmpeg
from factory.media.ffmpeg import FFmpegError
from factory.media.specs import FPS
from factory.settings import get_settings

BG = (13, 17, 23)
PANEL = (22, 27, 34)
PANEL_BAR = (33, 38, 45)
TEXT = (230, 237, 243)
MUTED = (139, 148, 158)
ACCENT = (255, 214, 0)
THEME = [
    (Comment, (139, 148, 158)),
    (Keyword, (255, 123, 114)),
    (String, (165, 214, 255)),
    (Number, (121, 192, 255)),
    (Name.Function, (210, 168, 255)),
    (Name.Class, (255, 166, 87)),
    (Name.Builtin, (121, 192, 255)),
    (Operator, (255, 123, 114)),
]


@lru_cache(maxsize=32)
def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size)


def _sans(size: int) -> ImageFont.FreeTypeFont:
    return _font(get_settings().font_path, size)


def _mono(size: int) -> ImageFont.FreeTypeFont:
    return _font(get_settings().mono_font_path, size)


def _color(tok: Any) -> tuple[int, int, int]:
    while tok is not Token:
        for t, c in THEME:
            if tok is t:
                return c
        tok = tok.parent
    return TEXT


def _wrap(d: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if d.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


class Layout:
    def __init__(self, size: tuple[int, int]):
        self.w, self.h = size
        self.vertical = self.h > self.w
        self.pad = int(self.w * 0.07)
        # keep the bottom ~35% free in vertical videos (captions + Shorts UI)
        self.title_y = int(self.h * (0.10 if self.vertical else 0.08))
        self.content_top = int(self.h * (0.24 if self.vertical else 0.24))
        self.content_bottom = int(self.h * (0.62 if self.vertical else 0.80))


def _background(lay: Layout) -> Image.Image:
    img = Image.new("RGB", (lay.w, lay.h), BG)
    d = ImageDraw.Draw(img)
    step = max(lay.w // 18, 40)
    for x in range(0, lay.w, step):  # subtle dot grid
        for y in range(0, lay.h, step):
            d.point((x, y), fill=(30, 36, 44))
    return img


def _draw_title(d: ImageDraw.ImageDraw, lay: Layout, title: str, t: float) -> int:
    f = _sans(int(lay.w * (0.068 if lay.vertical else 0.042)))
    lines = _wrap(d, title, f, lay.w - 2 * lay.pad)[:3]
    a = _ease(t / 0.4)
    y = lay.title_y + int((1 - a) * 30)
    col = tuple(int(BG[i] + (TEXT[i] - BG[i]) * a) for i in range(3))
    for line in lines:
        d.text((lay.pad, y), line, font=f, fill=col)
        y += int(f.size * 1.18)
    d.rectangle((lay.pad, y + 10, lay.pad + int(lay.w * 0.18 * a), y + 18), fill=ACCENT)
    return y + 40


def _code_frame_text(code: str, lang: str) -> list[list[tuple[str, tuple[int, int, int]]]]:
    try:
        lexer = get_lexer_by_name(lang or "text")
    except Exception:  # noqa: BLE001
        lexer = TextLexer()
    lines: list[list[tuple[str, tuple[int, int, int]]]] = [[]]
    for tok, val in lex(code.rstrip("\n"), lexer):
        parts = val.split("\n")
        for i, part in enumerate(parts):
            if i:
                lines.append([])
            if part:
                lines[-1].append((part, _color(tok)))
    return lines


def _draw_code(
    img: Image.Image, lay: Layout, spec: dict[str, Any], top: int, progress: float, t: float
) -> None:
    d = ImageDraw.Draw(img)
    code = spec.get("code", "")
    lines = _code_frame_text(code, spec.get("language", "python"))
    n_lines = max(len(lines), 1)
    longest = max((sum(len(p) for p, _ in ln) for ln in lines), default=1)
    box_w = lay.w - 2 * lay.pad
    inner_w = box_w - 80
    avail_h = lay.content_bottom - top - 90
    size = min(int(inner_w / max(longest, 18) / 0.6), int(avail_h / n_lines / 1.4), int(lay.w * 0.045))
    f = _mono(max(size, 18))
    line_h = int(f.size * 1.4)
    box_h = n_lines * line_h + 110
    x0, y0 = lay.pad, top
    d.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=24, fill=PANEL)
    d.rounded_rectangle((x0, y0, x0 + box_w, y0 + 56), radius=24, fill=PANEL_BAR)
    d.rectangle((x0, y0 + 30, x0 + box_w, y0 + 56), fill=PANEL_BAR)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse((x0 + 24 + i * 34, y0 + 18, x0 + 44 + i * 34, y0 + 38), fill=c)
    fname = spec.get("filename") or {
        "python": "main.py",
        "javascript": "app.js",
        "bash": "terminal",
        "html": "index.html",
    }.get(spec.get("language", ""), "code")
    fs = _sans(26)
    d.text((x0 + box_w / 2 - d.textlength(fname, font=fs) / 2, y0 + 14), fname, font=fs, fill=MUTED)
    total = sum(sum(len(p) for p, _ in ln) for ln in lines)
    budget = int(total * progress)
    y = y0 + 80
    cursor = (x0 + 40, y)
    for ln in lines:
        x = x0 + 40
        for part, col in ln:
            if budget <= 0:
                break
            shown = part[:budget]
            d.text((x, y), shown, font=f, fill=col)
            x += d.textlength(shown, font=f)
            budget -= len(shown)
            cursor = (x, y)
        if budget <= 0:
            break
        y += line_h
        cursor = (x0 + 40, y) if budget > 0 else cursor
    if int(t * 2) % 2 == 0 or progress < 1:
        cx, cy = cursor
        d.rectangle((cx + 2, cy + 4, cx + 6, cy + f.size + 4), fill=ACCENT)


def _draw_bullets(
    img: Image.Image, lay: Layout, spec: dict[str, Any], top: int, t: float, dur: float
) -> None:
    d = ImageDraw.Draw(img)
    bullets = [b for b in spec.get("bullets", []) if b][:6]
    if not bullets:
        return
    f = _sans(int(lay.w * (0.052 if lay.vertical else 0.034)))
    per = max((dur * 0.75) / len(bullets), 0.4)
    y = top + 20
    for i, b in enumerate(bullets):
        a = _ease((t - i * per) / 0.35)
        if a <= 0:
            break
        x = lay.pad + int((1 - a) * 60)
        r = f.size // 3
        d.ellipse((x, y + f.size // 2 - r, x + 2 * r, y + f.size // 2 + r), fill=ACCENT)
        col = tuple(int(BG[k] + (TEXT[k] - BG[k]) * a) for k in range(3))
        for j, line in enumerate(_wrap(d, b, f, lay.w - 2 * lay.pad - 3 * r)[:3]):
            d.text((x + 3 * r, y + j * int(f.size * 1.2)), line, font=f, fill=col)
        y += int(f.size * 1.2) * min(len(_wrap(d, b, f, lay.w - 2 * lay.pad - 3 * r)), 3) + f.size


def _draw_big_title(img: Image.Image, lay: Layout, spec: dict[str, Any], t: float) -> None:
    d = ImageDraw.Draw(img)
    f = _sans(int(lay.w * (0.10 if lay.vertical else 0.065)))
    lines = _wrap(d, spec.get("title", ""), f, lay.w - 2 * lay.pad)[:4]
    a = _ease(t / 0.5)
    total = len(lines) * int(f.size * 1.15)
    y = int(lay.h * (0.30 if lay.vertical else 0.38)) - total // 2 + int((1 - a) * 40)
    for line in lines:
        w = d.textlength(line, font=f)
        d.text(
            ((lay.w - w) / 2, y),
            line,
            font=f,
            fill=ACCENT if a >= 1 else TEXT,
            stroke_width=3,
            stroke_fill=(0, 0, 0),
        )
        y += int(f.size * 1.15)
    sub = spec.get("subtitle", "")
    if sub:
        fs = _sans(int(f.size * 0.45))
        a2 = _ease((t - 0.4) / 0.5)
        col = tuple(int(BG[k] + (MUTED[k] - BG[k]) * a2) for k in range(3))
        for line in _wrap(d, sub, fs, lay.w - 2 * lay.pad)[:2]:
            w = d.textlength(line, font=fs)
            d.text(((lay.w - w) / 2, y + 20), line, font=fs, fill=col)
            y += int(fs.size * 1.3)


def render_frame(
    spec: dict[str, Any], size: tuple[int, int], t: float, dur: float, bg: Image.Image | None = None
) -> Image.Image:
    lay = Layout(size)
    img = (bg or _background(lay)).copy()
    kind = spec.get("type", "title")
    if kind == "title":
        _draw_big_title(img, lay, spec, t)
        return img
    d = ImageDraw.Draw(img)
    top = _draw_title(d, lay, spec.get("title", ""), t) if spec.get("title") else lay.content_top
    top = max(top, lay.content_top)
    if kind == "code":
        typing_end = max(dur * 0.7, 0.5)
        _draw_code(img, lay, spec, top, _ease(min(t / typing_end, 1.0)) if t < typing_end else 1.0, t)
    elif kind == "bullets":
        _draw_bullets(img, lay, spec, top, t, dur)
    return img


def render_scene(spec: dict[str, Any], size: tuple[int, int], dur: float, out: Path) -> Path:
    """Render an animated scene to an H.264 clip of exactly `dur` seconds."""
    w, h = size
    frames = max(int(round(dur * FPS)), 1)
    bg = _background(Layout(size))
    cmd = [
        *ffmpeg.ffmpeg_cmd(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-frames:v",
        str(frames),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-vf",
        "setsar=1",
        "-an",
        str(out),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin
    last_key, last_bytes = None, b""
    try:
        for i in range(frames):
            t = i / FPS
            # reuse identical frames (static parts of the scene) to keep rendering fast
            key = (round(t, 2) if t < 1.2 else None, _frame_key(spec, t, dur))
            if key != last_key:
                last_bytes = render_frame(spec, size, t, dur, bg).tobytes()
                last_key = key
            proc.stdin.write(last_bytes)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode() if proc.stderr else ""
    if proc.wait() != 0:
        raise FFmpegError(f"motion render xato: {err[-500:]}")
    return out


def _frame_key(spec: dict[str, Any], t: float, dur: float) -> Any:
    kind = spec.get("type")
    if kind == "code":
        typing_end = max(dur * 0.7, 0.5)
        if t < typing_end:
            total = len(spec.get("code", ""))
            return int(total * _ease(t / typing_end))
        return ("blink", int(t * 2) % 2)
    if kind == "bullets":
        n = max(len(spec.get("bullets", [])), 1)
        per = max((dur * 0.75) / n, 0.4)
        idx = int(t / per)
        return (idx, round(min((t - idx * per) / 0.35, 1.0), 1))
    return round(min(t, 1.0), 2)
