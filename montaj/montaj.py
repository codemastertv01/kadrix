#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
montaj.py — qisqa kliplar + voiceover'dan professional montaj.

Nima qiladi:
  * Har safar YANGI montaj: ritm, kamera harakati, o'tishlar, rang va
    subtitr uslubi seed bo'yicha tanlanadi (styles.py). Shu seed — shu natija.
  * Kesimlar gap chegaralariga, yangi ovoz fayli — yangi kadr.
  * Kliplar: "match" (1-video -> 1-ovoz) yoki "mix" (aralash) rejimi.
  * Ovoz: ulash, pauzalarni qisqartirish, maqsadli uzunlikka tezlashtirish,
    -14 LUFS, fon musiqasi (avtomatik ducking), o'tish ovoz effektlari.
  * Subtitr: 14 shablon, to'liq sozlanadigan uslub, hook sarlavha, CTA,
    progress bar, logo.
  * Formatlar: YouTube, Shorts, TikTok, Reels, Facebook, 1:1, 4:5 — har
    biri o'z xavfsiz zonasi bilan. "auto" — kliplarga qarab.
  * YouTube: SRT, boblar, muqova 1280x720 (+ vertikal muqova).

Tez boshlash:
  python3 montaj.py --clips 1.mp4 ... 10.mp4 --audio v1.mp3 ... v10.mp3 \\
                    --texts t1.txt ... t10.txt --formats auto \\
                    --subs auto --target 3:00 --tighten \\
                    --title "Qum qanday paydo bo'ladi?" --out natija.mp4

Brauzer interfeysi:  python3 app.py   ->  http://localhost:8001
"""

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ffbin                      # noqa: E402
import fontmetrics as FM          # noqa: E402
import overlays as OV             # noqa: E402
import styles as ST               # noqa: E402
import subtitles as SUB           # noqa: E402

VERSION = "3.1"
FONTS_DIR = os.path.join(HERE, "fonts")
SFX_DIR = os.path.join(HERE, "sfx")

# ----------------------------------------------------------------------------
# Formatlar va platformalar
# ----------------------------------------------------------------------------
# safe — subtitr va yozuvlar ilova tugmalari ostida qolmasligi uchun
# max_len — platforma chegarasi (oshsa ogohlantiriladi)
FORMATS = {
    "youtube":  dict(W=1920, H=1080, label="YouTube 16:9", short="YouTube",
                     safe=dict(bottom=0.085, top=0.08, side=0.12), max_len=None),
    "shorts":   dict(W=1080, H=1920, label="YouTube Shorts 9:16", short="Shorts",
                     safe=dict(bottom=0.25, top=0.12, side=0.08), max_len=180),
    "tiktok":   dict(W=1080, H=1920, label="TikTok 9:16", short="TikTok",
                     safe=dict(bottom=0.28, top=0.14, side=0.11), max_len=600),
    "reels":    dict(W=1080, H=1920, label="Instagram Reels 9:16", short="Reels",
                     safe=dict(bottom=0.26, top=0.14, side=0.08), max_len=180),
    "fb_reels": dict(W=1080, H=1920, label="Facebook Reels 9:16", short="FB Reels",
                     safe=dict(bottom=0.26, top=0.12, side=0.08), max_len=90),
    "feed":     dict(W=1080, H=1350, label="Instagram / Facebook feed 4:5", short="4:5",
                     safe=dict(bottom=0.11, top=0.09, side=0.08), max_len=None),
    "square":   dict(W=1080, H=1080, label="Square 1:1", short="1:1",
                     safe=dict(bottom=0.11, top=0.09, side=0.08), max_len=None),
    "facebook": dict(W=1920, H=1080, label="Facebook video 16:9", short="Facebook",
                     safe=dict(bottom=0.10, top=0.08, side=0.10), max_len=None),
}
FORMAT_ALIASES = {"16:9": "youtube", "9:16": "shorts", "1:1": "square",
                  "4:5": "feed", "landscape": "youtube", "portrait": "shorts",
                  "instagram": "reels", "ig": "reels", "fb": "facebook",
                  "ig_feed": "feed"}
CLIP_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


# ----------------------------------------------------------------------------
# Yordamchilar
# ----------------------------------------------------------------------------
_print_lock = threading.Lock()


def log(msg=""):
    with _print_lock:
        print(msg, flush=True)


def progress(pct):
    """Interfeys uchun mashina o'qiydigan progress qatori."""
    log(f"PROGRESS {max(0.0, min(100.0, pct)):.1f}")


def ff(*args):
    return ffbin.ffmpeg() + ["-y", "-v", "error", "-nostdin"] + list(args)


_RETRY_LOCK = threading.Lock()


def mem_available_gb():
    """Tizimda bo'sh (ishlatish mumkin) operativ xotira, GB."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024 / 1024
    except Exception:
        pass
    return 8.0


def mem_jobs(jobs, per_job_gb, reserve_gb=1.5):
    """Xotiraga sig'adigan parallel oqimlar soni (RAM tugab OOM killer
    ffmpeg'ni o'ldirmasligi uchun)."""
    free = mem_available_gb() - reserve_gb
    return max(1, min(jobs, int(free / per_job_gb)))


def run(cmd, cwd=None, retries=1):
    res = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    while res.returncode != 0 and retries > 0:
        # Ko'pincha sabab — xotira yetmay tizim jarayonni o'ldirgani.
        # Qayta urinish bittadan (lock bilan), boshqa oqimlar xotirani bo'shatgach.
        retries -= 1
        with _RETRY_LOCK:
            log(f"  [!] ffmpeg stopped (code {res.returncode}) — retrying "
                f"(free memory: {mem_available_gb():.1f} GB)")
            time.sleep(2)
            res = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if res.returncode != 0:
        if "Immediate exit requested" in res.stderr or res.returncode in (-9, 137, -15, 143):
            log("\n[ERROR] ffmpeg was killed — this usually happens when the system runs out "
                "of memory (RAM) and the OOM killer steps in. Close browser tabs and heavy "
                "apps and try again, or reduce parallel jobs.")
        shown = [c for c in cmd if c not in ("flatpak-spawn", "--host", "--watch-bus")]
        log("\n[ERROR] ffmpeg command failed:")
        log("  " + " ".join(shown[:18])[:600] + " ...")
        log(res.stderr[-2500:])
        raise SystemExit(1)
    return res


def probe(path):
    res = subprocess.run(
        ffbin.ffprobe() + ["-v", "error", "-print_format", "json",
                           "-show_format", "-show_streams", path],
        capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(f"[ERROR] Could not read file: {path}")
    data = json.loads(res.stdout)
    info = {"duration": float(data["format"].get("duration", 0) or 0)}
    for st in data["streams"]:
        if st["codec_type"] == "video" and "width" not in info:
            info["width"] = int(st["width"])
            info["height"] = int(st["height"])
            # telefon videolarida burilish
            rot = 0
            for sd in st.get("side_data_list", []) or []:
                if "rotation" in sd:
                    rot = int(sd["rotation"])
            if abs(rot) in (90, 270):
                info["width"], info["height"] = info["height"], info["width"]
            fr = st.get("r_frame_rate", "30/1")
            try:
                num, den = fr.split("/")
                info["fps"] = float(num) / float(den) if float(den) else 30.0
            except Exception:
                info["fps"] = 30.0
            if st.get("duration"):
                info["duration"] = float(st["duration"])
    return info


def fmt_time(s):
    return f"{int(s // 60)}:{int(s % 60):02d}"


def link_fonts(workdir):
    """Shriftlarni ish papkasiga ulash (ffmpeg nisbiy yo'l bilan topishi uchun)."""
    dst = os.path.join(workdir, "fonts")
    if os.path.exists(dst):
        return
    try:
        os.symlink(FONTS_DIR, dst)
    except OSError:
        shutil.copytree(FONTS_DIR, dst)


# ----------------------------------------------------------------------------
# Kesim nuqtalari uchun belgilar
# ----------------------------------------------------------------------------
def detect_speech_boundaries(audio_path, noise_db=-32, min_silence=0.28):
    res = subprocess.run(
        ffbin.ffmpeg() + ["-hide_banner", "-nostats", "-i", audio_path,
                          "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
                          "-f", "null", "-"],
        capture_output=True, text=True)
    starts = [float(m) for m in re.findall(r"silence_start: ([0-9.]+)", res.stderr)]
    ends = [float(m) for m in re.findall(r"silence_end: ([0-9.]+)", res.stderr)]
    pts = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else s + min_silence
        pts.append((s + e) / 2.0)
    return sorted(pts)


def sentence_boundaries(words):
    """Matndan: gap tugagan joylar (keyingi gap boshlanishidan oldin)."""
    pts = []
    for i in range(len(words) - 1):
        if SUB.SENTENCE_END.search(words[i][0]) or SUB.SOFT_BREAK.search(words[i][0]):
            pts.append((words[i][2] + words[i + 1][1]) / 2.0)
    return pts


def detect_beats(music, total):
    """
    Musiqadagi zarblar (onset). Har 46 ms dagi energiya (RMS) olinadi,
    keskin ko'tarilishlar — zarb. Musiqa takrorlanadi (aloop), shuning
    uchun zarblar ham musiqa uzunligi bo'yicha takrorlanadi.
    """
    res = subprocess.run(
        ffbin.ffmpeg() + ["-hide_banner", "-nostats", "-i", music, "-t", f"{total + 1:.2f}",
                          "-af", "aresample=11025,asetnsamples=n=512:p=0,astats=metadata=1:"
                                 "reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                          "-f", "null", "-"],
        capture_output=True, text=True)
    ts = [float(x) for x in re.findall(r"pts_time:([0-9.]+)", res.stderr)]
    vals = []
    for x in re.findall(r"RMS_level=(-?[0-9.]+|-inf)", res.stderr):
        vals.append(-90.0 if x == "-inf" else max(-90.0, float(x)))
    n = min(len(ts), len(vals))
    if n < 20:
        return []
    onset = [0.0] * n
    for i in range(4, n):
        onset[i] = max(0.0, vals[i] - sum(vals[i - 4:i]) / 4)
    mean = sum(onset) / n
    sd = (sum((o - mean) ** 2 for o in onset) / n) ** 0.5
    thr = mean + 0.8 * sd
    beats, last = [], -1.0
    for i in range(1, n - 1):
        if onset[i] > thr and onset[i] >= onset[i - 1] and onset[i] >= onset[i + 1] \
                and ts[i] - last > 0.25:
            beats.append(ts[i])
            last = ts[i]
    mdur = ts[n - 1]
    out = list(beats)
    k = 1
    while beats and mdur > 2 and mdur * k < total:
        out += [b + mdur * k for b in beats if b + mdur * k < total]
        k += 1
    return sorted(out)


# ----------------------------------------------------------------------------
# Bitta kadrni render qilish
# ----------------------------------------------------------------------------
def choose_fit(src_w, src_h, W, H, requested="auto"):
    """
    cover — kadrni to'ldirib kesish.
    blur  — butun kadr markazda, orqasida xiralashtirilgan nusxasi
            (masalan vertikal klipdan 16:9 video yasaganda).
    """
    if requested in ("cover", "blur"):
        return requested
    r = (src_w / src_h) / (W / H)
    return "blur" if max(r, 1 / r) > 1.45 else "cover"


def frame_fill(W, H, fit):
    if fit == "blur":
        bw, bh = max(2, W // 8) // 2 * 2, max(2, H // 8) // 2 * 2
        return (f"split=2[fg0][bg0];"
                f"[bg0]scale={bw}:{bh}:force_original_aspect_ratio=increase,"
                f"crop={bw}:{bh},boxblur=6:2,scale={W}:{H},"
                f"eq=brightness=-0.07:saturation=0.85[bg1];"
                f"[fg0]scale={W}:{H}:force_original_aspect_ratio=decrease:"
                f"force_divisible_by=2,setsar=1[fg1];"
                f"[bg1][fg1]overlay=(W-w)/2:(H-h)/2")
    return f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"


def zoom_chain(seg, frames, W, H, FPS, fit, upscale=2, is_still=False):
    """Kamera harakati: silliq (smoothstep) zoom/pan + kesimdagi "zarb"."""
    m = seg["motion"]
    clamp = lambda v: min(0.98, max(0.02, v))
    N = max(1, frames)
    S = f"(on/{N})*(on/{N})*(3-2*(on/{N}))"          # smoothstep — yumshoq boshlanish/tugash
    z_expr = f"{m['z0']:.4f}+({m['z1'] - m['z0']:.4f})*{S}"
    if seg.get("punch"):
        pf = max(4, int(FPS * 0.22))
        z_expr += f"+{seg['punch']:.3f}*max(0,1-on/{pf})*max(0,1-on/{pf})"
    cx0, cx1 = clamp(m["cx0"]), clamp(m["cx1"])
    cy0, cy1 = clamp(m["cy0"]), clamp(m["cy1"])
    x_expr = f"(iw-iw/zoom)*({cx0:.4f}+({cx1 - cx0:.4f})*{S})"
    y_expr = f"(ih-ih/zoom)*({cy0:.4f}+({cy1 - cy0:.4f})*{S})"

    parts = [
        # zoompan o'z fps'ini majburlaydi — oqimni undan OLDIN doimiy
        # kadr tezligiga keltiramiz, aks holda sekinlashtirish bekor bo'ladi
        f"fps={FPS}",
        frame_fill(W, H, fit),
        f"scale=iw*{upscale}:ih*{upscale}:flags=bicubic",
        (f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':"
         f"d=1:s={W}x{H}:fps={FPS}"),
    ]
    if is_still:
        parts.insert(0, "format=yuv420p")
    g = seg["grade"]
    if abs(g["temp"]) > 60:
        parts.append(f"colortemperature=temperature={int(6500 - g['temp'])}:mix=0.6")
    parts.append(f"eq=saturation={g['sat']:.3f}:contrast={g['con']:.3f}")
    parts.append("setsar=1")
    return ",".join(parts)


def render_segment(seg, clip_path, clip_info, out_path, frames, W, H, FPS, smooth, fit,
                   threads=0):
    enc = ffbin.h264("inter") + ["-pix_fmt", "yuv420p", "-an"]
    if threads:
        enc = ["-threads", str(threads)] + enc
    src_dur = clip_info["duration"]

    if seg["freeze"]:
        frame_at = min(max(seg["src"] + seg["src_len"] / 2, 0.05), max(src_dur - 0.1, 0.05))
        still = out_path + ".png"
        run(ff("-ss", f"{frame_at:.3f}", "-i", clip_path, "-frames:v", "1", still))
        vf = zoom_chain(seg, frames, W, H, FPS, fit, is_still=True)
        run(ff("-loop", "1", "-framerate", str(FPS), "-i", still, "-vf", vf,
               "-frames:v", str(frames), "-r", str(FPS), *enc, out_path))
        os.remove(still)
        return

    speed = seg["speed"]
    chain = []
    if seg["reverse"]:
        chain.append("reverse")
    if smooth and speed < 0.95:
        chain.append(f"minterpolate=fps={int(round(FPS / speed))}:mi_mode=mci:"
                     f"mc_mode=aobmc:me_mode=bidir:vsbmc=1")
    if abs(speed - 1.0) > 1e-6:
        chain.append(f"setpts={1.0 / speed:.6f}*PTS")
    chain.append(zoom_chain(seg, frames, W, H, FPS, fit))
    # manba yetmay qolsa — oxirgi kadr bilan to'ldiriladi (kadrlar soni aniq bo'lsin)
    chain.append("tpad=stop_mode=clone:stop_duration=3")

    run(ff("-ss", f"{seg['src']:.3f}", "-t", f"{seg['src_len']:.3f}", "-i", clip_path,
           "-vf", ",".join(chain), "-frames:v", str(frames), "-r", str(FPS),
           *enc, out_path))


# ----------------------------------------------------------------------------
# O'tishlar bilan bo'laklarga yig'ish
# ----------------------------------------------------------------------------
def split_chunks(segs, max_len=12, min_len=6):
    """Kadrlarni bo'laklarga ajratish — chegara faqat oddiy kesimda bo'ladi."""
    chunks, cur = [], []
    for s in segs:
        cur.append(s)
        if (len(cur) >= min_len and s["trans"] == "cut") or len(cur) >= max_len:
            if s["trans"] != "cut":            # majburan bo'lindi — o'tish bekor
                s["trans"], s["tail_f"] = "cut", 0
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def render_chunk(chunk, seg_files, out_path, FPS, threads=0):
    """Bir nechta kadrni xfade o'tishlari bilan bitta faylga yig'adi."""
    inputs, graph = [], []
    for k, s in enumerate(chunk):
        # dekoder oqimlari cheklanadi: 12 ta kirish x avtomatik oqimlar = juda ko'p RAM
        inputs += ["-threads", "1", "-i", seg_files[s["index"]]]
        tail = s["tail_f"] if k < len(chunk) - 1 else 0
        graph.append(f"[{k}:v]trim=end_frame={s['dur_f'] + tail},setpts=PTS-STARTPTS,"
                     f"settb=AVTB,fps={FPS}[v{k}]")
    acc, cum = "v0", chunk[0]["dur_f"]
    for k in range(1, len(chunk)):
        prev = chunk[k - 1]
        out = f"a{k}"
        if prev["trans"] == "cut" or prev["tail_f"] <= 0:
            graph.append(f"[{acc}][v{k}]concat=n=2:v=1:a=0,settb=AVTB,fps={FPS}[{out}]")
        else:
            d = prev["tail_f"] / FPS
            graph.append(f"[{acc}][v{k}]xfade=transition={prev['trans']}:duration={d:.6f}:"
                         f"offset={cum / FPS:.6f},settb=AVTB,fps={FPS}[{out}]")
        acc = out
        cum += chunk[k]["dur_f"]
    total_f = sum(s["dur_f"] for s in chunk)
    run(ff(*inputs, "-filter_complex", ";".join(graph), "-map", f"[{acc}]",
           "-frames:v", str(total_f), "-r", str(FPS),
           *(["-threads", str(threads)] if threads else []), *ffbin.h264("inter"),
           "-pix_fmt", "yuv420p", "-an", out_path))


# ----------------------------------------------------------------------------
# Ovoz
# ----------------------------------------------------------------------------
def parse_duration(text):
    if text is None or str(text).strip() == "":
        return None
    text = str(text).strip().lower()
    if ":" in text:
        sec = 0.0
        for p in text.split(":"):
            sec = sec * 60 + float(p)
        return sec
    m = re.fullmatch(r"(?:([0-9.]+)m)?(?:([0-9.]+)s?)?", text)
    if m and (m.group(1) or m.group(2)):
        return float(m.group(1) or 0) * 60 + float(m.group(2) or 0)
    return float(text)


def build_atempo(tempo):
    parts, t = [], tempo
    while t > 2.0:
        parts.append("atempo=2.0")
        t /= 2.0
    while t < 0.5:
        parts.append("atempo=0.5")
        t /= 0.5
    parts.append(f"atempo={t:.6f}")
    return ",".join(parts)


def prepare_voice(paths, workdir, gap=0.35, tighten=False, target=None,
                  max_tempo=1.25):
    """
    Har bir faylni alohida tayyorlaydi (kerak bo'lsa pauzalarini qisqartiradi),
    tartib bilan ulaydi va kerak bo'lsa tezlashtiradi.

    Har bir faylning yakuniy videodagi boshlanish vaqti aniq ma'lum bo'ladi —
    subtitr, kesimlar va YouTube boblari shunga tayanadi.
    """
    SR = 48000
    rep = {"parts": [], "raw": 0.0}
    for i, p in enumerate(paths):
        w = os.path.join(workdir, f"voice_{i:02d}.wav")
        run(ff("-i", p, "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le", w))
        raw_d = probe(w)["duration"]
        rep["raw"] += raw_d + (gap if i < len(paths) - 1 else 0)
        if tighten:
            tw = os.path.join(workdir, f"voice_{i:02d}_t.wav")
            run(ff("-i", w, "-af",
                   "silenceremove=start_periods=1:start_threshold=-40dB:"
                   "start_silence=0.05:stop_periods=-1:stop_duration=0.5:"
                   "stop_threshold=-34dB:stop_silence=0.35",
                   "-c:a", "pcm_s16le", tw))
            w = tw
        rep["parts"].append({"wav": w, "dur": probe(w)["duration"]})

    # ulash
    silence = os.path.join(workdir, "gap.wav")
    run(ff("-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo", "-t", f"{max(gap, 0.01):.3f}",
           "-c:a", "pcm_s16le", silence))
    listfile = os.path.join(workdir, "voice_list.txt")
    t = 0.0
    with open(listfile, "w") as f:
        for i, part in enumerate(rep["parts"]):
            part["start"] = t
            f.write(f"file '{part['wav']}'\n")
            t += part["dur"]
            if gap > 0 and i < len(rep["parts"]) - 1:
                f.write(f"file '{silence}'\n")
                t += gap
    joined = os.path.join(workdir, "voice_joined.wav")
    run(ff("-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy", joined))
    dur = probe(joined)["duration"]
    rep["tightened"] = dur if tighten else None

    # tezlik
    rep["tempo"], rep["capped"], rep["wanted_tempo"] = 1.0, False, 1.0
    final = joined
    if target and dur > target + 0.05:
        wanted = dur / target
        tempo = min(wanted, max_tempo)
        final = os.path.join(workdir, "voice_final.wav")
        run(ff("-i", joined, "-af", build_atempo(tempo), "-c:a", "pcm_s16le", final))
        rep.update(tempo=tempo, capped=wanted > max_tempo + 1e-6, wanted_tempo=wanted)
    rep["path"] = final
    rep["final"] = probe(final)["duration"]
    return rep


def master_audio(voice, music, workdir, total, music_vol=0.18, sfx_events=None):
    """
    Ovoz: tozalash, siqish; musiqa: fade + avtomatik ducking; o'tishlarda
    ovoz effektlari; hammasi -14 LUFS (YouTube/TikTok/Instagram standarti).
    """
    out = os.path.join(workdir, "master.wav")
    voice_fx = ("highpass=f=90,equalizer=f=3000:t=q:w=1.2:g=2,"
                "acompressor=threshold=-18dB:ratio=3:attack=8:release=180,"
                "alimiter=limit=0.94")
    inputs = ["-i", voice]
    graph = [f"[0:a]{voice_fx},asplit=2[v][vsc]"]
    mix = ["[v]"]
    idx = 1
    if music:
        inputs += ["-i", music]
        fo = max(0.0, total - 2.5)
        graph.append(f"[{idx}:a]aloop=loop=-1:size=2e9,atrim=0:{total:.3f},"
                     f"volume={music_vol:.3f},afade=t=in:d=1.2,afade=t=out:st={fo:.3f}:d=2.5[m]")
        graph.append("[m][vsc]sidechaincompress=threshold=0.04:ratio=9:"
                     "attack=15:release=450[md]")
        mix.append("[md]")
        idx += 1
    else:
        graph[0] = f"[0:a]{voice_fx}[v]"

    events = [e for e in (sfx_events or [])
              if os.path.exists(os.path.join(SFX_DIR, e[0] + ".wav"))]
    by_name = {}
    for name, t, vol in events:
        by_name.setdefault(name, []).append((t, vol))
    for name, evs in by_name.items():
        inputs += ["-i", os.path.join(SFX_DIR, name + ".wav")]
        labels = [f"{name}{k}" for k in range(len(evs))]
        if len(evs) > 1:
            graph.append(f"[{idx}:a]asplit={len(evs)}" + "".join(f"[{l}r]" for l in labels))
        else:
            graph.append(f"[{idx}:a]anull[{labels[0]}r]")
        for l, (t, vol) in zip(labels, evs):
            ms = int(t * 1000)
            graph.append(f"[{l}r]adelay={ms}|{ms},volume={vol:.2f}[{l}]")
            mix.append(f"[{l}]")
        idx += 1

    graph.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:"
                 f"dropout_transition=0:normalize=0,"
                 f"loudnorm=I=-14:TP=-1:LRA=11,aresample=48000[a]")
    run(ff(*inputs, "-filter_complex", ";".join(graph), "-map", "[a]",
           "-c:a", "pcm_s16le", out))
    return out


# ----------------------------------------------------------------------------
# Matnlar va so'z vaqtlari
# ----------------------------------------------------------------------------
def load_texts(args, n_voices):
    """--texts (har ovoz uchun fayl) yoki --script (bo'sh qator bilan ajratilgan)."""
    if args.texts:
        if len(args.texts) != n_voices:
            raise SystemExit(f"[ERROR] Number of --texts ({len(args.texts)}) must match "
                             f"the number of voices ({n_voices}).")
        out = []
        for p in args.texts:
            with open(p, encoding="utf-8-sig") as f:
                out.append(f.read().strip())
        return out
    if args.script:
        with open(args.script, encoding="utf-8-sig") as f:
            paras = [p.strip() for p in re.split(r"\n\s*\n", f.read()) if p.strip()]
        if len(paras) == n_voices:
            return paras
        if n_voices == 1:
            return [" ".join(paras)]
        raise SystemExit(f"[ERROR] The script has {len(paras)} paragraphs but there are "
                         f"{n_voices} voices. Write one paragraph per voice "
                         f"(separated by a blank line).")
    return [""] * n_voices


def word_timeline(voice, texts, use_whisper=False, whisper_model="small", language="uz"):
    """Butun video bo'yicha so'z vaqtlari: [(so'z, boshlanish, tugash), ...]"""
    words, tempo = [], voice["tempo"]
    for part, text in zip(voice["parts"], texts):
        ws = SUB.split_words(text)
        local = []
        if ws:
            regs = SUB.speech_regions(part["wav"], part["dur"])
            local = SUB.align_words(ws, regs)
            if use_whisper:
                heard = SUB.whisper_words(part["wav"], whisper_model, language)
                if heard:
                    local = SUB.refine_with_whisper(local, heard)
        elif use_whisper:
            local = SUB.whisper_words(part["wav"], whisper_model, language) or []
        for w, s, e in local:
            words.append((w, (part["start"] + s) / tempo, (part["start"] + e) / tempo))
    return words


# ----------------------------------------------------------------------------
# Muqova (thumbnail)
# ----------------------------------------------------------------------------
def wrap_words(text, max_chars):
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines


def stable_frame_time(clip_path, duration):
    """
    Klipning eng barqaror joyi — sahna o'zgarishi / o'tish (dissolve) yo'q
    kadr. Har bir kadrning "scene score"i olinadi va ±1.2s oynada eng
    kichik yig'indi tanlanadi.
    """
    res = subprocess.run(
        ffbin.ffmpeg() + ["-hide_banner", "-nostats", "-i", clip_path, "-an", "-vf",
                          "scale=160:-2,select='gte(scene,0)',"
                          "metadata=print:key=lavfi.scene_score",
                          "-f", "null", "-"],
        capture_output=True, text=True)
    pts = [float(x) for x in re.findall(r"pts_time:([0-9.]+)", res.stderr)]
    scores = [float(x) for x in re.findall(r"lavfi\.scene_score=([0-9.]+)", res.stderr)]
    n = min(len(pts), len(scores))
    if n < 5:
        return min(max(duration * 0.35, 0.0), max(duration - 0.1, 0.0))
    best_t, best_v = pts[n // 2], float("inf")
    lo, hi = min(0.6, duration * 0.15), duration - min(0.6, duration * 0.15)
    for i in range(n):
        t = pts[i]
        if not lo <= t <= hi:
            continue
        # sekin o'tishda har kadrdagi o'zgarish kichik, lekin 2-3 soniyada
        # yig'iladi — shuning uchun keng oynadagi yig'indi olinadi
        win = [scores[j] for j in range(n) if abs(pts[j] - t) <= 1.2]
        v = sum(win) + 0.01 * abs(t - duration * 0.4)
        if v < best_v:
            best_t, best_v = t, v
    return best_t


def make_thumbnail(clip_path, clip_info, text, out_jpg, accent, workdir, font,
                   W=1280, H=720, tag="yt"):
    """
    Muqova: eng yorqin/xarakterli kadr + qorong'i gradient + katta matn.
    16:9 — matn chapda; vertikal — markazda.
    """
    f = FM.get(font)
    text = SUB.font_safe(SUB.normalize_text(SUB.clean_text(text)).upper(), f.name)
    wide = W > H
    lines = wrap_words(text, 14 if wide else 11)
    if len(lines) > 3:
        lines = wrap_words(text, 20 if wide else 15)[:4]
    box_w = W * (0.60 if wide else 0.86)
    fs = {1: 150, 2: 124, 3: 104}.get(len(lines), 92) * (1.0 if wide else 1.25)
    widest = max(FM.text_width(l, f.name, fs) / f.scale for l in lines)
    if widest > box_w:
        fs = fs * box_w / widest
    fs = int(fs)
    lh = int(fs * 1.12)
    y0 = int((H - lh * len(lines)) / 2) if wide else int(H * 0.42 - lh * len(lines) / 2)

    frame = os.path.join(workdir, f"thumb_src_{tag}.png")
    at = stable_frame_time(clip_path, clip_info["duration"])
    run(ff("-ss", f"{at:.3f}", "-i", clip_path, "-frames:v", "1", frame))

    draws = []
    for i, line in enumerate(lines):
        tf = f"thumb_{tag}_line{i}.txt"
        with open(os.path.join(workdir, tf), "w", encoding="utf-8") as fh:
            fh.write(line)
        color = accent if (i == len(lines) - 1 and len(lines) > 1) else "#FFFFFF"
        x = "64" if wide else "(w-text_w)/2"
        draws.append(
            f"drawtext=fontfile=fonts/{f.file}:textfile={tf}:"
            f"fontsize={fs}:fontcolor={color}:borderw={max(4, fs // 12)}:"
            f"bordercolor=black:shadowx=0:shadowy={max(2, fs // 24)}:"
            f"shadowcolor=black@0.6:x={x}:y={y0 + i * lh}")
    if wide:
        grad = "a='255*0.86*pow(max(0,1-X/(W*0.72)),1.2)'"
    else:
        grad = "a='255*0.8*pow(max(0,1-abs(Y-H*0.42)/(H*0.36)),0.9)'"
    filt = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H}:(iw-ow)/2:(ih-oh)*0.35,"   # asosiy obyekt odatda o'rtadan yuqorida
            f"eq=contrast=1.12:saturation=1.28:brightness=0.02,unsharp=5:5:0.7[bg];"
            f"color=c=black:s={W}x{H}:d=1,format=rgba,"
            f"geq=r=0:g=0:b=0:{grad}[g];"
            f"[bg][g]overlay=0:0," + ",".join(draws))
    run(ff("-i", os.path.basename(frame), "-filter_complex", filt,
           "-frames:v", "1", "-q:v", "2", os.path.abspath(out_jpg)), cwd=workdir)
    return out_jpg


# ----------------------------------------------------------------------------
# Formatlar
# ----------------------------------------------------------------------------
def parse_formats(args, clip_infos):
    if args.width and args.height:
        a = ST.aspect_class(args.width, args.height)
        FORMATS["custom"] = dict(W=args.width, H=args.height, short="custom",
                                 label=f"{args.width}x{args.height}",
                                 safe=SUB.DEFAULT_SAFE[a], max_len=None)
        return ["custom"]
    raw = args.formats or ("youtube" if args.landscape else "auto")
    out = []
    for f in re.split(r"[,\s]+", raw.strip().lower()):
        if not f:
            continue
        if f == "auto":
            votes = {"tall": 0, "wide": 0, "box": 0}
            for c in clip_infos:
                votes[ST.aspect_class(c.get("width", 1080), c.get("height", 1920))] += 1
            best = max(votes, key=votes.get)
            f = {"tall": "shorts", "wide": "youtube", "box": "square"}[best]
        f = FORMAT_ALIASES.get(f, f)
        if f not in FORMATS:
            raise SystemExit(f"[ERROR] Unknown format: {f}. "
                             f"Available: auto, {', '.join(FORMATS)}")
        if f not in out:
            out.append(f)
    return out or ["shorts"]


def load_sub_style(value):
    if not value:
        return {}
    if value.startswith("@") and os.path.exists(value[1:]):
        with open(value[1:], encoding="utf-8") as f:
            return json.load(f)
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        raise SystemExit("[ERROR] Invalid --sub-style JSON.")


# ----------------------------------------------------------------------------
# Asosiy oqim
# ----------------------------------------------------------------------------
def build_parser():
    ap = argparse.ArgumentParser(
        description="Short clips + voiceover -> professional edit (different every time)")
    g = ap.add_argument_group("Input")
    g.add_argument("--clips", nargs="+", required=True, help="video files (1-26)")
    g.add_argument("--audio", nargs="+", required=True,
                   help="voice files — joined in this order")
    g.add_argument("--texts", nargs="+", default=None,
                   help="one text file per voice file (for subtitles)")
    g.add_argument("--script", default=None,
                   help="single text file: one paragraph per voice, separated by blank lines")
    g.add_argument("--music", default=None, help="background music (automatic ducking)")
    g.add_argument("--music-volume", dest="music_volume", type=float, default=0.18)
    g.add_argument("--logo", default=None, help="logo / watermark (PNG)")
    g.add_argument("--logo-pos", dest="logo_pos", default="tr", choices=["tr", "tl", "br", "bl"])

    g = ap.add_argument_group("Output")
    g.add_argument("--out", default="montaj.mp4")
    g.add_argument("--formats", default=None,
                   help="auto,youtube,shorts,tiktok,reels,fb_reels,feed,square,facebook")
    g.add_argument("--fps", type=int, default=30)
    g.add_argument("--fit", choices=["auto", "cover", "blur"], default="auto",
                   help="when the aspect differs: crop or blurred background (default auto)")
    g.add_argument("--landscape", action="store_true", help="= --formats youtube")
    g.add_argument("--width", type=int, default=None)
    g.add_argument("--height", type=int, default=None)

    g = ap.add_argument_group("Voice")
    g.add_argument("--gap", type=float, default=0.35)
    g.add_argument("--target", default=None, help="target length: 3:00, 180, 2m50s")
    g.add_argument("--tighten", action="store_true", help="shorten long pauses")
    g.add_argument("--max-tempo", dest="max_tempo", type=float, default=1.25)

    g = ap.add_argument_group("Subtitles")
    g.add_argument("--subs", default=None,
                   choices=list(SUB.TEMPLATES) + ["auto", "none"],
                   help="template (default: auto when text is given)")
    g.add_argument("--sub-style", dest="sub_style", default=None,
                   help='style overrides as JSON or @file.json, '
                        'e.g. {"font":"Anton Regular","size":1.2,"position":"middle"}')
    g.add_argument("--accent", default="#FFD400", help="accent color, e.g. #FFD400")
    g.add_argument("--lang", default="auto", choices=["auto", "uz", "other"])
    g.add_argument("--whisper", action="store_true",
                   help="detect words with faster-whisper (optional, needs pip)")
    g.add_argument("--whisper-model", default="small")

    g = ap.add_argument_group("Edit style")
    g.add_argument("--seed", type=int, default=None, help="same seed -> same edit")
    g.add_argument("--pack", default="auto", choices=["auto"] + ST.PACK_ORDER)
    g.add_argument("--look", default="auto", choices=["auto"] + list(ST.LOOKS))
    g.add_argument("--transitions", default="auto", choices=list(ST.TRANSITION_LEVELS))
    g.add_argument("--link", default="auto", choices=["auto", "match", "mix"],
                   help="match: video 1 -> voice 1; mix: mixed")
    g.add_argument("--pace", type=float, default=1.0,
                   help="pace: 0.7 faster ... 1.4 calmer")
    g.add_argument("--seg", type=float, default=None, help="(legacy) shot length")
    g.add_argument("--no-punch", dest="punch", action="store_false")
    g.add_argument("--no-sfx", dest="sfx", action="store_false")
    g.add_argument("--no-snap", dest="snap", action="store_false",
                   help="do not snap cuts to sentence boundaries")
    g.add_argument("--snap", action="store_true", help=argparse.SUPPRESS)
    g.add_argument("--smooth", action="store_true", help="AI frame interpolation")
    g.add_argument("--grain", type=float, default=-1, help="-1 = based on style")
    g.add_argument("--letterbox", default="auto", choices=["auto", "on", "off"])
    g.add_argument("--jobs", type=int, default=0, help="parallel render jobs (0=auto)")

    g = ap.add_argument_group("Overlays")
    g.add_argument("--hook", default=None, help="big headline text at the start")
    g.add_argument("--hook-dur", dest="hook_dur", type=float, default=2.8)
    g.add_argument("--cta", default=None, help="call-to-action text in the last seconds")
    g.add_argument("--progress-bar", dest="progress_bar", default="none",
                   choices=["none", "top", "bottom"])
    g.add_argument("--overlays", default=None,
                   help="text/CTA elements: JSON list or @file.json (overlays.py)")
    g.add_argument("--auto-emph", dest="auto_emph", action="store_true",
                   help="automatically highlight key words in the accent color")
    g.add_argument("--beat-sync", dest="beat_sync", action="store_true",
                   help="sync cuts to the music beat")
    g.add_argument("--quality", default="standard", choices=["small", "standard", "high"],
                   help="final file: small size / standard / high quality")

    g = ap.add_argument_group("Publishing")
    g.add_argument("--title", default=None, help="video title (also used for the cover)")
    g.add_argument("--thumb-text", default=None, help="cover text (default: title)")
    g.add_argument("--cover-yt", dest="cover_yt", default=None,
                   help="ready-made 16:9 cover image — instead of the automatic cover")
    g.add_argument("--cover-vertical", dest="cover_vertical", default=None,
                   help="ready-made 9:16 cover image — for Shorts / Reels / TikTok")
    g.add_argument("--cover-intro", dest="cover_intro", type=float, default=0.0,
                   help="show the cover for N seconds at the start (Shorts/Reels cover)")
    g.add_argument("--description", default="", help="for the post text")
    g.add_argument("--hashtags", default="", help="for the post text")
    g.add_argument("--keep", action="store_true")
    return ap


def main():
    args = build_parser().parse_args()
    t_start = time.time()
    for f in args.clips + args.audio + (args.texts or []) + \
            ([args.script] if args.script else []) + ([args.music] if args.music else []) + \
            ([args.logo] if args.logo else []):
        if not os.path.exists(f):
            raise SystemExit(f"[ERROR] File not found: {f}")
    if not re.fullmatch(r"#?[0-9A-Fa-f]{6}", args.accent):
        raise SystemExit("[ERROR] --accent must look like #RRGGBB.")
    accent = "#" + args.accent.lstrip("#").upper()
    seed = args.seed if args.seed is not None else random.randrange(1, 10 ** 6)
    rng = random.Random(seed)
    pace = args.pace if args.seg is None else max(0.5, min(1.6, args.seg / 4.5))

    FPS = args.fps
    cpu = os.cpu_count() or 2
    jobs = args.jobs or max(1, min(6, cpu // 2))
    ff_threads = max(1, cpu // jobs)

    out_abs = os.path.abspath(args.out)
    out_dir = os.path.dirname(out_abs)
    stem = os.path.splitext(os.path.basename(out_abs))[0]
    os.makedirs(out_dir, exist_ok=True)
    # ish papkasi chiqish yonida — flatpak-spawn bilan tizim ffmpeg'i ham ko'radi
    workdir = tempfile.mkdtemp(prefix=".work_", dir=out_dir)
    link_fonts(workdir)

    log(f"\n  MONTAGE {VERSION}")
    st = ffbin.status()
    log(f"  ffmpeg          : {st.get('name')}  (encoder: {st.get('encoder')})")
    for w in st.get("warnings", []):
        log(f"  !  {w}")
    progress(1)

    # ---------------- ovoz ----------------
    target = parse_duration(args.target)
    log(f"  Voice files     : {len(args.audio)}")
    voice = prepare_voice(args.audio, workdir, gap=args.gap, tighten=args.tighten,
                          target=target, max_tempo=args.max_tempo)
    log(f"  Joined voice    : {voice['raw']:.1f}s  ({fmt_time(voice['raw'])})")
    if voice["tightened"] is not None:
        log(f"  Pauses trimmed  : -{voice['raw'] - voice['tightened']:.1f}s  "
            f"-> {fmt_time(voice['tightened'])}")
    if voice["tempo"] > 1.001:
        pct = (voice["tempo"] - 1) * 100
        log(f"  Sped up         : {voice['tempo']:.3f}x  (+{pct:.1f}%)")
        if voice["capped"]:
            log(f"  !  Hit the {args.max_tempo}x limit (needed "
                f"{voice['wanted_tempo']:.2f}x). Video will be {fmt_time(voice['final'])}.")
        elif pct > 12:
            tip = ("enable --tighten to reduce it." if not args.tighten
                   else "increase the target length a little.")
            log(f"  !  +{pct:.0f}% may be noticeable — {tip}")
    total = voice["final"]
    part_starts = [p["start"] / voice["tempo"] for p in voice["parts"]]
    progress(3)

    # ---------------- subtitr matni ----------------
    texts = load_texts(args, len(args.audio))
    uz = SUB.set_language(texts, args.lang)
    has_text = any(t.strip() for t in texts)
    subs = args.subs or ("auto" if (has_text or args.whisper) else "none")
    words = []
    if has_text or args.whisper:
        words = word_timeline(voice, texts, args.whisper, args.whisper_model,
                              "uz" if uz else None)
        if args.auto_emph and words:
            words = SUB.auto_emphasis(words)
        if args.whisper and not words:
            log("  !  faster-whisper is not installed — provide subtitle text "
                "or run:  pip install faster-whisper")
    srt_path = chapters = None
    chapters_text = ""
    if words:
        srt_path = os.path.join(out_dir, f"{stem}.srt")
        n_srt = SUB.write_srt(words, srt_path)
        log(f"  Subtitles       : {len(words)} words, SRT: {n_srt} lines, "
            f"language: {'Uzbek' if uz else 'other'}")
        chapters = SUB.build_chapters(part_starts, texts)
        if chapters:
            chapters_text = "\n".join(f"{SUB.fmt_chapter_time(t)} {name}"
                                      for t, name in chapters)
            with open(os.path.join(out_dir, f"{stem}_boblar.txt"), "w",
                      encoding="utf-8") as f:
                f.write(chapters_text + "\n")
            log(f"  YouTube chapters: {len(chapters)}")
    elif subs != "none":
        log("  Subtitles       : no text given — skipped")
        subs = "none"
    progress(5)

    # ---------------- klip ma'lumotlari ----------------
    clip_infos = [probe(c) for c in args.clips]
    n_clips = len(clip_infos)
    log("")
    for i, ci in enumerate(clip_infos):
        log(f"  Clip {CLIP_LABELS[i % 26]}          : {ci['duration']:.1f}s  "
            f"{ci.get('width')}x{ci.get('height')}  {ci.get('fps', 30):.0f}fps")
    formats = parse_formats(args, clip_infos)
    for f in formats:
        ml = FORMATS[f]["max_len"]
        if ml and total > ml + 0.5:
            log(f"  !  {FORMATS[f]['label']}: video is {fmt_time(total)} — platform "
                f"limit is {fmt_time(ml)}. Reduce the target length.")

    # ---------------- montaj rejasi ----------------
    markers = []
    if args.snap:
        markers = sentence_boundaries(words) if words else []
        markers = sorted(set(round(m, 3) for m in
                             markers + detect_speech_boundaries(voice["path"])))
    if args.beat_sync and args.music:
        beats = detect_beats(args.music, total)
        if beats:
            markers = sorted(set(round(b, 3) for b in beats))
            log(f"  Music beats     : {len(beats)} — cuts follow the rhythm")
        else:
            log("  !  No clear beat found in the music — cutting by sentences")
    main_aspect = ST.aspect_class(FORMATS[formats[0]]["W"], FORMATS[formats[0]]["H"])
    plan = ST.plan_edit(seed, total, clip_infos, part_starts, markers, main_aspect,
                        pack=args.pack, look=args.look, transitions=args.transitions,
                        link=args.link, pace=pace, punch=args.punch, sfx=args.sfx)
    segs = plan["segments"]
    log(f"\n  Edit plan       : {ST.describe(plan)}")
    log(f"  Clips           : {'one clip per voice' if plan['link'] == 'match' else 'mixed'}")

    # kadrlar soni — aniq (to'planib qoladigan yaxlitlash xatosi bo'lmasin)
    total_f = int(round(total * FPS))
    starts_f = [int(round(s["start"] * FPS)) for s in segs] + [total_f]
    for i, s in enumerate(segs):
        s["dur_f"] = max(3, starts_f[i + 1] - starts_f[i])
        s["tail_f"] = int(round(s["tail"] * FPS)) if s["trans"] != "cut" else 0

    # subtitr uslubi
    spec = None
    if subs != "none":
        tmpl = subs if subs in SUB.TEMPLATES else rng.choice(plan["sub_templates"])
        spec = SUB.resolve_spec(tmpl, load_sub_style(args.sub_style), accent, rng)
        log(f"  Subtitle style  : {SUB.TEMPLATES[spec['template']]['label']}, "
            f"font: {spec['font']}, animation: {spec['entrance']}/{spec['word_fx']}")
    else:
        spec = SUB.resolve_spec("karaoke", load_sub_style(args.sub_style), accent, rng)

    # ---------------- audio master ----------------
    # matn / CTA elementlari
    elements = OV.legacy(args.hook, args.hook_dur, args.cta)
    if args.overlays:
        elements += load_sub_style(args.overlays) or []
    elements = [e for e in elements if isinstance(e, dict) and e.get("on", True) is not False]
    ov_sfx = []
    if elements:
        F0 = FORMATS[formats[0]]
        _, _, ov_sfx = OV.render(elements, F0["W"], F0["H"], total, seed,
                                 SUB.normalize_text, SUB.font_safe)
        log(f"  Elements        : {len(elements)} (hook / text / CTA)")
    all_sfx = (plan["sfx"] if args.sfx else []) + (ov_sfx if args.sfx else [])
    master = master_audio(voice["path"], args.music, workdir, total,
                          max(0.0, min(1.0, args.music_volume)), all_sfx)
    if all_sfx:
        log(f"  Sound effects   : {len(all_sfx)} (whoosh / impact / pop)")

    grain = plan["grain"] if args.grain < 0 else args.grain
    letterbox = {"on": True, "off": False}.get(args.letterbox, plan["letterbox"])
    log(f"  Formats         : {', '.join(FORMATS[f]['label'] for f in formats)}")
    log(f"  Parallel render : {jobs} jobs")

    # ---------------- render: o'lcham bo'yicha guruhlab ----------------
    groups = {}
    for f in formats:
        groups.setdefault((FORMATS[f]["W"], FORMATS[f]["H"]), []).append(f)
    outputs = []
    share = 88.0 / len(groups)
    for gi, ((W, H), fmts) in enumerate(groups.items()):
        base_pct = 6 + gi * share
        fits = [choose_fit(c.get("width", W), c.get("height", H), W, H, args.fit)
                for c in clip_infos]
        log(f"\n  == {W}x{H}: {', '.join(FORMATS[f]['label'] for f in fmts)}"
            + ("  (with blurred background)" if "blur" in fits else "") + " ==")
        tag = f"{W}x{H}"
        seg_dir = os.path.join(workdir, f"seg_{tag}")
        os.makedirs(seg_dir, exist_ok=True)
        seg_files = [os.path.join(seg_dir, f"{i:03d}.mp4") for i in range(len(segs))]
        done = [0]

        def task(i):
            s = segs[i]
            render_segment(s, args.clips[s["clip"]], clip_infos[s["clip"]], seg_files[i],
                           s["dur_f"] + s["tail_f"], W, H, FPS, args.smooth,
                           fits[s["clip"]], ff_threads)
            return i

        seg_jobs = mem_jobs(jobs, 0.8)
        if seg_jobs < jobs:
            log(f"  Low memory ({mem_available_gb():.1f} GB free) — {seg_jobs} jobs")
        with ThreadPoolExecutor(max_workers=seg_jobs) as ex:
            futs = [ex.submit(task, i) for i in range(len(segs))]
            for fut in as_completed(futs):
                i = fut.result()
                done[0] += 1
                s = segs[i]
                extra = []
                if s["speed"] < 0.95:
                    extra.append(f"slow {s['speed']:.1f}x")
                if s["reverse"]:
                    extra.append("reverse")
                if s["freeze"]:
                    extra.append("freeze")
                if s["punch"]:
                    extra.append("punch")
                log(f"   [{done[0]:2d}/{len(segs)}]  {CLIP_LABELS[s['clip'] % 26]}  "
                    f"{s['dur']:5.2f}s  {s['motion']['kind']:8s} -> {s['trans']:11s} "
                    f"{', '.join(extra)}")
                progress(base_pct + share * 0.6 * done[0] / len(segs))

        # o'tishlar bilan bo'laklar
        chunks = split_chunks(segs)
        chunk_files = [os.path.join(workdir, f"chunk_{tag}_{k:03d}.mp4")
                       for k in range(len(chunks))]
        log(f"  Building transitions ({len(chunks)} chunks)...")
        ch_jobs = mem_jobs(jobs, 1.5)
        ch_threads = max(1, (os.cpu_count() or 2) // ch_jobs)
        with ThreadPoolExecutor(max_workers=ch_jobs) as ex:
            list(ex.map(lambda k: render_chunk(chunks[k], seg_files, chunk_files[k], FPS,
                                               ch_threads),
                        range(len(chunks))))
        listfile = os.path.join(workdir, f"list_{tag}.txt")
        with open(listfile, "w") as f:
            for c in chunk_files:
                f.write(f"file '{c}'\n")
        progress(base_pct + share * 0.72)

        # har bir platforma uchun yakuniy qatlam
        for fi, fmt in enumerate(fmts):
            F = FORMATS[fmt]
            vf = [ST.LOOKS[plan["look"]]["vf"]]
            if letterbox and W > H:
                bar = int(round((H - W / 2.39) / 2))
                vf.append(f"drawbox=x=0:y=0:w=iw:h={bar}:color=black:t=fill,"
                          f"drawbox=x=0:y=ih-{bar}:w=iw:h={bar}:color=black:t=fill")
            if grain > 0.001:
                vf += [f"noise=alls={max(1, int(grain * 60))}:allf=t+u",
                       "vignette=PI/5:mode=forward"]
            vf.append("tpad=stop_mode=clone:stop_duration=1")
            overlays = dict(total=total)
            if elements:
                overlays["elements"] = elements
            if args.progress_bar != "none":
                overlays["progress"] = dict(position=args.progress_bar, color=spec["hl_color"])
            has_layer = (subs != "none" and words) or len(overlays) > 1
            if has_layer:
                ass_name = f"subs_{fmt}.ass"
                SUB.write_ass(words if subs != "none" else [], os.path.join(workdir, ass_name),
                              W, H, spec, F["safe"], overlays, seed)
                vf.append(f"ass={ass_name}:fontsdir=fonts")
            graph = f"[0:v]{','.join(vf)}[base]"
            inputs = ["-f", "concat", "-safe", "0", "-i", listfile, "-i", master]
            if args.logo:
                inputs += ["-i", os.path.abspath(args.logo)]
                lw = int(W * (0.13 if W > H else 0.16))
                m = int(min(W, H) * 0.035)
                top = m + (int(H * 0.01) if args.progress_bar == "top" else 0)
                pos = {"tr": f"W-w-{m}:{top}", "tl": f"{m}:{top}",
                       "br": f"W-w-{m}:H-h-{m}", "bl": f"{m}:H-h-{m}"}[args.logo_pos]
                graph += (f";[2:v]scale={lw}:-1,format=rgba,colorchannelmixer=aa=0.9[lg];"
                          f"[base][lg]overlay={pos}:format=auto[vout]")
            else:
                graph += ";[base]null[vout]"
            # muqova videoning boshida (Shorts / Reels'da muqova sifatida tanlash uchun)
            cover = (args.cover_vertical or args.cover_yt) if H > W else \
                (args.cover_yt or args.cover_vertical)
            if args.cover_intro > 0 and cover:
                ci = inputs.count("-i")
                inputs += ["-loop", "1", "-t", f"{args.cover_intro + 0.5:.2f}",
                           "-i", os.path.abspath(cover)]
                d = min(args.cover_intro, total / 3)
                graph = graph.replace("[vout]", "[v0]") + (
                    f";[{ci}:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                    f"crop={W}:{H},setsar=1,format=yuv420p[cov];"
                    f"[v0][cov]overlay=0:0:enable='lt(t,{d:.3f})':eof_action=pass[vout]")
            out_path = out_abs if len(formats) == 1 else \
                os.path.join(out_dir, f"{stem}_{fmt}.mp4")
            log(f"  Final pass: {F['label']} (color, grain"
                + (", subtitles" if has_layer else "") + (", logo" if args.logo else "") + ")...")
            run(ff(*inputs, "-filter_complex", graph, "-map", "[vout]", "-map", "1:a",
                   *ffbin.h264("final", big=max(W, H) >= 1920, quality=args.quality), "-pix_fmt", "yuv420p",
                   "-r", str(FPS), "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                   "-t", f"{total:.3f}", "-movflags", "+faststart", out_path),
                cwd=workdir)
            info = probe(out_path)
            outputs.append(dict(format=fmt, label=F["label"], short=F["short"],
                                file=os.path.basename(out_path), width=W, height=H,
                                duration=round(info["duration"], 2),
                                size=os.path.getsize(out_path)))
            log(f"  Done: {os.path.basename(out_path)}  "
                f"{os.path.getsize(out_path) / 1e6:.1f} MB")
            progress(base_pct + share * (0.72 + 0.28 * (fi + 1) / len(fmts)))

    # ---------------- muqova ----------------
    thumbs = []
    thumb_text = args.thumb_text or args.title
    custom = {"yt": args.cover_yt, "vertical": args.cover_vertical}
    for tag, (tw, th, label) in {"yt": (1280, 720, "YouTube cover 1280×720"),
                                 "vertical": (1080, 1920, "Vertical cover 1080×1920")}.items():
        src = custom[tag]
        if src and os.path.exists(src):
            name = f"{stem}_muqova.jpg" if tag == "yt" else f"{stem}_muqova_{tag}.jpg"
            run(ff("-i", os.path.abspath(src), "-vf",
                   f"scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th}",
                   "-frames:v", "1", "-q:v", "2", os.path.join(out_dir, name)))
            thumbs.append(dict(file=name, width=tw, height=th, label=label + " (yours)",
                               custom=True))
            log(f"  Cover           : {name} (your design)")
    if thumb_text:
        c0 = segs[0]["clip"]
        font = spec["font"] if spec else FM.DEFAULT_FONT
        if FM.get(font).name in ("Poppins SemiBold", "Montserrat SemiBold", "Righteous",
                                 "DM Serif Display Regular"):
            font = "Montserrat Black"
        want = []
        if any(FORMATS[f]["W"] > FORMATS[f]["H"] for f in formats):
            want.append((1280, 720, "yt", "YouTube cover 1280×720"))
        if any(FORMATS[f]["H"] > FORMATS[f]["W"] for f in formats):
            want.append((1080, 1920, "vertical", "Vertical cover 1080×1920"))
        if not want:
            want.append((1280, 720, "yt", "YouTube cover 1280×720"))
        for tw, th, tag, label in want:
            name = f"{stem}_muqova.jpg" if tag == "yt" else f"{stem}_muqova_{tag}.jpg"
            if any(t["file"] == name for t in thumbs):
                continue                                   # siz tayyorlagani bor
            make_thumbnail(args.clips[c0], clip_infos[c0], thumb_text,
                           os.path.join(out_dir, name), spec["hl_color"], workdir, font,
                           tw, th, tag)
            thumbs.append(dict(file=name, width=tw, height=th, label=label))
            log(f"  Cover           : {name}")

    thumbs.sort(key=lambda t: 0 if t["width"] > t["height"] else 1)   # YouTube muqovasi birinchi

    # ---------------- post matni ----------------
    post_name = None
    if args.title or args.description or args.hashtags:
        tags = [h if h.startswith("#") else "#" + h
                for h in re.split(r"[,\s]+", args.hashtags or "") if h.strip("#")]
        post = "\n\n".join(x for x in [args.title or "", args.description or "",
                                       chapters_text, " ".join(tags)] if x.strip())
        post_name = f"{stem}_post.txt"
        with open(os.path.join(out_dir, post_name), "w", encoding="utf-8") as f:
            f.write(post + "\n")

    # ---------------- manifest ----------------
    manifest = dict(
        version=VERSION, created=time.strftime("%Y-%m-%d %H:%M:%S"),
        quality=args.quality, elements=len(elements),
        duration=round(total, 2), title=args.title,
        outputs=outputs,
        srt=os.path.basename(srt_path) if srt_path else None,
        chapters=[{"t": round(t, 2), "title": n} for t, n in (chapters or [])],
        chapters_text=chapters_text,
        thumbnail=thumbs[0]["file"] if thumbs else None, thumbnails=thumbs,
        post=post_name,
        subtitles=spec["template"] if subs != "none" else "none", accent=accent,
        style=dict(seed=seed, pack=plan["pack"], pack_label=plan["pack_label"],
                   look=plan["look"], look_label=plan["look_label"], link=plan["link"],
                   letterbox=letterbox, grain=round(grain, 3),
                   sub_template=spec["template"] if subs != "none" else "none",
                   sub_label=(SUB.TEMPLATES[spec["template"]]["label"]
                              if subs != "none" else "No subtitles"),
                   sub_font=spec["font"],
                   transitions=sorted({s["trans"] for s in segs if s["trans"] != "cut"}),
                   summary=ST.describe(plan)),
        voice=dict(files=len(args.audio), raw=round(voice["raw"], 2),
                   tempo=round(voice["tempo"], 4), final=round(total, 2)),
        clips=n_clips, segments=len(segs),
        render_seconds=round(time.time() - t_start),
        encoder=st.get("encoder"),
    )
    man_path = os.path.join(out_dir, f"{stem}.json")
    with open(man_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    if not args.keep:
        shutil.rmtree(workdir, ignore_errors=True)
    else:
        log(f"  Intermediate files: {workdir}")

    progress(100)
    log(f"\n  DONE  (in {fmt_time(time.time() - t_start)})")
    for o in outputs:
        log(f"    {o['file']:32s} {o['duration']:6.1f}s  {o['size'] / 1e6:6.1f} MB")
    if srt_path:
        log(f"    {os.path.basename(srt_path)}")
    for t in thumbs:
        log(f"    {t['file']}")
    log(f"    {os.path.basename(man_path)}")
    log(f"\n  Seed: {seed}  — to reproduce this exact edit:  --seed {seed}")
    if chapters_text:
        log("\n  Chapters for the YouTube description:\n" +
            "\n".join("    " + l for l in chapters_text.split("\n")))


if __name__ == "__main__":
    main()
