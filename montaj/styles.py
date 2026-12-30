# -*- coding: utf-8 -*-
"""
styles.py — ijodiy dvigatel: har safar yangi montaj.

Montaj ustasi bir xil materialdan har safar boshqa video yasaydi: ritm,
kamera harakati, o'tishlar, rang — hammasi o'zgaradi. Bu modul shuni qiladi.

Asosiy g'oya — SEED. Bitta son butun montaj qarorlarini belgilaydi:
  * yangi seed  -> butunlay yangi variant (boshqa kesimlar, harakat, rang...)
  * shu seed    -> aynan shu montaj (masalan faqat subtitr rangini
                   o'zgartirib qayta render qilish uchun)

Tarkibi:
  PACKS        — montaj uslublari (Kinematik, Dinamik, Energetik ...)
  LOOKS        — rang korreksiyasi (Kino, Iliq, Vintage ...)
  TRANSITIONS  — o'tishlar (ffmpeg xfade)
  plan_edit()  — kesimlar + har bir kadr uchun to'liq ko'rsatma
"""

import math
import random

# ---------------------------------------------------------------------------
# Rang "look"lari — butun videoga yakuniy bosqichda qo'llanadi
# ---------------------------------------------------------------------------
LOOKS = {
    "natural": dict(label="Natural", css="contrast(1.04) saturate(1.06)",
                    vf="eq=contrast=1.04:saturation=1.06"),
    "cinematic": dict(label="Cinema (teal & orange)",
                      css="contrast(1.1) saturate(1.08) sepia(.12) hue-rotate(-8deg)",
                      vf="colorbalance=rs=-0.06:bs=0.07:rm=0.03:bm=-0.02:rh=0.07:gh=0.02:bh=-0.07,"
                         "curves=preset=medium_contrast,eq=saturation=1.08"),
    "warm": dict(label="Warm (golden hour)", css="contrast(1.05) saturate(1.12) sepia(.22)",
                 vf="colortemperature=temperature=5200:mix=0.8,vibrance=intensity=0.12,"
                    "eq=contrast=1.04"),
    "cool": dict(label="Cool / moody", css="contrast(1.08) saturate(.88) hue-rotate(10deg) brightness(.96)",
                 vf="colortemperature=temperature=8200:mix=0.7,eq=saturation=0.9:contrast=1.07:"
                    "brightness=-0.015"),
    "vivid": dict(label="Vivid (Shorts)", css="contrast(1.12) saturate(1.3)",
                  vf="vibrance=intensity=0.28,curves=preset=increase_contrast"),
    "matte": dict(label="Matte film", css="contrast(.92) saturate(.92) brightness(1.04)",
                  vf="curves=all='0/0.07 0.5/0.5 1/0.95',eq=saturation=0.92"),
    "vintage": dict(label="Vintage", css="sepia(.45) contrast(1.05) saturate(.85)",
                    vf="curves=preset=vintage,eq=saturation=0.88"),
    "bw": dict(label="Black & white", css="grayscale(1) contrast(1.2)",
               vf="hue=s=0,curves=preset=strong_contrast"),
}

# ---------------------------------------------------------------------------
# O'tishlar. dur — davomiylik oralig'i (s), sfx — ovoz effekti
# ---------------------------------------------------------------------------
TRANSITIONS = {
    "cut":        dict(label="Cut", dur=(0, 0), sfx=None),
    "fade":       dict(label="Soft fade", dur=(0.35, 0.6), sfx=None),
    "dissolve":   dict(label="Dissolve", dur=(0.4, 0.7), sfx=None),
    "fadeblack":  dict(label="Dip to black", dur=(0.5, 0.8), sfx=None),
    "fadewhite":  dict(label="White flash", dur=(0.18, 0.3), sfx="impact"),
    "smoothleft": dict(label="Whip left", dur=(0.22, 0.32), sfx="whoosh"),
    "smoothright": dict(label="Whip right", dur=(0.22, 0.32), sfx="whoosh"),
    "smoothup":   dict(label="Whip up", dur=(0.22, 0.32), sfx="whoosh"),
    "zoomin":     dict(label="Zoom transition", dur=(0.3, 0.4), sfx="whoosh"),
    "hblur":      dict(label="Blur transition", dur=(0.28, 0.4), sfx="whoosh"),
    "circleopen": dict(label="Circle", dur=(0.4, 0.55), sfx=None),
    "slideleft":  dict(label="Slide", dur=(0.3, 0.42), sfx="whoosh"),
}

# ---------------------------------------------------------------------------
# Montaj uslublari
# ---------------------------------------------------------------------------
# seg        — kadr uzunligi oralig'i (s)
# trans      — oddiy kesimdagi o'tish ehtimollari
# part_trans — yangi ovoz (yangi mavzu) boshlanishidagi o'tishlar
# motion     — kamera harakati kuchi (0.6 yumshoq ... 1.5 kuchli)
# slowmo     — sekin harakat ehtimoli, reverse/freeze — teskari / stop-kadr
# punch      — kesimda "zarb" zoom ehtimoli
PACKS = {
    "cinematic": dict(
        label="Cinematic", desc="Calm rhythm, soft transitions, film color",
        seg=(3.2, 6.0), motion=0.8, slowmo=0.45, reverse=0.06, freeze=0.05, punch=0.0,
        trans={"cut": 0.72, "fade": 0.12, "fadeblack": 0.06, "dissolve": 0.06, "hblur": 0.04},
        part_trans={"fadeblack": 0.45, "fade": 0.25, "dissolve": 0.3},
        looks=["cinematic", "matte", "cool", "warm"], grain=0.10, letterbox=0.4,
        sub_templates=["elegant", "karaoke", "classic", "minimal", "sweep"]),
    "dynamic": dict(
        label="Dynamic", desc="Fast cuts, whip transitions — for Shorts/Reels",
        seg=(1.7, 3.2), motion=1.15, slowmo=0.2, reverse=0.08, freeze=0.04, punch=0.15,
        trans={"cut": 0.74, "smoothleft": 0.06, "smoothright": 0.06, "smoothup": 0.04,
               "zoomin": 0.05, "fadewhite": 0.05},
        part_trans={"fadewhite": 0.3, "zoomin": 0.3, "smoothleft": 0.2, "smoothup": 0.2},
        looks=["vivid", "natural", "warm", "cinematic"], grain=0.04, letterbox=0.0,
        sub_templates=["hormozi", "boxed", "bounce", "karaoke", "beast", "slide"]),
    "energetic": dict(
        label="Energetic", desc="Very fast rhythm, punch zooms, flashes",
        seg=(1.2, 2.3), motion=1.4, slowmo=0.1, reverse=0.1, freeze=0.06, punch=0.25,
        trans={"cut": 0.68, "smoothleft": 0.07, "smoothright": 0.07, "zoomin": 0.07,
               "fadewhite": 0.06, "slideleft": 0.05},
        part_trans={"fadewhite": 0.4, "zoomin": 0.35, "smoothup": 0.25},
        looks=["vivid", "natural", "cinematic"], grain=0.03, letterbox=0.0,
        sub_templates=["beast", "hormozi", "comic", "bounce", "pop"]),
    "documentary": dict(
        label="Documentary", desc="Calm, clear, trustworthy — educational content",
        seg=(3.8, 6.8), motion=0.7, slowmo=0.3, reverse=0.04, freeze=0.06, punch=0.0,
        trans={"cut": 0.82, "fade": 0.12, "dissolve": 0.06},
        part_trans={"fade": 0.5, "fadeblack": 0.3, "dissolve": 0.2},
        looks=["natural", "warm", "matte", "cinematic"], grain=0.07, letterbox=0.15,
        sub_templates=["classic", "karaoke", "elegant", "minimal", "reveal"]),
    "dreamy": dict(
        label="Dreamy", desc="Slow motion, dissolves, warm colors",
        seg=(3.5, 6.5), motion=0.65, slowmo=0.7, reverse=0.08, freeze=0.03, punch=0.0,
        trans={"cut": 0.45, "dissolve": 0.3, "fade": 0.25},
        part_trans={"dissolve": 0.5, "fadewhite": 0.2, "fade": 0.3},
        looks=["warm", "matte", "vintage"], grain=0.06, letterbox=0.25,
        sub_templates=["elegant", "neon", "minimal", "reveal"]),
    "minimal": dict(
        label="Minimal", desc="Clean cuts and gentle motion only",
        seg=(2.8, 4.8), motion=0.6, slowmo=0.15, reverse=0.0, freeze=0.0, punch=0.0,
        trans={"cut": 1.0},
        part_trans={"cut": 0.6, "fade": 0.4},
        looks=["natural", "matte"], grain=0.0, letterbox=0.0,
        sub_templates=["minimal", "classic", "karaoke", "boxed"]),
}

PACK_ORDER = ["cinematic", "dynamic", "energetic", "documentary", "dreamy", "minimal"]

# "Avto" rejimda format bo'yicha uslub ehtimollari
AUTO_WEIGHTS = {
    "tall": {"dynamic": 4, "energetic": 3, "cinematic": 2, "documentary": 1, "dreamy": 1,
             "minimal": 1},
    "wide": {"cinematic": 4, "documentary": 4, "dynamic": 2, "dreamy": 1, "minimal": 1,
             "energetic": 1},
    "box": {"dynamic": 3, "cinematic": 3, "documentary": 2, "energetic": 1, "dreamy": 1,
            "minimal": 1},
}

TRANSITION_LEVELS = {"auto": None, "cuts": 0.0, "few": 0.5, "many": 1.8}

# Kamera harakatlari
MOTIONS = ["push_in", "pull_out", "pan", "tilt", "drift", "detail", "push_in", "pan"]


def weighted(rng, table):
    items = [(k, w) for k, w in table.items() if w > 0]
    total = sum(w for _, w in items)
    r = rng.random() * total
    for k, w in items:
        r -= w
        if r <= 0:
            return k
    return items[-1][0]


def aspect_class(W, H):
    if W > H:
        return "wide"
    if H / W > 1.5:
        return "tall"
    return "box"


def choose_pack(rng, name, aspect):
    if name in PACKS:
        return name
    return weighted(rng, AUTO_WEIGHTS.get(aspect, AUTO_WEIGHTS["box"]))


def choose_look(rng, name, pack):
    if name in LOOKS:
        return name
    return rng.choice(PACKS[pack]["looks"])


# ---------------------------------------------------------------------------
# Kesimlar
# ---------------------------------------------------------------------------
def build_cuts(rng, total, pack, part_starts, markers, pace=1.0):
    """
    Kesim nuqtalari. Har bir kadr uzunligi uslub oralig'idan tasodifiy
    olinadi (bir xil ritm hech qachon takrorlanmaydi), keyin yaqin atrofdagi
    gap chegarasiga (pauza / nuqta) suriladi. Yangi ovoz fayli boshlanishi —
    har doim kesim (yangi mavzu = yangi kadr).
    """
    lo, hi = pack["seg"]
    lo, hi = lo * pace, hi * pace
    min_len = max(0.9, lo * 0.6)
    hard = sorted(t for t in part_starts if min_len < t < total - min_len)
    cuts = [0.0]
    t = 0.0
    # ritm "nafas oladi": bir necha tez kadrdan keyin uzunroq kadr
    phase = rng.random() * math.pi * 2
    k = 0
    while True:
        wave = 1.0 + 0.22 * math.sin(phase + k * rng.uniform(0.7, 1.3))
        want = rng.uniform(lo, hi) * wave
        nxt = t + want
        # oldinda majburiy kesim bo'lsa — unga tayanamiz
        hard_next = next((h for h in hard if h > t + 1e-6), None)
        if hard_next is not None and nxt >= hard_next - min_len:
            nxt = hard_next
        else:
            tol = min(1.2, want * 0.35)
            limit = (hard_next - min_len) if hard_next is not None else total - min_len
            cands = [m for m in markers if abs(m - nxt) <= tol and m - t >= min_len
                     and m <= limit]
            if cands:
                nxt = min(cands, key=lambda m: abs(m - nxt) + rng.uniform(0, 0.15))
        if total - nxt < min_len:
            break
        cuts.append(nxt)
        t = nxt
        k += 1
    cuts.append(total)
    # oxirgi kadr juda uzun bo'lib qolsa — bo'lib yuboramiz
    if len(cuts) >= 2 and cuts[-1] - cuts[-2] > hi * 1.6:
        cuts.insert(-1, (cuts[-1] + cuts[-2]) / 2)
    return cuts


# ---------------------------------------------------------------------------
# Kliplarni kadrlarga taqsimlash
# ---------------------------------------------------------------------------
def assign_clips(rng, cuts, n_clips, part_starts, mode):
    """
    mode = "match" — har bir ovoz o'z klipini ko'rsatadi (1-video -> 1-ovoz).
                     Uzun ovozda boshqa klipdan 1 ta "B-roll" kadr qo'shilishi mumkin.
    mode = "mix"   — barcha kliplar aralash, teng ishlatiladi, ketma-ket takrorlanmaydi.
    """
    n = len(cuts) - 1
    mids = [(cuts[i] + cuts[i + 1]) / 2 for i in range(n)]
    out = []
    if mode == "match":
        bounds = list(part_starts) + [float("inf")]
        for i, m in enumerate(mids):
            p = max(j for j in range(len(part_starts)) if bounds[j] <= m + 1e-6)
            out.append(min(p, n_clips - 1))
        # bir xil klip 3 martadan ko'p ketma-ket kelsa — qo'shnisidan B-roll
        run = 1
        for i in range(1, n):
            run = run + 1 if out[i] == out[i - 1] else 1
            if run >= 4 and n_clips > 2 and rng.random() < 0.6:
                c = out[i]
                alt = [x for x in (c - 1, c + 1) if 0 <= x < n_clips]
                if alt and (i + 1 >= n or out[i + 1] == c):
                    out[i] = rng.choice(alt)
                    run = 1
        return out
    # aralash: har "aylana"da kliplar tasodifiy tartibda
    pool = []
    while len(out) < n:
        if not pool:
            pool = list(range(n_clips))
            rng.shuffle(pool)
            if out and n_clips > 1 and pool[0] == out[-1]:
                pool[0], pool[-1] = pool[-1], pool[0]
        c = pool.pop(0)
        if out and c == out[-1] and pool:
            pool.append(c)
            c = pool.pop(0)
        out.append(c)
    return out


# ---------------------------------------------------------------------------
# Kamera harakati
# ---------------------------------------------------------------------------
def make_motion(rng, kind, strength):
    s = strength
    cx = rng.uniform(0.35, 0.65)
    cy = rng.uniform(0.32, 0.6)
    if kind == "push_in":
        z0 = 1.0 + rng.uniform(0.0, 0.04)
        z1 = z0 + rng.uniform(0.08, 0.16) * s
        return dict(z0=z0, z1=z1, cx0=cx, cx1=cx, cy0=cy, cy1=cy)
    if kind == "pull_out":
        z1 = 1.0 + rng.uniform(0.0, 0.04)
        z0 = z1 + rng.uniform(0.1, 0.18) * s
        return dict(z0=z0, z1=z1, cx0=cx, cx1=cx, cy0=cy, cy1=cy)
    if kind == "pan":
        z = 1.18 + rng.uniform(0.0, 0.14) * s
        a, b = sorted([rng.uniform(0.1, 0.3), rng.uniform(0.7, 0.9)])
        if rng.random() < 0.5:
            a, b = b, a
        k = min(1.0, 0.55 * s)
        a, b = 0.5 + (a - 0.5) * k * 1.6, 0.5 + (b - 0.5) * k * 1.6
        return dict(z0=z, z1=z, cx0=a, cx1=b, cy0=cy, cy1=cy)
    if kind == "tilt":
        z = 1.18 + rng.uniform(0.0, 0.12) * s
        a, b = 0.25, 0.72
        if rng.random() < 0.5:
            a, b = b, a
        return dict(z0=z, z1=z, cx0=cx, cx1=cx, cy0=a, cy1=b)
    if kind == "drift":
        z0 = 1.1 + rng.uniform(0, 0.06)
        z1 = z0 + rng.uniform(0.04, 0.1) * s
        d = 0.18 * s
        return dict(z0=z0, z1=z1, cx0=cx - d / 2, cx1=cx + d / 2,
                    cy0=cy + d / 3, cy1=cy - d / 3)
    # detail — yaqin plan, deyarli statik
    z = rng.uniform(1.45, 1.9)
    return dict(z0=z, z1=z + rng.uniform(0.0, 0.08) * s, cx0=cx, cx1=cx + rng.uniform(-0.06, 0.06),
                cy0=cy, cy1=cy)


# ---------------------------------------------------------------------------
# To'liq montaj rejasi
# ---------------------------------------------------------------------------
def plan_edit(seed, total, clip_infos, part_starts, markers, aspect,
              pack="auto", look="auto", transitions="auto", link="auto",
              pace=1.0, punch=True, sfx=True):
    """
    Qaytaradi: dict(pack, look, segments=[...], ...). Har bir segment:
      clip, start, dur (ko'rinadigan), tail (keyingi bilan o'tish uchun qo'shimcha),
      src (manbadan qayerdan), speed, reverse, freeze, motion, punch,
      trans (keyingisiga o'tish turi), grade (kichik rang farqi)
    """
    rng = random.Random(seed)
    n_clips = len(clip_infos)
    pack_id = choose_pack(rng, pack, aspect)
    P = PACKS[pack_id]
    look_id = choose_look(rng, look, pack_id)

    if link == "auto":
        link = "match" if n_clips == len(part_starts) and n_clips >= 2 else "mix"
    cuts = build_cuts(rng, total, P, part_starts, markers, pace)
    clips = assign_clips(rng, cuts, n_clips, part_starts, link)
    n = len(cuts) - 1

    # o'tishlar
    trans_scale = TRANSITION_LEVELS.get(transitions)
    part_set = {round(t, 3) for t in part_starts[1:]}
    trans = []
    prev_fancy = False
    for i in range(n - 1):
        at = cuts[i + 1]
        is_part = round(at, 3) in part_set
        table = dict(P["part_trans"] if is_part else P["trans"])
        if trans_scale is not None:
            if trans_scale == 0:
                table = {"cut": 1.0}
            else:
                cut_w = table.get("cut", 0)
                table = {k: (w if k == "cut" else w * trans_scale) for k, w in table.items()}
                if trans_scale > 1 and not is_part:
                    table["cut"] = cut_w / trans_scale
                if "cut" not in table:
                    table["cut"] = 0.2 / max(trans_scale, 0.1)
        t = weighted(rng, table)
        if prev_fancy and t != "cut" and not is_part and rng.random() < 0.75:
            t = "cut"                               # ikki effekt ketma-ket — ortiqcha
        lo, hi = TRANSITIONS[t]["dur"]
        d = rng.uniform(lo, hi) if hi > 0 else 0.0
        # o'tish qisqa kadrdan uzun bo'lmasin
        shortest = min(cuts[i + 1] - cuts[i], cuts[i + 2] - cuts[i + 1])
        d = min(d, shortest * 0.4)
        if d < 0.12:
            t, d = "cut", 0.0
        trans.append((t, d))
        prev_fancy = t != "cut"
    trans.append(("cut", 0.0))

    # har bir klipdan manbaning turli joylari olinsin
    uses = {}
    for c in clips:
        uses[c] = uses.get(c, 0) + 1
    used_idx = {c: 0 for c in uses}
    zone_order = {}
    for c, k in uses.items():
        z = list(range(k))
        rng.shuffle(z)
        zone_order[c] = z

    segs = []
    last_motion = None
    for i in range(n):
        c = clips[i]
        info = clip_infos[c]
        src_dur = max(info.get("duration", 4.0), 0.5)
        dur = cuts[i + 1] - cuts[i]
        t_kind, t_dur = trans[i]
        need_vis = dur + t_dur

        freeze = rng.random() < P["freeze"] and dur < 4.5
        speed = 1.0
        if not freeze and rng.random() < P["slowmo"]:
            speed = rng.choice([0.5, 0.6, 0.7, 0.8])
        # material yetmasa — sekinlashtirish majburiy
        if not freeze and need_vis * speed > src_dur - 0.1:
            speed = max(0.35, (src_dur - 0.15) / need_vis)
        src_len = min(src_dur, need_vis * speed + 0.25)
        reverse = (not freeze and rng.random() < P["reverse"] and src_len <= 4.5)

        k = uses[c]
        zone = zone_order[c][used_idx[c] % len(zone_order[c])]
        used_idx[c] += 1
        free = max(0.0, src_dur - src_len)
        if k > 1:
            centre = (zone + 0.5) / k
            src = free * min(1.0, max(0.0, centre + rng.uniform(-0.5, 0.5) / k))
        else:
            src = free * rng.uniform(0.0, 1.0)

        kinds = [m for m in MOTIONS if m != last_motion]
        if freeze:
            kinds = ["push_in", "drift", "detail"]
        kind = rng.choice(kinds)
        last_motion = kind
        motion = make_motion(rng, kind, P["motion"])
        motion["kind"] = kind

        punch_amt = 0.0
        if punch and i > 0 and (rng.random() < P["punch"]
                                or (P["punch"] > 0 and round(cuts[i], 3) in part_set)):
            punch_amt = rng.uniform(0.06, 0.12)

        segs.append(dict(
            index=i, clip=c, start=cuts[i], dur=dur, tail=t_dur,
            src=src, src_len=src_len, speed=speed, reverse=reverse, freeze=freeze,
            motion=motion, punch=punch_amt, trans=t_kind,
            grade=dict(temp=rng.uniform(-120, 120), sat=rng.uniform(0.97, 1.04),
                       con=rng.uniform(0.98, 1.03)),
        ))

    # ovoz effektlari
    sfx_events = []
    if sfx:
        for s in segs[:-1]:
            name = TRANSITIONS[s["trans"]]["sfx"]
            if name:
                sfx_events.append((name, max(0.0, s["start"] + s["dur"] - 0.12), 0.55))
        for s in segs:
            if s["punch"] > 0:
                sfx_events.append(("impact", max(0.0, s["start"] - 0.02), 0.35))

    letterbox = aspect == "wide" and rng.random() < P["letterbox"]
    return dict(seed=seed, pack=pack_id, pack_label=P["label"], look=look_id,
                look_label=LOOKS[look_id]["label"], grain=P["grain"], link=link,
                letterbox=letterbox, segments=segs, sfx=sfx_events,
                sub_templates=P["sub_templates"])


def describe(plan):
    n = len(plan["segments"])
    fancy = sum(1 for s in plan["segments"] if s["trans"] != "cut")
    slow = sum(1 for s in plan["segments"] if s["speed"] < 0.95)
    avg = sum(s["dur"] for s in plan["segments"]) / max(n, 1)
    return (f"style: {plan['pack_label']}, look: {plan['look_label']}, "
            f"{n} shots (avg {avg:.1f}s), {fancy} transition effects, "
            f"{slow} slow-motion, seed {plan['seed']}")
