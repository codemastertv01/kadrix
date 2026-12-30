#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
subtitles.py — matnni ovozga moslash va animatsiyali subtitrlar.

Uch vazifa:
  1. MOSLASH (alignment): har bir so'z qachon aytilishini aniqlash.
     Matn berilgan bo'lsa — ovozdagi nutq bo'laklari (pauzalar orasidagi
     qismlar) topiladi va gaplar ularga biriktiriladi. TTS (sun'iy ovoz)
     tekis tezlikda gapirgani uchun bu usul juda aniq ishlaydi.
     Matn berilmasa — ixtiyoriy faster-whisper orqali tanib olinadi.

  2. KO'RINISH: so'zlarni ekranga chiqadigan bo'laklarga (cue) bo'lish,
     qatorlarga ajratish va ASS fayl yozish. Uslub to'liq sozlanadi:
     shrift, o'lcham, ranglar, kontur, soya, fon, joylashuv, kirish
     animatsiyasi va so'z effekti (karaoke, quti, sakrash, oqim ...).
     Qo'shimcha qatlamlar: kirish sarlavhasi (hook), CTA, progress bar.

  3. YOUTUBE: SRT subtitr trek va boblar (chapters) ro'yxati.

Matnda *so'z* — yulduzcha bilan belgilangan so'z urg'u rangida chiqadi.
"""

import difflib
import random
import re
import subprocess

import fontmetrics as FM

# ---------------------------------------------------------------------------
# Shablonlar
# ---------------------------------------------------------------------------
# cpl — "qatorda nechta harf" maqsadi. Shrift o'lchami shundan va kadr
# kengligidan avtomatik hisoblanadi (size — qo'shimcha ko'paytiruvchi).
#   tall = 9:16,  wide = 16:9,  box = 1:1 va 4:5
#
# entrance — cue paydo bo'lishi: fade | pop | zoom | slide | none
# word_fx  — so'z effekti: highlight | reveal | box | bounce | sweep | none
# outline / shadow — em ulushida (shrift o'lchamiga nisbatan)
_BASE = dict(
    font="Montserrat ExtraBold", size=1.0, upper=False, entrance="fade",
    word_fx="highlight", text_color="#FFFFFF", hl_color=None, hl_text_color="#111111",
    outline_color="#000000", outline=0.10, shadow=0.045, shadow_color="#000000",
    box=False, box_color="#000000", box_alpha=0.72, glow=False, glow_color=None,
    position="bottom", offset=0.0, max_words=7, lines=2, rotate=False,
    emph_numbers=True, max_dur=3.4, cpl=dict(tall=17, wide=32, box=21),
)

TEMPLATES = {
    "karaoke": dict(label="Karaoke", desc="Current word in color"),
    "hormozi": dict(label="Hormozi", desc="Big, 1-3 words, pops in",
                    font="Montserrat Black", upper=True, entrance="pop", max_words=3,
                    lines=1, outline=0.13, shadow=0.05, max_dur=1.6,
                    cpl=dict(tall=11, wide=17, box=12)),
    "beast": dict(label="MrBeast", desc="Huge, tilted, bouncy",
                  font="Luckiest Guy Regular", upper=True, entrance="pop", word_fx="bounce",
                  max_words=2, lines=1, outline=0.16, shadow=0.08, rotate=True, max_dur=1.4,
                  cpl=dict(tall=10, wide=16, box=11)),
    "boxed": dict(label="Box (CapCut)", desc="Current word in a colored box",
                  font="Poppins Bold", word_fx="box", outline=0.0, shadow=0.03,
                  max_words=6, cpl=dict(tall=18, wide=34, box=22)),
    "bounce": dict(label="Bounce", desc="Words grow one after another",
                   font="Kanit ExtraBold", upper=True, entrance="zoom", word_fx="bounce",
                   max_words=4, outline=0.12, shadow=0.05, max_dur=2.2,
                   cpl=dict(tall=13, wide=22, box=15)),
    "reveal": dict(label="Reveal", desc="Words appear one by one",
                   word_fx="reveal", max_words=8, max_dur=3.6,
                   cpl=dict(tall=18, wide=34, box=22)),
    "sweep": dict(label="Karaoke sweep", desc="Color flows across the words",
                  font="Kanit ExtraBold", word_fx="sweep", outline=0.09,
                  cpl=dict(tall=18, wide=34, box=22)),
    "slide": dict(label="Rise", desc="Floats up from below, thin font",
                  font="Bebas Neue Regular", upper=True, entrance="slide", max_words=4,
                  lines=1, outline=0.08, shadow=0.06, max_dur=2.2,
                  cpl=dict(tall=12, wide=20, box=14)),
    "neon": dict(label="Neon", desc="Glowing outline",
                 font="Righteous", glow=True, glow_color="#27D3FF", outline=0.06,
                 shadow=0.0, max_words=5,
                 cpl=dict(tall=16, wide=30, box=20)),
    "comic": dict(label="Comic", desc="Playful, tilted, bold",
                  font="Bangers Regular", upper=True, entrance="pop", rotate=True,
                  outline=0.12, shadow=0.07, max_words=3, lines=1, max_dur=1.8,
                  cpl=dict(tall=12, wide=20, box=14)),
    "classic": dict(label="Classic", desc="Background box, clean (YouTube / Netflix)",
                    font="Montserrat SemiBold", word_fx="none", box=True, outline=0.0,
                    shadow=0.0, max_words=12, max_dur=4.2,
                    cpl=dict(tall=26, wide=46, box=32)),
    "elegant": dict(label="Elegant", desc="Serif font, soft shadow — documentary",
                    font="DM Serif Display Regular", word_fx="none", outline=0.02,
                    shadow=0.07, max_words=8, max_dur=3.8,
                    cpl=dict(tall=22, wide=40, box=26)),
    "minimal": dict(label="Minimal", desc="Small, clean, unobtrusive",
                    font="Poppins SemiBold", word_fx="none", outline=0.06, shadow=0.03,
                    max_words=8, max_dur=3.8, cpl=dict(tall=24, wide=42, box=28)),
    "pop": dict(label="Pop", desc="1-3 words, big (classic pop)",
                font="Montserrat Black", upper=True, entrance="pop", max_words=3, lines=1,
                outline=0.13, shadow=0.05, max_dur=1.6, cpl=dict(tall=11, wide=17, box=12)),
}
TEMPLATE_ORDER = ["karaoke", "hormozi", "beast", "boxed", "bounce", "reveal", "sweep",
                  "slide", "neon", "comic", "classic", "elegant", "minimal", "pop"]
# eski nomlar bilan moslik (montaj.py --subs karaoke/pop/reveal/classic)
PRESETS = {k: dict(label=f"{v['label']} — {v['desc']}") for k, v in TEMPLATES.items()}

ENTRANCES = {"fade": "Fade", "pop": "Pop", "zoom": "Zoom out", "slide": "Slide up",
             "none": "None"}
WORD_FX = {"highlight": "Highlight current word", "reveal": "Reveal one by one",
           "box": "Colored box", "bounce": "Bounce", "sweep": "Color sweep",
           "none": "No effect"}

SPEC_KEYS = set(_BASE) - {"cpl", "max_dur"}


def resolve_spec(template="karaoke", overrides=None, accent="#FFD400", rng=None):
    """Shablon + foydalanuvchi o'zgartirishlari -> to'liq uslub."""
    if template in ("auto", "random", None) or template not in TEMPLATES:
        template = (rng or random).choice(TEMPLATE_ORDER[:11]) if template in (
            "auto", "random", None) else "karaoke"
    spec = dict(_BASE)
    spec.update({k: v for k, v in TEMPLATES[template].items() if k not in ("label", "desc")})
    for k, v in (overrides or {}).items():
        if k in SPEC_KEYS and v is not None and v != "":
            spec[k] = v
    spec["template"] = template
    spec["hl_color"] = spec.get("hl_color") or accent
    spec["glow_color"] = spec.get("glow_color") or spec["hl_color"]
    spec["size"] = min(2.2, max(0.4, float(spec["size"])))
    spec["offset"] = min(0.4, max(-0.4, float(spec["offset"])))
    spec["max_words"] = int(min(14, max(1, int(spec["max_words"]))))
    spec["lines"] = 1 if int(spec["lines"]) <= 1 else 2
    spec["outline"] = min(0.3, max(0.0, float(spec["outline"])))
    spec["shadow"] = min(0.2, max(0.0, float(spec["shadow"])))
    spec["box_alpha"] = min(1.0, max(0.0, float(spec["box_alpha"])))
    if spec["entrance"] not in ENTRANCES:
        spec["entrance"] = "fade"
    if spec["word_fx"] not in WORD_FX:
        spec["word_fx"] = "highlight"
    if spec["position"] not in ("bottom", "middle", "top"):
        spec["position"] = "bottom"
    return spec


# O'rtacha harf kengligini hisoblash uchun odatiy matn
_SAMPLE = ("Bugun sizga qumning qanday paydo boʻlishi haqida gapirib beraman, "
           "bu jarayon million yillar davom etadi")

# Moslash jarimalari (sun'iy nutqda sinov orqali tanlangan)
PEN_SOFT = 0.03      # pauza vergul/nuqtali verguldan keyin
PEN_NONE = 0.70      # pauza tinish belgisi yo'q joyda (nafas olish)

SENTENCE_END = re.compile(r"[.!?…]+[\"'»”)*]*$")
SOFT_BREAK = re.compile(r"[,;:—–]+[\"'»”)*]*$")

# O'zbekcha tipografiya (o' -> oʻ). Ingliz matnida (dog's) buzmaslik uchun
# faqat matn o'zbekcha ko'rinsa yoqiladi — set_language() bilan.
UZBEK = True
_UZ_HINT = re.compile(r"\b(va|bu|bilan|uchun|ham|emas|qanday|lekin|ekan|esa|edi|"
                      r"haqida|bo['ʻ‘’]l\w*|o['ʻ‘’]z\w*|qil\w*|kerak|yoki|biz|siz)\b",
                      re.IGNORECASE)


def looks_uzbek(text):
    if not text:
        return False
    hits = len(_UZ_HINT.findall(text)) + len(re.findall(r"\b\w*[oOgG]['ʻ‘’]\w", text))
    return hits >= 2


def set_language(texts, mode="auto"):
    global UZBEK
    if mode in ("uz", "other"):
        UZBEK = mode == "uz"
    else:
        UZBEK = looks_uzbek(" ".join(t for t in texts if t))
    return UZBEK


# ---------------------------------------------------------------------------
# Matnni tayyorlash
# ---------------------------------------------------------------------------
def normalize_text(text):
    """
    O'zbek tipografiyasi: o' g' -> oʻ gʻ, so'z ichidagi ' -> ʼ (tutuq belgisi).
    Ortiqcha bo'shliqlar tozalanadi.
    """
    if not text:
        return ""
    t = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    if UZBEK:
        t = re.sub(r"([oOgG])['`‘’ʼʻ]", r"\1ʻ", t)
        t = re.sub(r"(?<=\w)['`’](?=\w)", "ʼ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def split_words(text):
    return [w for w in normalize_text(text).split(" ") if w]


def clean_word(w):
    """*urg'u* belgilarini olib tashlash (SRT, boblar uchun)."""
    return w.replace("*", "")


def clean_text(text):
    return re.sub(r"\*+", "", text or "")


def is_emph(w):
    return "*" in w


def auto_emphasis(words, every=6):
    """
    Kalit so'zlarni avtomatik ajratish (qo'lda *so'z* yozmasdan):
    har ~6 so'zdan eng "og'ir"i — uzun so'z yoki gap o'rtasidagi bosh harfli
    nom (joy, odam). Raqamlar baribir alohida ajratiladi.
    """
    out = list(words)
    if not out or any(is_emph(w) for w, _, _ in out):
        return out                       # foydalanuvchi o'zi belgilagan — tegmaymiz

    def score(i):
        w = out[i][0]
        core = _letters(w)
        if len(core) < 5 or any(ch.isdigit() for ch in w):
            return 0
        sc = len(core)
        prev_end = i == 0 or SENTENCE_END.search(out[i - 1][0])
        if core[:1].isupper() and not prev_end:
            sc += 6
        return sc
    for a in range(0, len(out), every):
        idx = max(range(a, min(a + every, len(out))), key=score)
        if score(idx) >= 8:
            w, s, e = out[idx]
            m = re.match(r"^(\W*)(.*?)(\W*)$", w)
            out[idx] = (f"{m.group(1)}*{m.group(2)}*{m.group(3)}", s, e)
    return out


def _letters(word):
    return re.sub(r"[^\w]", "", word, flags=re.UNICODE)


def word_weight(word):
    """So'zning taxminiy aytilish vaqti — harflar soniga mutanosib."""
    n = len(_letters(word))
    if any(ch.isdigit() for ch in word):
        n *= 2.2          # raqamlar so'z bilan o'qiladi: "25" -> "yigirma besh"
    return max(n, 1) + 1.2


def font_safe(text, font):
    """Shriftda yo'q belgilarni o'xshashiga almashtirish (ʻ -> ‘ -> ')."""
    f = FM.get(font)
    subs = {"ʻ": "‘'", "ʼ": "’'", "‘": "'", "’": "'", "“": '"', "”": '"', "—": "-",
            "–": "-", "…": "."}
    out = []
    for ch in text:
        if ch in subs and not f.has(ch):
            ch = next((c for c in subs[ch] if f.has(c)), subs[ch][-1])
        out.append(ch)
    return "".join(out)


# ---------------------------------------------------------------------------
# Ovozdagi nutq bo'laklari
# ---------------------------------------------------------------------------
def speech_regions(path, duration, noise_db=-35, min_silence=0.16):
    """Pauzalar orasidagi nutq bo'laklari: [(boshlanish, tugash), ...]"""
    import ffbin
    res = subprocess.run(
        ffbin.ffmpeg() + ["-hide_banner", "-nostats", "-i", path,
                          "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
                          "-f", "null", "-"],
        capture_output=True, text=True)
    starts = [float(x) for x in re.findall(r"silence_start: (-?[0-9.]+)", res.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", res.stderr)]
    silences = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else duration
        silences.append((max(0.0, s), min(duration, e)))

    regions, cur = [], 0.0
    for s, e in silences:
        if s - cur > 0.06:
            regions.append((cur, s))
        cur = max(cur, e)
    if duration - cur > 0.06:
        regions.append((cur, duration))
    if not regions:
        regions = [(0.0, duration)]
    return regions


# ---------------------------------------------------------------------------
# Moslash: matn + nutq bo'laklari -> so'z vaqtlari
# ---------------------------------------------------------------------------
def _merge_regions(regions, max_count=None, min_len=0.12):
    """Juda qisqa nutq bo'laklarini (shovqin, undosh tovush) qo'shnisiga qo'shadi."""
    regs = [list(r) for r in regions]

    def merge_at(i):                      # i va i+1 ni birlashtirish
        regs[i][1] = regs[i + 1][1]
        del regs[i + 1]

    changed = True
    while changed and len(regs) > 1:
        changed = False
        for i, (s, e) in enumerate(regs):
            if e - s < min_len:
                if i == 0:
                    merge_at(0)
                elif i == len(regs) - 1:
                    merge_at(i - 1)
                else:
                    gl = s - regs[i - 1][1]
                    gr = regs[i + 1][0] - e
                    merge_at(i - 1 if gl <= gr else i)
                changed = True
                break
    while max_count and len(regs) > max_count:
        gaps = [regs[i + 1][0] - regs[i][1] for i in range(len(regs) - 1)]
        merge_at(gaps.index(min(gaps)))
    return [tuple(r) for r in regs]


def align_words(words, regions):
    """
    So'zlarga vaqt belgilaydi. Qaytaradi: [(so'z, boshlanish, tugash), ...]

    Asosiy kuzatuv: sun'iy ovozda (TTS) har bir pauza albatta ikki so'z
    orasiga tushadi va nutq tezligi deyarli doimiy. Demak masala — so'zlar
    ketma-ketligini nutq bo'laklariga shunday bo'lishki, har bir bo'lakdagi
    so'zlarning "og'irligi" shu bo'lak uzunligiga mos kelsin.

    Bu dinamik dasturlash bilan ANIQ yechiladi. Qo'shimcha qoida: pauza
    tinish belgisidan keyin tushishi ehtimoli yuqori (kichik jarima),
    gap o'rtasida tushishi mumkin, lekin kamroq (kattaroq jarima).
    """
    if not words:
        return []
    N = len(words)
    regions = _merge_regions(regions, max_count=N)
    R = len(regions)

    wts = [word_weight(w) for w in words]
    pre = [0.0]
    for x in wts:
        pre.append(pre[-1] + x)
    durs = [e - s for s, e in regions]
    S = sum(durs)
    rate = S / pre[-1]                    # soniya / og'irlik birligi

    def boundary_penalty(j):              # j-so'zdan keyin pauza bo'lsa
        w = words[j - 1]
        if SENTENCE_END.search(w):
            return 0.0
        if SOFT_BREAK.search(w):
            return PEN_SOFT
        return PEN_NONE

    INF = float("inf")
    dp = [[INF] * (N + 1) for _ in range(R + 1)]
    back = [[0] * (N + 1) for _ in range(R + 1)]
    dp[0][0] = 0.0
    for r in range(1, R + 1):
        d = durs[r - 1]
        norm = max(d, 0.35)
        j_lo, j_hi = r, N - (R - r)
        for j in range(j_lo, j_hi + 1):
            best, bi = INF, 0
            for i in range(r - 1, j):
                prev = dp[r - 1][i]
                if prev == INF:
                    continue
                err = d - rate * (pre[j] - pre[i])
                c = prev + err * err / norm
                if r < R:
                    c += boundary_penalty(j)
                if c < best:
                    best, bi = c, i
            dp[r][j] = best
            back[r][j] = bi

    # orqaga yurib guruhlarni tiklash
    cuts, j = [N], N
    for r in range(R, 0, -1):
        j = back[r][j]
        cuts.append(j)
    cuts.reverse()                         # [0, g1, g2, ..., N]

    timed = []
    for r in range(R):
        i0, i1 = cuts[r], cuts[r + 1]
        s, e = regions[r]
        tw = pre[i1] - pre[i0]
        t = s
        for k in range(i0, i1):
            dt = (e - s) * wts[k] / tw
            timed.append((words[k], t, t + dt))
            t += dt
    return timed


# ---------------------------------------------------------------------------
# Ixtiyoriy: faster-whisper
# ---------------------------------------------------------------------------
def whisper_words(path, model_size="small", language="uz"):
    """
    Matn berilmagan bo'lsa ishlatiladi. faster-whisper o'rnatilmagan bo'lsa
    None qaytaradi. O'rnatish:  pip install faster-whisper
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    model = WhisperModel(model_size, device="auto", compute_type="default")
    segments, _ = model.transcribe(path, language=language or None,
                                   word_timestamps=True, vad_filter=True)
    out = []
    for seg in segments:
        for w in (seg.words or []):
            txt = normalize_text(w.word)
            if txt:
                out.append((txt, float(w.start), float(w.end)))
    return out


def refine_with_whisper(aligned, heard):
    """
    Ma'lum matn + whisper vaqtlari: so'zlar matndan, vaqt whisper'dan.
    Mos kelmagan so'zlar qo'shnilari orasida taqsimlanadi.
    """
    if not heard:
        return aligned
    norm = lambda w: _letters(w).lower()
    a = [norm(w) for w, _, _ in aligned]
    b = [norm(w) for w, _, _ in heard]
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    anchor = {}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                if tag == "equal" or difflib.SequenceMatcher(
                        a=a[i1 + k], b=b[j1 + k]).ratio() >= 0.6:
                    anchor[i1 + k] = (heard[j1 + k][1], heard[j1 + k][2])
    if len(anchor) < max(3, len(aligned) // 5):
        return aligned                           # ishonchsiz — tegmaymiz
    out = list(aligned)
    for i, (s, e) in anchor.items():
        out[i] = (out[i][0], s, e)
    # anker bo'lmaganlarini oraliqqa joylash
    idx = sorted(anchor)
    for n in range(len(idx) - 1):
        i0, i1 = idx[n], idx[n + 1]
        if i1 - i0 > 1:
            t0, t1 = out[i0][2], out[i1][1]
            ws = [word_weight(out[k][0]) for k in range(i0 + 1, i1)]
            tw, t = sum(ws), t0
            for k, wgt in zip(range(i0 + 1, i1), ws):
                dt = max(t1 - t0, 0.05) * wgt / tw
                out[k] = (out[k][0], t, t + dt)
                t += dt
    return out


# ---------------------------------------------------------------------------
# Ko'rinish: bo'laklar (cue) va qatorlar
# ---------------------------------------------------------------------------
def _aspect(W, H):
    if W > H:
        return "wide"
    if H / W > 1.5:
        return "tall"
    return "box"


aspect_class = _aspect

# Platformalarning xavfsiz zonalari (ilova tugmalari, sarlavha, tavsif ostida
# qolmasligi uchun). Kasr — kadr balandligi/kengligiga nisbatan.
DEFAULT_SAFE = {
    "wide": dict(bottom=0.085, top=0.08, side=0.12),
    "tall": dict(bottom=0.27, top=0.13, side=0.08),
    "box": dict(bottom=0.11, top=0.09, side=0.08),
}


def build_cues(words, measure, max_width, max_words, max_dur, lines):
    """
    So'zlarni ekranga chiqadigan bo'laklarga guruhlaydi.
    measure(text) -> kenglik; max_width — bitta qatorning chegarasi.
    """
    cues, cur = [], []
    limit = max_width * lines * (0.92 if lines > 1 else 1.0)

    def width(ws):
        return measure(" ".join(w for w, _, _ in ws))

    for w in words:
        if cur:
            gap = w[1] - cur[-1][2]
            if (width(cur + [w]) > limit or w[2] - cur[0][1] > max_dur
                    or len(cur) >= max_words or gap > 0.55):
                cues.append(cur)
                cur = []
        cur.append(w)
        if SENTENCE_END.search(w[0]):
            cues.append(cur)
            cur = []
        elif SOFT_BREAK.search(w[0]) and width(cur) > limit * 0.45:
            cues.append(cur)
            cur = []
    if cur:
        cues.append(cur)

    # yolg'iz qolgan bitta qisqa so'zni oldingisiga qo'shish
    merged = []
    for c in cues:
        if (merged and len(c) == 1 and len(c[0][0]) <= 4
                and width(merged[-1] + c) <= limit
                and len(merged[-1]) < max_words
                and c[0][1] - merged[-1][-1][2] < 0.3):
            merged[-1] = merged[-1] + c
        else:
            merged.append(c)
    return merged


def split_lines(tokens, measure, max_width, lines):
    """Ikki qatorga bo'lish nuqtasi (qatorlar iloji boricha teng, yuqorisi qisqaroq)."""
    if lines < 2 or len(tokens) < 2 or measure(" ".join(tokens)) <= max_width:
        return None
    best, best_score = None, float("inf")
    for i in range(1, len(tokens)):
        a = measure(" ".join(tokens[:i]))
        b = measure(" ".join(tokens[i:]))
        score = max(a, b) + (0.04 * max_width if a > b else 0)
        if score < best_score:
            best, best_score = i, score
    return best


# ---------------------------------------------------------------------------
# ASS yordamchilari
# ---------------------------------------------------------------------------
def ass_color(hex_rgb, alpha=0):
    """'#RRGGBB' -> ASS '&HAABBGGRR'"""
    h = hex_rgb.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def ass_inline_color(hex_rgb):
    h = hex_rgb.lstrip("#")
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def ass_escape(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")")


def cs(t):
    """soniya -> sentisoniya (butun son)"""
    return max(0, int(round(t * 100)))


def fmt_cs(c):
    h, rem = divmod(c, 360000)
    m, rem = divmod(rem, 6000)
    s, cc = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cc:02d}"


def luminance(hex_rgb):
    h = hex_rgb.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _style_line(name, font, fs, primary, secondary, outline_c, back_c, border_style,
                outline, shadow, spacing=0):
    return (f"Style: {name},{font},{fs},{primary},{secondary},{outline_c},{back_c},"
            f"0,0,0,0,100,100,{spacing},0,{border_style},{outline},{shadow},5,0,0,0,1")


def _header(W, H, styles):
    return [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {W}",
        f"PlayResY: {H}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: TV.709",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        *styles,
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text",
    ]


def _font_size(font, cpl, usable, upper):
    sample = _SAMPLE.upper() if upper else _SAMPLE
    per_char = FM.text_width(sample, font, 1.0) / len(sample)
    return usable / (cpl * per_char)


def _anchor(W, H, position, offset, safe):
    """(\\an, x, y) — cue qayerda turadi."""
    x = W // 2
    if position == "top":
        return 8, x, int(H * safe["top"] - offset * H)
    if position == "middle":
        return 5, x, int(H * 0.5 - offset * H)
    return 2, x, int(H * (1 - safe["bottom"]) - offset * H)


# ---------------------------------------------------------------------------
# Asosiy: so'zlardan ASS
# ---------------------------------------------------------------------------
def write_ass(words, path, W, H, spec=None, safe=None, overlays=None, seed=0,
              preset=None, accent="#FFD400"):
    """
    So'z vaqtlaridan animatsiyali ASS fayl yozadi. Qaytaradi: cue soni.
      spec     — resolve_spec() natijasi (yoki None -> preset/karaoke)
      safe     — xavfsiz zona (DEFAULT_SAFE ko'rinishida)
      overlays — dict(hook=..., cta=..., progress=..., total=...)
    """
    if spec is None:
        spec = resolve_spec(preset or "karaoke", accent=accent)
    aspect = _aspect(W, H)
    safe = safe or DEFAULT_SAFE[aspect]
    rng = random.Random(seed)
    font = spec["font"]
    usable = W * (1 - 2 * safe["side"])

    fs = int(_font_size(font, spec["cpl"][aspect], usable, spec["upper"]) * spec["size"])
    fs = max(12, fs)
    em = fs * FM.scale_of(font)                  # ekrandagi haqiqiy em (px)

    def measure_at(size):
        return lambda t: FM.text_width(t, font, size)
    measure = measure_at(fs)

    an, ax, ay = _anchor(W, H, spec["position"], spec["offset"], safe)
    txt_c = ass_inline_color(spec["text_color"])
    hl_c = ass_inline_color(spec["hl_color"])
    hl_txt = ass_inline_color(spec["hl_text_color"])
    outline = int(round(em * spec["outline"]))
    shadow = int(round(em * spec["shadow"]))
    fx = spec["word_fx"]

    styles = []
    if spec["box"]:
        # the background box is drawn as a rounded shape (see _write_word_events),
        # exactly like the preview — not libass' square BorderStyle 3 box
        styles.append(_style_line("Main", font, fs, ass_color(spec["text_color"]),
                                  ass_color(spec["text_color"]),
                                  ass_color(spec["outline_color"]),
                                  ass_color(spec["shadow_color"], 0x60), 1, 0, 0))
    else:
        primary = spec["hl_color"] if fx == "sweep" else spec["text_color"]
        styles.append(_style_line("Main", font, fs, ass_color(primary),
                                  ass_color(spec["text_color"]),
                                  ass_color(spec["outline_color"]),
                                  ass_color(spec["shadow_color"], 0x60), 1,
                                  outline, shadow))

    out = []
    n_cues = 0
    if words:
        n_cues = _write_word_events(out, words, spec, measure, usable, fs, em,
                                    (an, ax, ay), txt_c, hl_c, hl_txt, rng)

    ov = overlays or {}
    if ov.get("hook"):
        _write_hook(out, styles, ov["hook"], W, H, safe, spec, aspect)
    if ov.get("cta"):
        _write_cta(out, styles, ov["cta"], W, H, safe, spec, aspect, ov.get("total", 0))
    if ov.get("elements"):
        import overlays as OV
        st, ev, _ = OV.render(ov["elements"], W, H, ov.get("total", 0), seed,
                              normalize_text, font_safe, accent=spec["hl_color"])
        styles += st
        out += ev
    if ov.get("progress"):
        _write_progress(out, styles, ov["progress"], W, H, ov.get("total", 0))

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(_header(W, H, styles) + out) + "\n")
    return n_cues


def _write_word_events(out, words, spec, measure, usable, fs, em, anchor, txt_c, hl_c,
                       hl_txt, rng):
    an, ax, ay = anchor
    font = spec["font"]
    fx, entrance = spec["word_fx"], spec["entrance"]
    upper = spec["upper"]

    def prep(w):
        w = font_safe(w, font)
        return w.upper() if upper else w

    words = [(prep(w), s, e) for w, s, e in words]
    bord_px = 0 if spec["box"] else int(round(em * spec["outline"]))
    shad_px = 0 if spec["box"] else int(round(em * spec["shadow"]))
    measure_clean = lambda t: measure(t.replace("*", ""))
    cues = build_cues(words, measure_clean, usable, spec["max_words"], spec["max_dur"],
                      spec["lines"])

    # cue vaqtlari — bir-birini qoplamaydi (aks holda libass ularni ustma-ust qo'yadi)
    times = []
    for i, c in enumerate(cues):
        start = cs(c[0][1] - 0.06)
        end = cs(c[-1][2] + 0.35)
        if i + 1 < len(cues):
            end = min(end, cs(cues[i + 1][0][1] - 0.06))
        if times and start < times[-1][1]:
            start = times[-1][1]
        times.append([start, max(end, start + 30)])
    for i in range(len(times) - 1):
        if times[i][1] > times[i + 1][0]:
            times[i][1] = times[i + 1][0]

    def accent_word(w):
        return is_emph(w) or (spec["emph_numbers"] and any(ch.isdigit() for ch in w))

    glow, glow_under = "", ""
    if spec["glow"]:
        gc = ass_inline_color(spec["glow_color"])
        # ustki qatlam — tiniq matn, ingichka rangli kontur;
        # pastki qatlam — faqat keng va xiralashgan kontur (yorug'lik)
        glow = f"\\3c{gc}\\bord{max(1, int(em * 0.035))}\\blur1"
        glow_under = (f"\\3c{gc}\\bord{max(3, int(em * 0.16))}\\blur{max(4, int(em * 0.22))}"
                      f"\\1a&HFF&\\4a&HFF&")

    for ci, (c, (c_start, c_end)) in enumerate(zip(cues, times)):
        if c_end <= c_start:
            continue
        raw = [ass_escape(w) for w, _, _ in c]
        emph = [accent_word(t) for t in raw]
        tokens = [t.replace("*", "") for t in raw]
        if spec["lines"] == 1 and len(tokens) <= 3:     # katta uslubda tinish ortiqcha
            tokens = [re.sub(r"[.,;:]+$", "", t) or t for t in tokens]
        brk = split_lines(tokens, measure, usable, spec["lines"])
        rows = [tokens[:brk], tokens[brk:]] if brk else [tokens]
        widest = max(measure(" ".join(r)) for r in rows)
        # sig'masa — shu cue uchun shriftni kichraytirish (hech qachon chetdan chiqmaydi)
        fs_cue = fs if widest <= usable else int(fs * usable / widest)
        head = f"\\fs{fs_cue}" if fs_cue != fs else ""
        rot = f"\\frz{rng.choice([-1, 1]) * rng.uniform(1.5, 3.5):.1f}" if spec["rotate"] else ""

        def join_tokens(render):
            parts = []
            for j, t in enumerate(tokens):
                if brk and j == brk:
                    parts.append("\\N")
                elif j:
                    parts.append(" ")
                parts.append(render(j, t))
            return "".join(parts)

        def entrance_tags():
            if entrance == "pop":
                return ("\\fscx80\\fscy80\\t(0,90,\\fscx112\\fscy112)"
                        "\\t(90,180,\\fscx100\\fscy100)", 0)
            if entrance == "zoom":
                return "\\fscx128\\fscy128\\t(0,170,\\fscx100\\fscy100)", 140
            if entrance == "slide":
                return "", 150
            if entrance == "fade":
                return "\\fscy90\\t(0,140,\\fscy100)", 110
            return "", 0

        # Layout = the preview's CSS block: rows of line-height 1.18 em, an optional
        # rounded background box (padding .12em .3em, radius .1em) around them.
        # Each row is its own event, placed so its baseline lands exactly where the
        # browser puts it (libass and CSS centre glyphs differently per font).
        ek = em * fs_cue / fs                      # em of this cue (px)
        n_rows = len(rows)
        pad_v, pad_h = (0.12 * ek, 0.3 * ek) if spec["box"] else (0.0, 0.0)
        block_h = n_rows * LINE_H * ek + 2 * pad_v
        block_top = {8: ay, 5: ay - block_h / 2}.get(an, ay - block_h)
        block_cy = block_top + block_h / 2
        base_css, base_ass = FM.css_baseline(font, LINE_H), FM.ass_baseline(font)
        org = f"\\org({ax},{int(round(block_cy))})" if rot else ""

        def line_top(i):
            return block_top + pad_v + i * LINE_H * ek

        def row_y(i, n):
            return line_top(i) + (base_css - base_ass) * ek

        def pos_tag(first, y=None, x=None):
            y = ay if y is None else int(round(y))
            x = ax if x is None else int(round(x))
            if first and entrance == "slide":
                dy = int(em * 0.45)
                return f"\\an5\\move({x},{y + dy},{x},{y},0,190)"
            return f"\\an5\\pos({x},{y})"

        def emit(layer, s, e, style, first, rest, body):
            rows_b = body.split("\\N")
            for i, rb in enumerate(rows_b):
                y = row_y(i, len(rows_b))
                out.append(f"Dialogue: {layer},{fmt_cs(s)},{fmt_cs(e)},{style},,0,0,0,,"
                           f"{{{pos_tag(first, y)}{org}{rest}}}{rb}")

        def shape(layer, s, e, first, rest, cx, cy, w, h, r, color, alpha):
            out.append(f"Dialogue: {layer},{fmt_cs(s)},{fmt_cs(e)},Main,,0,0,0,,"
                       f"{{{pos_tag(first, cy, cx)}{org}{rest}\\bord0\\shad0\\blur0.6"
                       f"\\1c{ass_inline_color(color)}\\1a&H{alpha:02X}&\\p1}}"
                       f"{_rounded_rect(w, h, r)}{{\\p0}}")

        row_tokens = [tokens[:brk], tokens[brk:]] if brk else [tokens]
        k_fs = fs_cue / fs

        def word_box(j):
            """(cx, cy, w, h) of the word-box behind token j (preview: span padding .12em)."""
            r = 1 if brk and j >= brk else 0
            row = row_tokens[r]
            idx = j - (brk if r else 0)
            row_w = measure(" ".join(row)) * k_fs
            x0 = ax - row_w / 2 + (measure(" ".join(row[:idx]) + " ") * k_fs if idx else 0)
            ww = measure(row[idx]) * k_fs
            return x0 + ww / 2, line_top(r) + LINE_H * ek / 2, ww + 0.24 * ek, LINE_H * ek

        box_a = int(round((1 - spec["box_alpha"]) * 255))
        box_w = widest * k_fs + 2 * pad_h

        def base_render(j, t, active=None):
            col = hl_c if (accent_word(raw[j]) or j == active) else txt_c
            return f"{{\\c{col}}}{t}"

        last_cue = ci == len(cues) - 1 or times[ci + 1][0] - c_end > 5
        fade_out = 120 if last_cue else 60

        # --- butun cue bitta hodisa: none / sweep
        if fx in ("none", "sweep"):
            ent, fin = entrance_tags()
            if fx == "sweep":
                # karaoke oqimi: har qator o'z hodisasi, ikkinchi qator birinchisi
                # tugaguncha kutadi (\\k bilan)
                lead = max(0, cs(c[0][1]) - c_start)
                prev = c_start + lead
                ks = []
                for j in range(len(tokens)):
                    nxt = cs(c[j + 1][1]) if j + 1 < len(c) else max(cs(c[j][2]), prev + 10)
                    ks.append(max(1, nxt - prev))
                    prev = nxt
                bounds = [0, brk, len(tokens)] if brk else [0, len(tokens)]
                row_bodies = []
                for r in range(len(bounds) - 1):
                    a, b = bounds[r], bounds[r + 1]
                    delay = lead + sum(ks[:a])
                    parts = [f"{{\\k{delay}}}"] if delay else []
                    for j in range(a, b):
                        col = f"\\1c{hl_c}\\2c{hl_c if emph[j] else txt_c}"
                        parts.append(f"{' ' if j > a else ''}{{\\kf{ks[j]}{col}}}{tokens[j]}")
                    row_bodies.append("".join(parts))
                body = "\\N".join(row_bodies)
            else:
                body = join_tokens(lambda j, t: base_render(j, t))
            rest = f"\\fad({fin},{fade_out}){ent}{head}{rot}"
            if spec["box"]:
                shape(3, c_start, c_end, True, f"\\fad({fin},{fade_out}){ent}{rot}",
                      ax, block_cy, box_w, block_h, 0.1 * ek, spec["box_color"], box_a)
            emit(6, c_start, c_end, "Main", True, rest + glow, body)
            if glow_under:
                emit(5, c_start, c_end, "Main", True, rest + glow_under, _strip_fill(body))
            continue

        # --- so'zma-so'z bo'laklar: har bir so'z aytilayotgan payt — alohida hodisa
        slices = []
        for k in range(len(c)):
            s = c_start if k == 0 else cs(c[k][1])
            e = c_end if k == len(c) - 1 else cs(c[k + 1][1])
            s, e = max(s, c_start), min(e, c_end)
            if slices and s < slices[-1][2]:
                s = slices[-1][2]
            if e > s:
                slices.append((k, s, e))

        if spec["box"] and slices:
            ent, fin = entrance_tags()
            shape(3, slices[0][1], slices[-1][2], True, f"\\fad({fin},{fade_out}){ent}{rot}",
                  ax, block_cy, box_w, block_h, 0.1 * ek, spec["box_color"], box_a)
        for n, (k, s, e) in enumerate(slices):
            first, last = n == 0, n == len(slices) - 1
            if fx == "reveal":
                def render(j, t, k=k, n=n):
                    if j < k:
                        col = hl_c if accent_word(raw[j]) else txt_c
                        return f"{{\\c{col}\\alpha&H00&}}{t}"
                    if j == k:
                        anim = ("\\alpha&HFF&\\fscy60\\t(0,150,\\alpha&H00&\\fscy100)"
                                if n else "")
                        return f"{{\\c{hl_c}{anim}}}{t}"
                    return f"{{\\alpha&HFF&}}{t}"
            elif fx == "bounce":
                def render(j, t, k=k):
                    if j == k:
                        return (f"{{\\c{hl_c}\\fscx122\\fscy122"
                                f"\\t(0,130,\\fscx110\\fscy110)}}{t}{{\\fscx100\\fscy100}}")
                    return base_render(j, t)
            elif fx == "box":
                def render(j, t, k=k):
                    if j == k:                         # preview: no stroke/shadow in the box
                        return (f"{{\\c{hl_txt}\\bord0\\shad0}}{t}"
                                f"{{\\bord{bord_px}\\shad{shad_px}}}")
                    return base_render(j, t)
            else:                                      # highlight
                def render(j, t, k=k):
                    return base_render(j, t, active=k)

            ent, fin = entrance_tags() if first else ("", 0)
            fout = fade_out if last else 0
            fad = f"\\fad({fin},{fout})" if (fin or fout) else ""
            rest = f"{fad}{ent}{head}{rot}"
            body = join_tokens(render)
            emit(6, s, e, "Main", first, rest + glow, body)
            if glow_under:
                emit(5, s, e, "Main", first, rest + glow_under, _strip_fill(body))
            if fx == "box":
                # under the text: a rounded box behind the current word
                cx, cy, bw, bh = word_box(k)
                shape(4, s, e, first, f"{fad}{ent}{rot}", cx, cy, bw, bh, 0.12 * ek,
                      spec["hl_color"], 0)
    return len(cues)


LINE_H = 1.18          # preview: .sub { line-height: 1.18 }


def _rounded_rect(w, h, r):
    from overlays import rounded_rect
    return rounded_rect(w, h, r)


def _strip_fill(body):
    """Yorug'lik qatlami uchun: rang teglarini olib tashlash (faqat kontur ko'rinadi)."""
    body = re.sub(r"\\c&H[0-9A-F]+&", "", body)
    body = re.sub(r"\\alpha&H00&", "", body)
    return body.replace("{}", "")


# ---------------------------------------------------------------------------
# Qo'shimcha qatlamlar: hook, CTA, progress bar
# ---------------------------------------------------------------------------
def _wrap(text, measure, max_w, max_lines=3):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if cur and measure(cand) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines[:max_lines] if len(lines) <= max_lines else lines


def _write_hook(out, styles, hook, W, H, safe, spec, aspect):
    """Birinchi soniyalardagi katta sarlavha — tomoshabinni ushlab qolish uchun."""
    text = normalize_text(clean_text(hook.get("text", ""))).upper()
    if not text:
        return
    font = hook.get("font") or spec["font"]
    text = font_safe(text, font)
    usable = W * (1 - 2 * max(safe["side"], 0.07))
    cpl = {"tall": 12, "wide": 20, "box": 14}[aspect]
    fs = int(_font_size(font, cpl, usable, True))
    measure = lambda t: FM.text_width(t, font, fs)
    lines = _wrap(text, measure, usable, 3)
    if len(lines) > 3:
        fs = int(fs * 0.8)
        measure = lambda t: FM.text_width(t, font, fs)
        lines = _wrap(text, measure, usable, 4)
    widest = max(measure(l) for l in lines)
    if widest > usable:
        fs = int(fs * usable / widest)
    em = fs * FM.scale_of(font)
    styles.append(_style_line("Hook", font, fs, ass_color("#FFFFFF"), ass_color("#FFFFFF"),
                              ass_color("#000000"), ass_color("#000000", 0x50), 1,
                              max(3, int(em * 0.13)), max(2, int(em * 0.06))))
    if spec["position"] == "top":
        y = int(H * 0.42)
    elif spec["position"] == "middle":              # subtitr o'rtada — hook yuqoriroqqa
        y = int(H * {"tall": 0.22, "wide": 0.2, "box": 0.2}[aspect])
    else:
        y = int(H * {"tall": 0.30, "wide": 0.40, "box": 0.30}[aspect])
    acc = ass_inline_color(hook.get("accent") or spec["hl_color"])
    parts = []
    for i, l in enumerate(lines):
        col = f"{{\\c{acc}}}" if (i == len(lines) - 1 and len(lines) > 1) else ""
        parts.append(col + ass_escape(l))
    body = "\\N".join(parts)
    if len(lines) == 1:                       # bitta qator bo'lsa — oxirgi so'z rangli
        ws = ass_escape(lines[0]).split(" ")
        if len(ws) > 1:
            body = " ".join(ws[:-1]) + f" {{\\c{acc}}}" + ws[-1]
    dur = float(hook.get("dur", 2.8))
    tags = (f"\\an5\\pos({W // 2},{y})\\fad(0,220)\\fscx70\\fscy70"
            f"\\t(0,120,\\fscx108\\fscy108)\\t(120,220,\\fscx100\\fscy100)")
    out.append(f"Dialogue: 3,{fmt_cs(5)},{fmt_cs(cs(dur))},Hook,,0,0,0,,{{{tags}}}{body}")


def _write_cta(out, styles, cta, W, H, safe, spec, aspect, total):
    """Oxirgi soniyalarda: "Obuna bo'ling!" kabi chaqiriq."""
    text = normalize_text(clean_text(cta.get("text", "")))
    if not text or total <= 3:
        return
    font = cta.get("font") or spec["font"]
    text = font_safe(text.upper(), font)
    cpl = {"tall": 16, "wide": 30, "box": 18}[aspect]
    usable = W * (1 - 2 * max(safe["side"], 0.08))
    fs = int(_font_size(font, cpl, usable, True))
    w = FM.text_width(text, font, fs)
    if w > usable:
        fs = int(fs * usable / w)
    em = fs * FM.scale_of(font)
    bg = cta.get("color") or spec["hl_color"]
    fg = "#111111" if luminance(bg) > 0.5 else "#FFFFFF"
    styles.append(_style_line("CTA", font, fs, ass_color(fg), ass_color(fg), ass_color(bg),
                              ass_color("#000000", 0x80), 3, max(8, int(em * 0.32)),
                              max(2, int(em * 0.08))))
    dur = float(cta.get("dur", 3.2))
    start = max(0.5, total - dur)
    y = int(H * (safe["top"] + 0.04)) if spec["position"] != "top" else int(H * 0.45)
    tags = (f"\\an8\\pos({W // 2},{y})\\fad(80,200)\\fscx60\\fscy60"
            f"\\t(0,140,\\fscx110\\fscy110)\\t(140,240,\\fscx100\\fscy100)"
            f"\\t(900,1050,\\frz-3)\\t(1050,1200,\\frz3)\\t(1200,1350,\\frz0)")
    out.append(f"Dialogue: 3,{fmt_cs(cs(start))},{fmt_cs(cs(total))},CTA,,0,0,0,,"
               f"{{{tags}}}{ass_escape(text)}")


def _write_progress(out, styles, prog, W, H, total):
    """Video bo'ylab to'lib boradigan ingichka chiziq."""
    if total <= 1:
        return
    h = max(6, int(H * 0.007))
    y = 0 if prog.get("position", "top") == "top" else H - h
    col = ass_inline_color(prog.get("color") or "#FFD400")
    styles.append(_style_line("Bar", "Arial", 20, ass_color("#FFFFFF"), ass_color("#FFFFFF"),
                              ass_color("#000000"), ass_color("#000000"), 1, 0, 0))
    shape = f"m 0 0 l {W} 0 l {W} {h} l 0 {h}"
    end = fmt_cs(cs(total + 1))
    out.append(f"Dialogue: 4,{fmt_cs(0)},{end},Bar,,0,0,0,,"
               f"{{\\an7\\pos(0,{y})\\p1\\1c&HFFFFFF&\\1a&HB4&}}{shape}")
    ms = int(total * 1000)
    out.append(f"Dialogue: 5,{fmt_cs(0)},{end},Bar,,0,0,0,,"
               f"{{\\an7\\pos(0,{y})\\p1\\1c{col}\\clip(0,0,1,{H})"
               f"\\t(0,{ms},\\clip(0,0,{W},{H}))}}{shape}")


# ---------------------------------------------------------------------------
# YouTube uchun: SRT va boblar
# ---------------------------------------------------------------------------
def write_srt(words, path, line_chars=42):
    words = [(clean_word(w), s, e) for w, s, e in words]
    cues = build_cues(words, len, line_chars, 14, 5.0, 2)
    lines = []
    for i, c in enumerate(cues, 1):
        s, e = c[0][1], c[-1][2] + 0.25
        if i < len(cues):
            e = min(e, cues[i][0][1] - 0.02)
        tokens = [w for w, _, _ in c]
        brk = split_lines(tokens, len, line_chars, 2)
        text = (" ".join(tokens[:brk]) + "\n" + " ".join(tokens[brk:])) if brk \
            else " ".join(tokens)
        lines += [str(i), f"{srt_time(s)} --> {srt_time(max(e, s + 0.3))}", text, ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return len(cues)


def srt_time(t):
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def chapter_title(text, n, max_len=48):
    words = [clean_word(w) for w in split_words(text)]
    if not words:
        return f"{n}-qism"
    out, cut = "", False
    for w in words:
        cand = (out + " " + w).strip()
        if len(cand) > max_len:
            cut = True
            break
        out = cand
        if SENTENCE_END.search(w):
            break
    out = out or words[0][:max_len]
    if cut:
        # iloji bo'lsa vergulgacha qisqartirish, aks holda "…" bilan
        head = out.split(",")[0].strip()
        if "," in out and len(head.split()) >= 3:
            out = head
        else:
            out = out.rstrip(",;:") + "…"
    return re.sub(r"[.,;:]+$", "", out)


def build_chapters(starts, texts):
    """
    YouTube boblari. Qoidalar: birinchisi 0:00 da, kamida 3 ta,
    har biri kamida 10 soniya. Qoidaga to'g'ri kelmasa bo'sh ro'yxat.
    """
    items = []
    for i, (t, txt) in enumerate(zip(starts, texts)):
        t = 0.0 if i == 0 else t
        if items and t - items[-1][0] < 10.0:
            continue
        items.append((t, chapter_title(txt, i + 1)))
    if len(items) < 3:
        return []
    return items


def fmt_chapter_time(t):
    t = int(t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
