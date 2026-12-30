# -*- coding: utf-8 -*-
"""
overlays.py — videodagi matn va CTA elementlari (hook, sarlavha, Subscribe ...).

Har bir element — mustaqil qatlam:
  * matn: shrift, o'lcham, rang, urg'u rangi, kontur, soya, katta harf, qiyalik
  * fon: rang, shaffoflik, burchak radiusi (0 — to'rtburchak, 1 — "pill"),
    ramka (border) va uning rangi, ichki bo'shliq
  * ikonka: Subscribe (qo'ng'iroqcha), Like, Comment, Share, Save ... (SVG -> ASS)
  * vaqt: boshidan / oxiridan / foizda, davomiylik (0 — video oxirigacha)
  * joy: x, y (kadr ulushida) — interfeysda sichqoncha bilan suriladi
  * animatsiya 3 bosqichda:
        kirish  — fade, pop, zoom, grow, slide (4 tomondan), rise, spin, blur, typewriter
        davomiy — pulse, wiggle, float, heartbeat
        chiqish — fade, pop, zoom, slide (4 tomonga), blur
  * "bosish" (CTA): kursor kelib tugmani bosadi, tugma "Obuna bo'ldingiz ✓" holatiga o'tadi

Hammasi ASS (libass) orqali chiziladi — subtitr bilan bir xil qatlamda,
qo'shimcha render bosqichisiz.
"""

import math
import random
import re

import fontmetrics as FM

# ---------------------------------------------------------------------------
# Ikonkalar — Material Design Icons (Apache 2.0), 24x24
# ---------------------------------------------------------------------------
ICONS = {
    "bell": "M12 22c1.1 0 2-.9 2-2h-4c0 1.1.89 2 2 2zm6-6v-5c0-3.07-1.64-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.63 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z",
    "like": "M1 21h4V9H1v12zm22-11c0-1.1-.9-2-2-2h-6.31l.95-4.57.03-.32c0-.41-.17-.79-.44-1.06L14.17 1 7.59 7.59C7.22 7.95 7 8.45 7 9v10c0 1.1.9 2 2 2h9c.83 0 1.54-.5 1.84-1.22l3.02-7.05c.09-.23.14-.47.14-.73v-2z",
    "comment": "M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2z",
    "share": "M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92 1.61 0 2.92-1.31 2.92-2.92s-1.31-2.92-2.92-2.92z",
    "save": "M17 3H7c-1.1 0-1.99.9-1.99 2L5 21l7-3 7 3V5c0-1.1-.9-2-2-2z",
    "heart": "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z",
    "play": "M8 5v14l11-7z",
    "check": "M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z",
    "send": "M2.01 21L23 12 2.01 3 2 10l15 2-15 2z",
    "star": "M12 17.27L18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z",
    "arrow": "M12 4l-1.41 1.41L16.17 11H4v2h12.17l-5.58 5.59L12 20l8-8z",
    "fire": "M13.5.67s.74 2.65.74 4.8c0 2.06-1.35 3.73-3.41 3.73-2.07 0-3.63-1.67-3.63-3.73l.03-.36C5.21 7.51 4 10.62 4 14c0 4.42 3.58 8 8 8s8-3.58 8-8C20 8.61 17.41 3.8 13.5.67zM11.71 19c-1.78 0-3.22-1.4-3.22-3.14 0-1.62 1.05-2.76 2.81-3.12 1.77-.36 3.6-1.21 4.62-2.58.39 1.29.59 2.65.59 4.04 0 2.65-2.15 4.8-4.8 4.8z",
    "hand": "M9 11.24V7.5C9 6.12 10.12 5 11.5 5S14 6.12 14 7.5v3.74c1.21-.81 2-2.18 2-3.74C16 5.01 13.99 3 11.5 3S7 5.01 7 7.5c0 1.56.79 2.93 2 3.74zm9.84 4.63l-4.54-2.26c-.17-.07-.35-.11-.54-.11H13v-6c0-.83-.67-1.5-1.5-1.5S10 6.67 10 7.5v10.74l-3.43-.72c-.08-.01-.15-.03-.24-.03-.31 0-.59.13-.79.33l-.79.8 4.94 4.94c.27.27.65.44 1.06.44h6.79c.75 0 1.33-.55 1.44-1.28l.75-5.27c.01-.07.02-.14.02-.2 0-.62-.38-1.16-.91-1.38z",
}
ICON_LABELS = {"none": "None", "bell": "Bell", "like": "Like", "comment": "Comment",
               "share": "Share", "save": "Save", "heart": "Heart", "play": "Play",
               "check": "Check", "send": "Send", "star": "Star", "arrow": "Arrow",
               "fire": "Fire"}
HAND_TIP = (11.5, 4.2)          # "hand" ikonkasida barmoq uchi

# ---------------------------------------------------------------------------
# SVG path -> ASS drawing
# ---------------------------------------------------------------------------
_TOK = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _arc_to_beziers(x1, y1, rx, ry, phi, fa, fs, x2, y2):
    """SVG yoyini kubik Bezier bo'laklariga (W3C formulasi)."""
    if rx == 0 or ry == 0:
        return [(x1, y1, x2, y2, x2, y2)]
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = (x1p ** 2) / rx ** 2 + (y1p ** 2) / ry ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if fa == fs:
        co = -co
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dt > 0:
        dt -= 2 * math.pi
    elif fs and dt < 0:
        dt += 2 * math.pi
    n = max(1, int(math.ceil(abs(dt) / (math.pi / 2))))
    d = dt / n
    k = 4 / 3 * math.tan(d / 4)
    out = []
    for i in range(n):
        a1, a2 = t1 + i * d, t1 + (i + 1) * d
        e1x, e1y = math.cos(a1), math.sin(a1)
        e2x, e2y = math.cos(a2), math.sin(a2)
        p = [(e1x - k * e1y, e1y + k * e1x), (e2x + k * e2y, e2y - k * e2x), (e2x, e2y)]
        pts = []
        for ux, uy in p:
            X, Y = rx * ux, ry * uy
            pts += [cp * X - sp * Y + cx, sp * X + cp * Y + cy]
        out.append(tuple(pts))
    return out


def svg_to_ass(d, scale=1.0, ox=0.0, oy=0.0):
    toks = _TOK.findall(d)
    out = []
    i, cmd = 0, None
    x = y = sx = sy = 0.0
    lcx = lcy = None            # oxirgi boshqaruv nuqtasi (S/T uchun)
    last = None

    def P(px, py):
        return f"{px * scale + ox:.1f} {py * scale + oy:.1f}"

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        t = toks[i]
        if re.match(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                x, y = sx, sy
                last = cmd
                continue
        elif cmd is None:
            break
        rel = cmd.islower()
        C = cmd.upper()
        bx, by = (x, y) if rel else (0.0, 0.0)
        if C == "M":
            x, y = bx + num(), by + num()
            sx, sy = x, y
            out.append("m " + P(x, y))
            cmd = "l" if rel else "L"            # keyingi juftliklar — chiziq
            lcx = None
        elif C == "L":
            x, y = bx + num(), by + num()
            out.append("l " + P(x, y))
            lcx = None
        elif C == "H":
            x = (x if rel else 0) + num()
            out.append("l " + P(x, y))
            lcx = None
        elif C == "V":
            y = (y if rel else 0) + num()
            out.append("l " + P(x, y))
            lcx = None
        elif C in "CS":
            if C == "C":
                x1, y1 = bx + num(), by + num()
            else:
                if lcx is not None and last and last.upper() in "CS":
                    x1, y1 = 2 * x - lcx, 2 * y - lcy
                else:
                    x1, y1 = x, y
            x2, y2 = bx + num(), by + num()
            ex, ey = bx + num(), by + num()
            out.append("b " + P(x1, y1) + " " + P(x2, y2) + " " + P(ex, ey))
            lcx, lcy = x2, y2
            x, y = ex, ey
        elif C in "QT":
            if C == "Q":
                qx, qy = bx + num(), by + num()
            else:
                if lcx is not None and last and last.upper() in "QT":
                    qx, qy = 2 * x - lcx, 2 * y - lcy
                else:
                    qx, qy = x, y
            ex, ey = bx + num(), by + num()
            c1 = (x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y))
            c2 = (ex + 2 / 3 * (qx - ex), ey + 2 / 3 * (qy - ey))
            out.append("b " + P(*c1) + " " + P(*c2) + " " + P(ex, ey))
            lcx, lcy = qx, qy
            x, y = ex, ey
        elif C == "A":
            rx, ry, phi, fa, fs = num(), num(), num(), num(), num()
            ex, ey = bx + num(), by + num()
            for seg in _arc_to_beziers(x, y, rx, ry, phi, int(fa), int(fs), ex, ey):
                out.append("b " + P(seg[0], seg[1]) + " " + P(seg[2], seg[3]) + " "
                           + P(seg[4], seg[5]))
            x, y = ex, ey
            lcx = None
        last = cmd
    return " ".join(out)


def rounded_rect(w, h, r):
    r = max(0.0, min(r, w / 2, h / 2))
    if r < 0.5:
        return f"m 0 0 l {w:.1f} 0 l {w:.1f} {h:.1f} l 0 {h:.1f}"
    k = 0.5523 * r
    return (f"m {r:.1f} 0 l {w - r:.1f} 0 b {w - r + k:.1f} 0 {w:.1f} {r - k:.1f} {w:.1f} {r:.1f} "
            f"l {w:.1f} {h - r:.1f} b {w:.1f} {h - r + k:.1f} {w - r + k:.1f} {h:.1f} {w - r:.1f} {h:.1f} "
            f"l {r:.1f} {h:.1f} b {r - k:.1f} {h:.1f} 0 {h - r + k:.1f} 0 {h - r:.1f} "
            f"l 0 {r:.1f} b 0 {r - k:.1f} {r - k:.1f} 0 {r:.1f} 0")


# ---------------------------------------------------------------------------
# Tayyor elementlar (shablonlar)
# ---------------------------------------------------------------------------
BASE = dict(
    kind="text", text="", alts=[], icon="none", icon_color=None,
    anchor="start", at=0.0, dur=3.0,
    x=0.5, y=0.3, angle=0.0, max_width=0.86,
    font="Montserrat Black", size=80, color="#FFFFFF", accent=None, accent_last=True,
    upper=True, opacity=1.0, outline=0.10, outline_color="#000000", shadow=0.05,
    glow=False, glow_color="#27D3FF",
    bg=False, bg_color="#000000", bg_alpha=1.0, radius=0.3, pad=0.45, border=0.0,
    border_color="#FFFFFF", dim=0.0,
    anim_in="pop", from_dir="bottom", in_dur=0.35,
    anim_loop="none",
    anim_out="fade", to_dir="bottom", out_dur=0.3,
    click=False, done_text="", done_color="#3A3A3A", done_icon="check",
    sfx="none",
)

PRESETS = {
    # ---- hook va sarlavhalar
    "hook_big": dict(group="hook", label="Big headline", text="Nobody told you this secret!",
                     y=0.3, size=84, anim_in="pop", sfx="whoosh"),
    "hook_box": dict(group="hook", label="Yellow box", text="How was ICE made in the desert?",
                     font="Poppins Black", size=64, color="#111111", accent="#E50914",
                     outline=0.0, shadow=0.0, bg=True, bg_color="#FFD400", radius=0.35,
                     anim_in="rise", y=0.27, sfx="pop"),
    "hook_sticker": dict(group="hook", label="Sticker (question)", text="Did you know?",
                         size=72, color="#111111", accent="#E50914", outline=0.0, shadow=0.0,
                         bg=True, bg_color="#FFFFFF", radius=0.5, angle=-4, anim_in="spin",
                         anim_loop="wiggle", y=0.25, sfx="pop"),
    "breaking": dict(group="hook", label="Breaking (banner)", text="BREAKING: true story",
                     font="Anton Regular", size=62, outline=0.0, shadow=0.0, bg=True,
                     bg_color="#E50914", radius=0.12, anim_in="slide", from_dir="left",
                     anim_out="slide", to_dir="right", y=0.72, accent="#FFD400", sfx="whoosh"),
    "fact_number": dict(group="hook", label="Number / fact", text="2500 YEARS",
                        font="Anton Regular", size=170, color="#FFD400", outline=0.06,
                        anim_in="zoom", anim_loop="pulse", accent_last=False, y=0.35,
                        sfx="impact"),
    "minimal_tag": dict(group="hook", label="Minimal tag", text="True history",
                        font="Poppins SemiBold", size=44, upper=False, outline=0.0, shadow=0.0,
                        bg=True, bg_color="#000000", bg_alpha=0.55, radius=1.0,
                        anim_in="rise", y=0.18, accent_last=False),
    "neon_title": dict(group="hook", label="Neon title", text="The ancient ice house",
                       font="Righteous", size=80, upper=False, outline=0.04, glow=True,
                       glow_color="#27D3FF", anim_in="blur", y=0.3, accent_last=False),
    "typewriter": dict(group="hook", label="Typewriter", text="Part 1: Desert secret",
                       font="Kanit ExtraBold", size=60, upper=False, outline=0.0, shadow=0.0,
                       bg=True, bg_color="#000000", bg_alpha=0.75, radius=0.18,
                       anim_in="typewriter", y=0.22, accent_last=False),
    "lower_third": dict(group="hook", label="Lower third (name)", text="Professor Smith\nhistorian",
                        font="Poppins Bold", size=46, upper=False, outline=0.0, shadow=0.0,
                        bg=True, bg_color="#111111", bg_alpha=0.85, radius=0.15,
                        border=0.0, x=0.32, y=0.82, anim_in="slide", from_dir="left",
                        anim_out="slide", to_dir="left", accent_last=False, dur=4.0),
    "watermark": dict(group="hook", label="@channel tag", text="@mychannel",
                      font="Poppins SemiBold", size=36, upper=False, opacity=0.65,
                      outline=0.04, shadow=0.0, anim_in="fade", anim_out="none",
                      dur=0, x=0.82, y=0.06, accent_last=False),
    "endscreen": dict(group="hook", label="End screen", text="Watch the next video",
                      anchor="end", at=6.0, dur=6.0, dim=0.55, y=0.42, size=78,
                      anim_in="zoom", anim_out="none", accent_last=True),
    # ---- CTA
    "subscribe": dict(group="cta", label="Subscribe", kind="cta", text="Subscribe",
                      icon="play", font="Montserrat ExtraBold", size=54, outline=0.0,
                      shadow=0.04, bg=True, bg_color="#FF0000", radius=1.0, pad=0.5,
                      anchor="end", at=7.0, dur=4.5, y=0.47, anim_in="rise", anim_out="pop",
                      click=True, done_text="Subscribed", done_color="#3A3A3A",
                      accent_last=False, sfx="pop"),
    "like": dict(group="cta", label="Like", kind="cta", text="Hit like", icon="like",
                 icon_color="#065FD4", color="#111111", font="Montserrat ExtraBold", size=54,
                 outline=0.0, shadow=0.04, bg=True, bg_color="#FFFFFF", radius=1.0, pad=0.5,
                 anchor="pct", at=40, dur=3.5, y=0.47, anim_in="pop", anim_out="pop",
                 click=True, done_text="Thanks!", done_color="#065FD4", done_icon="like",
                 accent_last=False, sfx="pop"),
    "comment": dict(group="cta", label="Comment", kind="cta", text="Leave a comment",
                    icon="comment", icon_color="#111111", color="#111111",
                    font="Montserrat ExtraBold", size=50, outline=0.0, shadow=0.04, bg=True,
                    bg_color="#FFFFFF", radius=1.0, anchor="pct", at=60, dur=3.5, y=0.47,
                    anim_in="slide", from_dir="right", anim_loop="pulse", anim_out="slide",
                    to_dir="left", accent_last=False, sfx="whoosh"),
    "share": dict(group="cta", label="Share", kind="cta", text="Share with friends",
                  icon="share", font="Montserrat ExtraBold", size=50, outline=0.0, shadow=0.04,
                  bg=True, bg_color="#00B86B", radius=1.0, anchor="end", at=12.0, dur=3.5,
                  y=0.47, anim_in="pop", anim_loop="heartbeat", accent_last=False, sfx="pop"),
    "save": dict(group="cta", label="Save", kind="cta", text="Save it", icon="save",
                 icon_color="#FFD400", font="Montserrat ExtraBold", size=50, outline=0.0,
                 shadow=0.04, bg=True, bg_color="#111111", radius=1.0, border=0.06,
                 border_color="#FFD400", anchor="pct", at=75, dur=3.5, y=0.47, anim_in="grow",
                 click=True, done_text="Saved", done_color="#111111", done_icon="check",
                 accent_last=False, sfx="pop"),
    "bell": dict(group="cta", label="Bell", kind="cta", text="Tap the bell",
                 icon="bell", icon_color="#111111", color="#111111", font="Montserrat ExtraBold",
                 size=48, outline=0.0, shadow=0.04, bg=True, bg_color="#FFD400", radius=1.0,
                 anchor="end", at=4.0, dur=3.5, y=0.55, anim_in="rise", anim_loop="wiggle",
                 accent_last=False, sfx="pop"),
    "follow": dict(group="cta", label="Follow", kind="cta", text="Follow", icon="heart",
                   font="Montserrat ExtraBold", size=54, outline=0.0, shadow=0.04, bg=True,
                   bg_color="#FE2C55", radius=1.0, anchor="end", at=6.0, dur=4.0, y=0.47,
                   anim_in="pop", anim_loop="pulse", click=True, done_text="Thanks!",
                   done_color="#25F4EE", done_icon="check", accent_last=False, sfx="pop"),
}
PRESET_ORDER = ["hook_big", "hook_box", "hook_sticker", "breaking", "fact_number",
                "minimal_tag", "neon_title", "typewriter", "lower_third", "watermark",
                "endscreen", "subscribe", "like", "comment", "share", "save", "bell", "follow"]

ANIM_IN = {"none": "None", "fade": "Fade in", "pop": "Pop", "zoom": "Zoom out",
           "grow": "Grow from point", "rise": "Rise up", "slide": "Fly in from edge",
           "spin": "Spin", "blur": "From blur", "typewriter": "Typewriter"}
ANIM_LOOP = {"none": "None", "pulse": "Pulse", "wiggle": "Wiggle", "float": "Float",
             "heartbeat": "Heartbeat"}
ANIM_OUT = {"none": "None", "fade": "Fade out", "pop": "Pop out", "zoom": "Zoom in",
            "slide": "Fly out to edge", "blur": "Blur out"}
DIRS = {"left": "Left", "right": "Right", "top": "Top", "bottom": "Bottom"}


def element(preset=None, **over):
    e = dict(BASE)
    if preset in PRESETS:
        e.update({k: v for k, v in PRESETS[preset].items() if k not in ("group", "label")})
    e.update({k: v for k, v in over.items() if k in BASE or k in ("id", "preset", "on")})
    return e


def clean(e):
    """Kirishni tekshirish va chegaralash."""
    out = dict(BASE)
    for k, v in (e or {}).items():
        if k in BASE and v is not None:
            out[k] = v
    num = lambda k, lo, hi: min(hi, max(lo, float(out[k])))
    for k, lo, hi in (("x", -0.2, 1.2), ("y", -0.2, 1.2), ("size", 12, 400), ("dur", 0, 600),
                      ("at", -600, 600), ("angle", -45, 45), ("opacity", 0.05, 1),
                      ("outline", 0, 0.4), ("shadow", 0, 0.3), ("bg_alpha", 0, 1),
                      ("radius", 0, 1), ("pad", 0, 1.5), ("border", 0, 0.4), ("dim", 0, 0.9),
                      ("in_dur", 0.05, 3), ("out_dur", 0.05, 3), ("max_width", 0.2, 1)):
        try:
            out[k] = num(k, lo, hi)
        except (TypeError, ValueError):
            out[k] = BASE[k]
    for k, table in (("anim_in", ANIM_IN), ("anim_loop", ANIM_LOOP), ("anim_out", ANIM_OUT),
                     ("from_dir", DIRS), ("to_dir", DIRS)):
        if out[k] not in table:
            out[k] = BASE[k]
    if out["icon"] not in ICONS and out["icon"] != "none":
        out["icon"] = "none"
    if out["done_icon"] not in ICONS and out["done_icon"] != "none":
        out["done_icon"] = "check"
    if out["anchor"] not in ("start", "end", "pct"):
        out["anchor"] = "start"
    hexre = re.compile(r"^#[0-9A-Fa-f]{6}$")
    for k in ("color", "outline_color", "glow_color", "bg_color", "border_color", "done_color"):
        if not hexre.match(str(out[k])):
            out[k] = BASE[k]
    for k in ("accent", "icon_color"):
        if out[k] and not hexre.match(str(out[k])):
            out[k] = None
    out["text"] = str(out["text"])[:300]
    out["alts"] = [str(a)[:300] for a in (out.get("alts") or []) if str(a).strip()][:10]
    return out


def timing(e, total):
    if e["anchor"] == "end":
        start = total - e["at"]
    elif e["anchor"] == "pct":
        start = total * e["at"] / 100.0
    else:
        start = e["at"]
    start = max(0.0, min(start, total - 0.3))
    dur = e["dur"] if e["dur"] > 0 else total - start
    end = min(total, start + dur)
    return start, end


# ---------------------------------------------------------------------------
# ASS chizish
# ---------------------------------------------------------------------------
def _c(hex_rgb):
    h = hex_rgb.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def _a(alpha):
    """0..1 shaffofmaslik -> ASS alfa"""
    return f"&H{int(round((1 - max(0.0, min(1.0, alpha))) * 255)):02X}&"


def _cs(t):
    return max(0, int(round(t * 100)))


def _fmt(t):
    c = _cs(t)
    h, rem = divmod(c, 360000)
    m, rem = divmod(rem, 6000)
    s, cc = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cc:02d}"


def _esc(t):
    return t.replace("\\N", "\x00").replace("\\", "/").replace("{", "(").replace("}", ")") \
            .replace("\x00", "\\N")


def _wrap(text, measure, max_w):
    lines = []
    for para in text.split("\\N"):
        words, cur = para.split(), ""
        for w in words:
            cand = (cur + " " + w).strip()
            if cur and measure(cand.replace("*", "")) > max_w:
                lines.append(cur)
                cur = w
            else:
                cur = cand
        lines.append(cur)
    return [l for l in lines if l.strip()] or [""]


def _color_text(line, base, accent, last_accent, multi=False):
    """*so'z* -> urg'u rangi; kerak bo'lsa oxirgi so'z ham."""
    words = line.split(" ")
    out = []
    for i, w in enumerate(words):
        acc = ("*" in w) or (last_accent and i == len(words) - 1 and (len(words) > 1 or multi))
        w = w.replace("*", "")
        out.append(f"{{\\c{accent}}}{w}{{\\c{base}}}" if acc and accent else w)
    return " ".join(out)


class Layout:
    """Elementning o'lchamlari (fon, ikonka, matn joylashuvi)."""

    def __init__(self, e, text, W, H, icon):
        k = min(W, H) / 1080.0
        f = FM.get(e["font"])
        self.font = f.name
        self.em = e["size"] * k                       # ekrandagi em (px)
        self.fs = self.em / f.scale                   # ASS \fs
        measure = lambda t: f.width_em(t) * self.em
        self.lines = _wrap(text, measure, W * e["max_width"] - (self.em * 1.5 if icon else 0))
        self.line_w = max(measure(l.replace("*", "")) for l in self.lines)
        self.line_h = self.em * 1.2
        self.text_h = self.line_h * len(self.lines)
        self.icon = icon
        self.icon_s = self.em * 1.1 if icon else 0
        self.gap = self.em * 0.35 if icon else 0
        cw = self.icon_s + self.gap + self.line_w
        ch = max(self.icon_s, self.text_h)
        pad = e["pad"] if e["bg"] or e["border"] > 0 else 0.0
        self.px, self.py = self.em * pad * 1.1, self.em * pad * 0.7
        self.w, self.h = cw + 2 * self.px, ch + 2 * self.py
        self.cx, self.cy = e["x"] * W, e["y"] * H
        # matn markazi (ikonka bo'lsa — o'ngga suriladi)
        self.tx = self.cx - self.w / 2 + self.px + self.icon_s + self.gap + self.line_w / 2
        self.ty = self.cy + self.em * 0.04


def _phase_events(out, e, L, W, H, t0, t1, phase, state, layer0, rng, ph_ms):
    """Bitta bosqich (kirish / davomiy / chiqish) uchun barcha qatlamlar."""
    if t1 - t0 < 0.01:
        return
    ms = int((t1 - t0) * 1000)
    # --- harakat (move) va effekt teglari
    dx0 = dy0 = dx1 = dy1 = 0.0
    tags = ""
    fade_in = fade_out = 0
    off = lambda d: {"left": (-(L.cx + L.w / 2 + 40), 0), "right": (W - L.cx + L.w / 2 + 40, 0),
                     "top": (0, -(L.cy + L.h / 2 + 40)),
                     "bottom": (0, H - L.cy + L.h / 2 + 40)}[d]
    if phase == "in":
        a = e["anim_in"]
        if a == "fade":
            fade_in = ms
        elif a == "pop":
            tags += (f"\\fscx55\\fscy55\\t(0,{int(ms * 0.6)},\\fscx112\\fscy112)"
                     f"\\t({int(ms * 0.6)},{ms},\\fscx100\\fscy100)")
            fade_in = min(120, ms)
        elif a == "zoom":
            tags += f"\\fscx190\\fscy190\\t(0,{ms},0.6,\\fscx100\\fscy100)"
            fade_in = ms
        elif a == "grow":
            tags += f"\\fscx0\\fscy0\\t(0,{ms},0.7,\\fscx100\\fscy100)"
        elif a == "rise":
            dy0 = H * 0.06
            fade_in = ms
        elif a == "slide":
            dx0, dy0 = off(e["from_dir"])
        elif a == "spin":
            tags += f"\\frz{e['angle'] - 200:.0f}\\fscx20\\fscy20\\t(0,{ms},0.7,\\frz{e['angle']:.1f}\\fscx100\\fscy100)"
        elif a == "blur":
            tags += f"\\blur25\\t(0,{ms},\\blur0)"
            fade_in = ms
    elif phase == "out":
        a = e["anim_out"]
        if a == "fade":
            fade_out = ms
        elif a == "pop":
            tags += (f"\\t(0,{int(ms * 0.35)},\\fscx112\\fscy112)"
                     f"\\t({int(ms * 0.35)},{ms},\\fscx0\\fscy0)")
        elif a == "zoom":
            tags += f"\\t(0,{ms},1.6,\\fscx180\\fscy180)"
            fade_out = ms
        elif a == "slide":
            dx1, dy1 = off(e["to_dir"])
        elif a == "blur":
            tags += f"\\t(0,{ms},\\blur25)"
            fade_out = ms
    else:                                              # davomiy effekt
        a = e["anim_loop"]
        if a == "pulse":
            for s in range(0, ms - 700, 900):
                tags += f"\\t({s},{s + 450},\\fscx107\\fscy107)\\t({s + 450},{s + 900},\\fscx100\\fscy100)"
        elif a == "heartbeat":
            for s in range(0, ms - 900, 1300):
                tags += (f"\\t({s},{s + 120},\\fscx110\\fscy110)\\t({s + 120},{s + 240},\\fscx100\\fscy100)"
                         f"\\t({s + 300},{s + 420},\\fscx108\\fscy108)\\t({s + 420},{s + 560},\\fscx100\\fscy100)")
        elif a == "wiggle":
            ang = e["angle"]
            for s in range(200, ms - 600, 1500):
                for j, d in enumerate((7, -6, 5, -3, 0)):
                    tags += f"\\t({s + j * 90},{s + (j + 1) * 90},\\frz{ang + d})"
        elif a == "float":
            dy1 = -H * 0.012 * max(1.0, (t1 - t0) / 3)
    if phase == "hold" and ph_ms.get("click_press") is not None:
        p = ph_ms["click_press"]
        tags += f"\\t({p},{p + 90},\\fscx92\\fscy92)\\t({p + 90},{p + 200},\\fscx100\\fscy100)"
    if phase == "hold" and ph_ms.get("click_bump"):
        tags += "\\fscx92\\fscy92\\t(0,120,\\fscx100\\fscy100)"

    base_alpha = e["opacity"]
    fad = f"\\fad({fade_in},{fade_out})" if (fade_in or fade_out) else ""
    rot = f"\\frz{e['angle']:.1f}" if (e["angle"] and "\\frz" not in tags.split("\\t")[0]) else ""
    org = f"\\org({L.cx:.0f},{L.cy:.0f})"

    def pos(x, y):
        if dx0 or dy0 or dx1 or dy1:
            return f"\\move({x + dx0:.0f},{y + dy0:.0f},{x + dx1:.0f},{y + dy1:.0f})"
        return f"\\pos({x:.0f},{y:.0f})"

    start, end = _fmt(t0), _fmt(t1)
    head = f"{org}{rot}{fad}{tags}"
    phantom = f"m 0 0 m {L.w:.1f} {L.h:.1f} "

    # --- to'liq ekran qorayishi (yakuniy ekran uchun)
    if e["dim"] > 0 and phase != "none":
        # qatlam 1 — subtitrdan (4-6) PASTDA: faqat video qorayadi, subtitr emas
        out.append(f"Dialogue: 1,{start},{end},OV,,0,0,0,,{{\\an7\\pos(0,0)\\bord0\\shad0"
                   f"\\1c&H000000&\\1a{_a(e['dim'])}{fad}\\p1}}m 0 0 l {W} 0 l {W} {H} l 0 {H}{{\\p0}}")
    # --- fon
    bg_color = state["bg_color"]
    if e["bg"] or e["border"] > 0:
        r = e["radius"] * L.h / 2
        shape = rounded_rect(L.w, L.h, r)
        bord = e["border"] * L.em
        fill_a = _a(e["bg_alpha"] * base_alpha) if e["bg"] else "&HFF&"
        sh = int(round(e["shadow"] * L.em)) if e["bg"] else 0
        out.append(f"Dialogue: {layer0 + 1},{start},{end},OV,,0,0,0,,{{\\an5{pos(L.cx, L.cy)}{head}"
                   f"\\bord{bord:.1f}\\shad{sh}\\4c&H000000&\\4a&H90&\\1c{_c(bg_color)}\\1a{fill_a}"
                   f"\\3c{_c(e['border_color'])}\\3a{_a(base_alpha)}\\blur0.6\\p1}}{shape}{{\\p0}}")
    # --- ikonka
    icon = state["icon"]
    if icon and icon in ICONS:
        s = L.icon_s / 24.0
        ix = L.px
        iy = (L.h - L.icon_s) / 2
        path = svg_to_ass(ICONS[icon], s, ix, iy)
        col = state["icon_color"]
        ib = "" if (e["bg"] or e["border"]) else f"\\bord{max(1, L.em * 0.06):.1f}\\3c&H000000&"
        out.append(f"Dialogue: {layer0 + 2},{start},{end},OV,,0,0,0,,{{\\an5{pos(L.cx, L.cy)}{head}"
                   f"\\bord0\\shad0{ib}\\1c{_c(col)}\\1a{_a(base_alpha)}\\p1}}{phantom}{path}{{\\p0}}")
    # --- matn
    text_col = _c(state["color"])
    acc = _c(e["accent"]) if e["accent"] else None
    lines = state["lines"]
    outline = e["outline"] * L.em
    shadow = e["shadow"] * L.em if not e["bg"] else 0
    glow = ""
    if e["glow"]:
        glow = f"\\3c{_c(e['glow_color'])}\\blur{max(2, L.em * 0.08):.1f}"
        outline = max(outline, L.em * 0.05)
    # har bir qator alohida hodisa — qator oralig'i aniq 1.2 em (fon qutisi ham
    # shunga hisoblangan; libass'ning o'z oralig'i kattaroq va qutidan chiqib ketardi)
    n_lines = len(lines)

    def line_y(i):
        return L.ty + (i - (n_lines - 1) / 2) * L.line_h

    def ttags(y):
        return (f"\\an5{pos(L.tx, y)}{head}\\fn{L.font}\\fs{L.fs:.1f}\\c{text_col}"
                f"\\1a{_a(base_alpha)}\\3c{_c(e['outline_color'])}\\bord{outline:.1f}"
                f"\\shad{shadow:.1f}\\4c&H000000&\\4a&H70&\\q2{glow}")
    if state.get("typewriter"):
        plain = [l.replace("*", "") for l in lines]
        total_chars = sum(len(l) for l in plain)
        steps = max(1, total_chars)
        for j in range(1, steps + 1):
            ts = t0 + (t1 - t0) * (j - 1) / steps
            te = t0 + (t1 - t0) * j / steps
            left = j
            for i, l in enumerate(plain):
                shown, hidden = l[:max(0, left)], l[max(0, left):]
                left -= len(l)
                # ko'rinmagan qism shaffof — matn joyidan siljimaydi
                body_j = _esc(shown) + "{\\alpha&HFF&}" + _esc(hidden)
                tt = ttags(line_y(i)).replace(f"\\fad({fade_in},{fade_out})", "")
                out.append(f"Dialogue: {layer0 + 3},{_fmt(ts)},{_fmt(te)},OV,,0,0,0,,{{{tt}}}{body_j}")
    else:
        for i, l in enumerate(lines):
            body = _color_text(_esc(l), text_col, acc, e["accent_last"] and i == n_lines - 1,
                               n_lines > 1)
            out.append(f"Dialogue: {layer0 + 3},{start},{end},OV,,0,0,0,,{{{ttags(line_y(i))}}}{body}")


def _hand_events(out, e, L, W, H, t_show, t_click, layer):
    """Kursor (qo'l) kelib tugmani bosadi."""
    s = L.em * 1.9 / 24.0
    tx, ty = L.cx + L.w * 0.28, L.cy + L.h * 0.12          # bosiladigan nuqta
    x1, y1 = tx - HAND_TIP[0] * s, ty - HAND_TIP[1] * s
    x0, y0 = x1 + W * 0.18, y1 + H * 0.14
    path = svg_to_ass(ICONS["hand"], s)
    phantom = f"m 0 0 m {24 * s:.1f} {24 * s:.1f} "
    st = (f"\\an7\\bord{max(2, L.em * 0.07):.1f}\\3c&H000000&\\1c&HFFFFFF&\\shad0")
    t_arrive = t_click - 0.12
    out.append(f"Dialogue: {layer},{_fmt(t_show)},{_fmt(t_arrive)},OV,,0,0,0,,{{{st}"
               f"\\move({x0:.0f},{y0:.0f},{x1:.0f},{y1:.0f})\\fad(150,0)\\p1}}{phantom}{path}{{\\p0}}")
    out.append(f"Dialogue: {layer},{_fmt(t_arrive)},{_fmt(t_click + 0.5)},OV,,0,0,0,,{{{st}"
               f"\\pos({x1:.0f},{y1:.0f})\\t(100,190,\\fscx88\\fscy88)\\t(190,300,\\fscx100\\fscy100)"
               f"\\fad(0,200)\\p1}}{phantom}{path}{{\\p0}}")


def render(elements, W, H, total, seed=0, normalize=None, font_safe=None, accent=None):
    """
    Elementlar -> (styles, events, sfx).
    normalize / font_safe — subtitles.py'dagi matn tayyorlash funksiyalari.
    """
    events, sfx = [], []
    styles = ["Style: OV,Arial,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,"
              "100,100,0,0,1,0,0,5,0,0,0,1"]
    rng = random.Random(seed * 7919 + 13)
    for idx, raw in enumerate(elements or []):
        if raw.get("on") is False:
            continue
        e = clean(raw)
        if not e["accent"] and accent:
            e["accent"] = accent          # preview'dagi kabi: subtitr urg'u rangi
        text = e["text"]
        if e["alts"]:
            text = rng.choice([text] + e["alts"] if text.strip() else e["alts"])
        text = text.replace("\r", "").replace("\n", "\\N")
        if normalize:
            text = "\\N".join(normalize(p) for p in text.split("\\N"))
        if e["upper"]:
            text = text.upper().replace("\\N", "\\N")
        if font_safe:
            text = font_safe(text, e["font"])
        if not text.strip() and e["icon"] == "none":
            continue
        t0, t1 = timing(e, total)
        if t1 - t0 < 0.2:
            continue
        icon = e["icon"] if e["icon"] != "none" else None
        L = Layout(e, text, W, H, icon)
        layer0 = 20 + idx * 8
        in_d = min(e["in_dur"], (t1 - t0) * 0.4) if e["anim_in"] != "none" else 0.0
        out_d = min(e["out_dur"], (t1 - t0) * 0.3) if e["anim_out"] != "none" else 0.0
        if e["anim_in"] == "typewriter":
            n = len(text.replace("\\N", " "))
            in_d = min(max(0.4, n * 0.045), (t1 - t0) * 0.6)
        icon_col = e["icon_color"] or e["color"]
        st0 = dict(bg_color=e["bg_color"], icon=icon, icon_color=icon_col, color=e["color"],
                   lines=L.lines)
        ta, tb = t0 + in_d, t1 - out_d
        st_in = dict(st0, typewriter=e["anim_in"] == "typewriter")
        if in_d > 0:
            _phase_events(events, e, L, W, H, t0, ta, "in", st_in, layer0, rng, {})
        if e["click"] and e["done_text"].strip() and tb - ta > 1.2:
            # bosishdan oldin / keyin
            tc = ta + min(1.2, (tb - ta) * 0.45)
            _phase_events(events, e, L, W, H, ta, tc, "hold", st0, layer0, rng,
                          {"click_press": int((tc - ta) * 1000) - 100})
            done_txt = e["done_text"].replace("\n", "\\N")
            if normalize:
                done_txt = normalize(done_txt)
            if e["upper"]:
                done_txt = done_txt.upper()
            if font_safe:
                done_txt = font_safe(done_txt, e["font"])
            di = e["done_icon"] if e["done_icon"] != "none" else None
            L2 = Layout(dict(e), done_txt, W, H, di)
            st_done = dict(bg_color=e["done_color"], icon=di,
                           icon_color="#FFFFFF" if e["bg"] else icon_col,
                           color="#FFFFFF" if e["bg"] else e["color"], lines=L2.lines)
            _phase_events(events, e, L2, W, H, tc, tb, "hold", st_done, layer0, rng,
                          {"click_bump": True})
            if out_d > 0:
                _phase_events(events, e, L2, W, H, tb, t1, "out", st_done, layer0, rng, {})
            _hand_events(events, e, L, W, H, ta + 0.1, tc, layer0 + 6)
            sfx.append(("pop", max(0.0, tc - 0.02), 0.5))
        else:
            _phase_events(events, e, L, W, H, ta, tb, "hold", st0, layer0, rng, {})
            if out_d > 0:
                _phase_events(events, e, L, W, H, tb, t1, "out", st0, layer0, rng, {})
        if e["sfx"] in ("pop", "whoosh", "impact"):
            sfx.append((e["sfx"], max(0.0, t0 - (0.1 if e["sfx"] == "whoosh" else 0)), 0.45))
    return styles, events, sfx


def legacy(hook=None, hook_dur=2.8, cta=None):
    """Eski --hook / --cta parametrlarini elementlarga aylantirish."""
    out = []
    if hook:
        out.append(element("hook_big", text=hook, dur=hook_dur))
    if cta:
        out.append(element("subscribe", text=cta))
    return out


def catalog():
    return dict(presets={k: dict(element(k), label=PRESETS[k]["label"], group=PRESETS[k]["group"])
                         for k in PRESET_ORDER},
                order=PRESET_ORDER, icons=ICONS, icon_labels=ICON_LABELS,
                anim_in=ANIM_IN, anim_loop=ANIM_LOOP, anim_out=ANIM_OUT, dirs=DIRS,
                base=BASE)
