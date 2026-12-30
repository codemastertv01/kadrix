# -*- coding: utf-8 -*-
"""
fontmetrics.py — fonts/ papkasidagi TTF/OTF shriftlarni o'qish (sof Python).

Subtitr qatorlarini ANIQ bo'lish va ekrandan chiqib ketmasligi uchun kerak.
Har bir shriftdan olinadi:
  * nomi (libass shu nom bilan topadi — to'liq nom, nameID 4)
  * harf kengliklari (cmap + hmtx)
  * SCALE — libass shriftni upm / (winAscent + winDescent) ga kichraytirib
    chizadi, shuning uchun ekrandagi haqiqiy kenglik shu koeffitsientga
    ko'paytiriladi (Montserrat'da o'lchab tasdiqlangan: 0.6402).

Foydalanuvchi fonts/ ga yangi .ttf qo'shsa — avtomatik paydo bo'ladi.
"""

import os
import struct

FONTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
DEFAULT_FONT = "Montserrat ExtraBold"


class Font:
    def __init__(self, path):
        self.path = path
        self.file = os.path.basename(path)
        with open(path, "rb") as f:
            self.data = f.read()
        self.tables = self._read_directory()
        self.upm = struct.unpack(">H", self._table("head")[18:20])[0]
        self.name = self._read_name(4) or self._read_name(1) or self.file
        self.family = self._read_name(16) or self._read_name(1) or self.name
        self._read_vertical()
        self._read_advances()
        self.cmap = self._read_cmap()
        self.scale = self.upm / float(self.win_ascent + self.win_descent)
        self.avg = (sum(self.advance(ord(c)) for c in "aeinorstlu") / 10.0) or 0.55
        self.weight = self._read_weight()

    # ---------------------------------------------------------------- jadval
    def _read_directory(self):
        d = self.data
        if d[:4] == b"ttcf":                       # shrift to'plami — birinchisi
            off = struct.unpack(">I", d[12:16])[0]
        else:
            off = 0
        num = struct.unpack(">H", d[off + 4:off + 6])[0]
        tables = {}
        for i in range(num):
            rec = d[off + 12 + 16 * i: off + 28 + 16 * i]
            tag = rec[:4].decode("latin-1")
            _, t_off, t_len = struct.unpack(">III", rec[4:16])
            tables[tag] = (t_off, t_len)
        return tables

    def _table(self, tag):
        if tag not in self.tables:
            return b""
        off, ln = self.tables[tag]
        return self.data[off:off + ln]

    def _read_name(self, name_id):
        t = self._table("name")
        if not t:
            return None
        count, str_off = struct.unpack(">HH", t[2:6])
        best = None
        for i in range(count):
            pid, eid, lid, nid, ln, off = struct.unpack(">HHHHHH", t[6 + 12 * i: 18 + 12 * i])
            if nid != name_id:
                continue
            raw = t[str_off + off: str_off + off + ln]
            if pid == 3 or pid == 0:
                s = raw.decode("utf-16-be", "replace")
                if pid == 3 and lid == 0x409:
                    return s
                best = best or s
            elif pid == 1 and best is None:
                best = raw.decode("mac_roman", "replace")
        return best

    def _read_weight(self):
        t = self._table("OS/2")
        return struct.unpack(">H", t[4:6])[0] if len(t) >= 6 else 400

    def _read_vertical(self):
        os2 = self._table("OS/2")
        hhea = self._table("hhea")
        asc, desc = struct.unpack(">hh", hhea[4:8])
        # what a browser uses for the CSS line box (hhea, or OS/2 typo when
        # USE_TYPO_METRICS is set) — needed to place text like the preview does
        self.css_ascent, self.css_descent = asc, abs(desc)
        if len(os2) >= 72 and struct.unpack(">H", os2[62:64])[0] & 0x80:
            ta, td = struct.unpack(">hh", os2[68:72])
            self.css_ascent, self.css_descent = ta, abs(td)
        if len(os2) >= 78:
            wa, wd = struct.unpack(">HH", os2[74:78])
            if wa + wd > 0:
                asc, desc = wa, -wd
        self.win_ascent, self.win_descent = asc, abs(desc)

    def _read_advances(self):
        hhea = self._table("hhea")
        n = struct.unpack(">H", hhea[34:36])[0]
        hmtx = self._table("hmtx")
        self.adv = [struct.unpack(">H", hmtx[4 * i: 4 * i + 2])[0] for i in range(n)]

    def _read_cmap(self):
        t = self._table("cmap")
        num = struct.unpack(">H", t[2:4])[0]
        subs = {}
        for i in range(num):
            pid, eid, off = struct.unpack(">HHI", t[4 + 8 * i: 12 + 8 * i])
            subs[(pid, eid)] = off
        for key in ((3, 10), (0, 4), (0, 6), (3, 1), (0, 3), (0, 1), (0, 0)):
            if key in subs:
                cm = self._parse_cmap_sub(t, subs[key])
                if cm:
                    return cm
        return {}

    @staticmethod
    def _parse_cmap_sub(t, off):
        fmt = struct.unpack(">H", t[off:off + 2])[0]
        cm = {}
        if fmt == 4:
            segx2 = struct.unpack(">H", t[off + 6:off + 8])[0]
            seg = segx2 // 2
            ends = struct.unpack(f">{seg}H", t[off + 14: off + 14 + segx2])
            p = off + 16 + segx2
            starts = struct.unpack(f">{seg}H", t[p: p + segx2])
            deltas = struct.unpack(f">{seg}h", t[p + segx2: p + 2 * segx2])
            ro_pos = p + 2 * segx2
            ranges = struct.unpack(f">{seg}H", t[ro_pos: ro_pos + segx2])
            for i in range(seg):
                for c in range(starts[i], ends[i] + 1):
                    if c == 0xFFFF:
                        continue
                    if ranges[i] == 0:
                        g = (c + deltas[i]) & 0xFFFF
                    else:
                        gp = ro_pos + 2 * i + ranges[i] + 2 * (c - starts[i])
                        g = struct.unpack(">H", t[gp:gp + 2])[0]
                        if g:
                            g = (g + deltas[i]) & 0xFFFF
                    if g:
                        cm[c] = g
        elif fmt == 12:
            n = struct.unpack(">I", t[off + 12: off + 16])[0]
            for i in range(n):
                s, e, g = struct.unpack(">III", t[off + 16 + 12 * i: off + 28 + 12 * i])
                if e - s > 0x3000:                  # ulkan diapazonlar (CJK) kerak emas
                    e = s + 0x3000
                for c in range(s, e + 1):
                    cm[c] = g + (c - s)
        return cm

    # ---------------------------------------------------------------- o'lcham
    def advance(self, cp):
        g = self.cmap.get(cp)
        if g is None:
            return 0.0
        a = self.adv[g] if g < len(self.adv) else self.adv[-1]
        return a / float(self.upm)

    def has(self, ch):
        return ord(ch) in self.cmap

    def width_em(self, text):
        em = 0.0
        for ch in text:
            a = self.advance(ord(ch))
            em += a if a else self.avg
        return em


_CACHE = {}


def load_all():
    """{to'liq nom: Font} — fonts/ dagi barcha shriftlar."""
    if _CACHE:
        return _CACHE
    for fn in sorted(os.listdir(FONTS_DIR)):
        if not fn.lower().endswith((".ttf", ".otf")):
            continue
        try:
            f = Font(os.path.join(FONTS_DIR, fn))
        except Exception:
            continue
        _CACHE[f.name] = f
    return _CACHE


def get(name):
    fonts = load_all()
    if name in fonts:
        return fonts[name]
    low = (name or "").lower()
    for k, f in fonts.items():
        if k.lower() == low or f.file.lower() == low:
            return f
    return fonts.get(DEFAULT_FONT) or next(iter(fonts.values()))


def text_width(text, font, size, spacing=0.0):
    """Matnning ekrandagi kengligi (piksel). font — shrift nomi."""
    f = get(font)
    return f.width_em(text) * size * f.scale + spacing * max(len(text) - 1, 0)


def scale_of(font):
    return get(font).scale


def css_baseline(font, line_height):
    """Baseline below the top of a CSS line box, in em (browser preview)."""
    f = get(font)
    a, d = f.css_ascent / f.upm, f.css_descent / f.upm
    return (line_height - (a + d)) / 2 + a


def ass_baseline(font):
    """Baseline below an \\an5 position in libass, in em (measured: libass
    centres the OS/2 win ascent+descent box on the position)."""
    f = get(font)
    return (f.win_ascent - (f.win_ascent + f.win_descent) / 2) / f.upm


def catalog():
    """Interfeys uchun ro'yxat."""
    out = []
    for name, f in load_all().items():
        out.append(dict(name=name, file=f.file, family=f.family, weight=f.weight,
                        uz=f.has("ʻ") and f.has("ʼ")))
    return out
