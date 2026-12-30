# -*- coding: utf-8 -*-
"""
ffbin.py — to'g'ri ffmpeg'ni topish.

Muammo: bir kompyuterda bir nechta ffmpeg bo'lishi mumkin va ularning
imkoniyatlari har xil. Masalan Fedora + VS Code (Flatpak):
  * Flatpak ichidagi ffmpeg — libx264 bor, lekin libass (subtitr) YO'Q
    ->  "No option name near 'subs.ass:fontsdir=fonts'"
  * Tizimdagi ffmpeg-free  — libass bor, lekin libx264 YO'Q
    ->  "Unknown encoder 'libx264'"

Shuning uchun har bir nomzod tekshiriladi va eng yaxshisi tanlanadi:
subtitr (ass) majburiy, H.264 enkoderlardan eng yaxshisi (libx264 > libopenh264).
Qo'lda tanlash:  MONTAJ_FFMPEG=/yo'l/ffmpeg  (yoki "host")
"""

import os
import shutil
import subprocess

REQUIRED_FILTERS = ("ass", "zoompan", "xfade", "drawtext")
ENCODER_RANK = ("libx264", "libopenh264")

_SEL = None


def _in_flatpak():
    return os.path.exists("/.flatpak-info") or bool(os.environ.get("FLATPAK_ID"))


def _candidates():
    env = os.environ.get("MONTAJ_FFMPEG", "").strip()
    out = []
    if env and env != "host":
        probe = os.path.join(os.path.dirname(env), "ffprobe")
        out.append(("MONTAJ_FFMPEG", [env], [probe if os.path.exists(probe) else "ffprobe"]))
    if _in_flatpak() and shutil.which("flatpak-spawn"):
        # --watch-bus: bizning jarayon to'xtasa (To'xtatish tugmasi), tizimdagi
        # ffmpeg ham to'xtaydi
        out.append(("tizim (flatpak-spawn --host)",
                    ["flatpak-spawn", "--host", "--watch-bus", "ffmpeg"],
                    ["flatpak-spawn", "--host", "--watch-bus", "ffprobe"]))
    if env != "host":
        p = shutil.which("ffmpeg")
        if p:
            q = shutil.which("ffprobe") or "ffprobe"
            out.append((p, [p], [q]))
    return out


def _caps(cmd):
    try:
        f = subprocess.run(cmd + ["-hide_banner", "-filters"], capture_output=True,
                           text=True, timeout=30).stdout
        e = subprocess.run(cmd + ["-hide_banner", "-encoders"], capture_output=True,
                           text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    filters = {ln.split()[1] for ln in f.splitlines()
               if len(ln.split()) > 2 and ln.startswith(" ")}
    encoders = {ln.split()[1] for ln in e.splitlines()
                if len(ln.split()) > 2 and ln.startswith(" ")}
    if not filters:
        return None
    return filters, encoders


def select():
    """Eng yaxshi ffmpeg'ni tanlaydi (bir marta, keyin keshdan)."""
    global _SEL
    if _SEL is not None:
        return _SEL
    best = None
    tried = []
    for name, ff, fp in _candidates():
        caps = _caps(ff)
        if not caps:
            tried.append(dict(name=name, ok=False))
            continue
        filters, encoders = caps
        enc = next((x for x in ENCODER_RANK if x in encoders), None)
        missing = [x for x in REQUIRED_FILTERS if x not in filters]
        score = (0 if missing else 100) + (20 if enc == "libx264" else 8 if enc else 0)
        info = dict(name=name, ffmpeg=ff, ffprobe=fp, filters=filters, encoders=encoders,
                    encoder=enc, missing=missing, score=score, ok=True)
        tried.append(info)
        if best is None or score > best["score"]:
            best = info
    if best is None:
        raise SystemExit("[ERROR] ffmpeg not found.\n"
                         "  Fedora: sudo dnf install ffmpeg-free  (or RPM Fusion ffmpeg)\n"
                         "  Ubuntu: sudo apt install ffmpeg")
    best["tried"] = [dict(name=t["name"], score=t.get("score", 0), encoder=t.get("encoder"),
                          missing=t.get("missing")) for t in tried]
    _SEL = best
    return best


def ffmpeg():
    return list(select()["ffmpeg"])


def ffprobe():
    return list(select()["ffprobe"])


def has_filter(name):
    return name in select()["filters"]


def h264(kind="final", big=False, quality="standard"):
    """
    H.264 enkoder sozlamalari.
      kind="inter" — oraliq fayllar (yuqori sifat, tez)
      kind="final" — yakuniy video (platformalar uchun)
      quality      — small (kichik hajm) | standard | high
    """
    enc = select()["encoder"]
    q = quality if quality in ("small", "standard", "high") else "standard"
    if enc == "libx264":
        if kind == "inter":
            return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14"]
        crf = {"small": "23", "standard": "19", "high": "17"}[q]
        mr = {"small": ("6M", "5M"), "standard": ("18M", "13M"), "high": ("28M", "20M")}[q]
        return ["-c:v", "libx264", "-preset", "medium", "-crf", crf,
                "-profile:v", "high", "-maxrate", mr[0] if big else mr[1],
                "-bufsize", "26M"]
    if enc == "libopenh264":
        if kind == "inter":
            return ["-c:v", "libopenh264", "-b:v", "40M"]
        br = {"small": (5, 3.5), "standard": (10, 7), "high": (16, 11)}[q]
        b = br[0] if big else br[1]
        return ["-c:v", "libopenh264", "-b:v", f"{b}M", "-maxrate", f"{b * 1.4:.0f}M"]
    raise SystemExit("[ERROR] ffmpeg has no H.264 encoder (libx264 / libopenh264).\n" + advice())


def advice():
    return ("  Best fix — full ffmpeg (RPM Fusion):\n"
            "    sudo dnf install https://mirrors.rpmfusion.org/free/fedora/"
            "rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm\n"
            "    sudo dnf swap ffmpeg-free ffmpeg --allowerasing")


def status():
    """Interfeys va jurnal uchun qisqa holat."""
    try:
        s = select()
    except SystemExit as e:
        return dict(ok=False, error=str(e))
    warn = []
    if s["missing"]:
        warn.append("missing in ffmpeg: " + ", ".join(s["missing"]) +
                    " — subtitles will not work.")
    if s["encoder"] != "libx264":
        warn.append("libx264 missing — using libopenh264 (slightly lower quality). "
                    "Installing full ffmpeg is recommended.")
    return dict(ok=not s["missing"] and bool(s["encoder"]), name=s["name"],
                encoder=s["encoder"], missing=s["missing"], warnings=warn,
                advice=advice() if warn else "")
