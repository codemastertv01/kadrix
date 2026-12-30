#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py — Montaj Pro Studio: server (API) va loyihalar.

Har bir loyiha diskda saqlanadi:  ishlar/<id>/project.json
  * fayllar (videolar, ovozlar, musiqa, logo) — tartibi bilan
  * interfeysdagi BARCHA sozlamalar (matnlar, subtitr, elementlar ...)
  * variantlar (har bir render): runs/<n>/  — natija + run.json
Sahifa yangilansa yoki server qayta ishga tushsa ham hammasi tiklanadi.
project.json yo'q eski papkalar avtomatik import qilinadi.

Renderlar navbat bilan bajariladi (kompyuter bitta og'ir ishni tezroq tugatadi).

Ishga tushirish:   python3 app.py
Brauzerda:         http://localhost:8001
"""

import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ffbin                            # noqa: E402
import fontmetrics as FM                # noqa: E402
import montaj as M                      # noqa: E402
import overlays as OV                   # noqa: E402
import styles as ST                     # noqa: E402
import subtitles as SUB                 # noqa: E402``
import youtube as YT                    # noqa: E402

MONTAJ = os.path.join(HERE, "montaj.py")
FONTS_DIR = os.path.join(HERE, "fonts")
WORK = os.path.join(HERE, "ishlar")
HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8001"))
DESIGNS_DIR = os.path.join(HERE, "designs")
FIELDS = ("clips", "voices", "music", "logo", "images")
COVER_KINDS = {"yt": (1280, 720), "vertical": (1080, 1920)}

os.makedirs(WORK, exist_ok=True)
PROJ = {}                     # id -> loyiha (xotirada, diskdan yuklangan)
LOCK = threading.RLock()
QUEUE = []                    # (project_id, run_n)
QCOND = threading.Condition(LOCK)
LIVE = {}                     # (pid, n) -> {"proc", "log", "progress", "phase"}
AUTH = {"state": "idle", "channel": None, "error": None, "url": None}


# ---------------------------------------------------------------------------
# Loyihalar — disk bilan ishlash
# ---------------------------------------------------------------------------
def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def pdir(pid):
    return os.path.join(WORK, pid)


def save_project(p):
    p["updated"] = now()
    path = os.path.join(pdir(p["id"]), "project.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def save_run(p, r):
    d = os.path.join(pdir(p["id"]), r["dir"])
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "run.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in r.items() if k != "manifest"}, f, ensure_ascii=False)


def _file_entry(name, path):
    return {"id": uuid.uuid4().hex[:10], "name": name, "file": os.path.basename(path),
            "size": os.path.getsize(path) if os.path.exists(path) else 0}


def import_legacy(pid):
    """project.json yo'q papkani (eski ish) loyihaga aylantirish."""
    d = pdir(pid)
    files = {f: [] for f in FIELDS}
    for fn in sorted(os.listdir(d)):
        m = re.match(r"^(clips|voices|music|logo)_(\d{3})_(.+)$", fn)
        if m:
            files[m.group(1)].append(_file_entry(m.group(3), os.path.join(d, fn)))
    if not files["clips"] and not files["voices"]:
        return None
    runs = []
    cand = []
    if os.path.isdir(os.path.join(d, "runs")):
        cand += [f"runs/{x}" for x in sorted(os.listdir(os.path.join(d, "runs")),
                                             key=lambda x: int(x) if x.isdigit() else 0)]
    if os.path.isdir(os.path.join(d, "out")):
        cand.insert(0, "out")
    texts = []
    for rd in cand:
        full = os.path.join(d, rd)
        man = os.path.join(full, "montaj.json")
        st = "done" if os.path.exists(man) else "error"
        r = {"n": len(runs) + 1, "dir": rd, "state": st, "created": time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(full)))}
        runs.append(r)
        tx = sorted(x for x in os.listdir(full) if re.match(r"text_\d+\.txt$", x))
        if tx:
            texts = [open(os.path.join(full, x), encoding="utf-8").read() for x in tx]
    if not texts:
        tx = sorted(x for x in os.listdir(d) if re.match(r"text_\d+\.txt$", x))
        texts = [open(os.path.join(d, x), encoding="utf-8").read() for x in tx]
    created = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getctime(d)))
    p = {"id": pid, "name": f"Project {created[:16]}", "created": created, "updated": created,
         "files": files, "state": {"texts": texts}, "runs": runs}
    save_project(p)
    return p


def load_all():
    with LOCK:
        for pid in sorted(os.listdir(WORK)):
            if pid in PROJ or not os.path.isdir(pdir(pid)):
                continue
            path = os.path.join(pdir(pid), "project.json")
            try:
                if os.path.exists(path):
                    with open(path, encoding="utf-8") as f:
                        p = json.load(f)
                else:
                    p = import_legacy(pid)
            except Exception as e:
                print(f"  !  {pid}: could not read ({e})")
                continue
            if not p:
                continue
            for r in p.get("runs", []):
                if r.get("state") in ("running", "queued", "new"):
                    r["state"] = "interrupted"       # server o'chib qolgan
            PROJ[pid] = p


def get_project(pid):
    with LOCK:
        if pid not in PROJ:
            load_all()
        return PROJ.get(pid)


def run_manifest(p, r):
    path = os.path.join(pdir(p["id"]), r["dir"], "montaj.json")
    if r.get("state") == "done" and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    return None


def project_summary(p):
    thumb = None
    last_done = None
    for r in reversed(p.get("runs", [])):
        if r.get("state") == "done":
            m = run_manifest(p, r)
            if m:
                last_done = r["n"]
                ths = m.get("thumbnails") or ([{"file": m["thumbnail"]}] if m.get("thumbnail") else [])
                if ths:
                    thumb = f"/file/{p['id']}/{r['n']}/{ths[-1]['file']}"
                break
    cov = (p.get("covers") or {}).get("yt") or (p.get("covers") or {}).get("vertical")
    if cov:
        kind = "yt" if (p.get("covers") or {}).get("yt") else "vertical"
        thumb = f"/cover/{p['id']}/{kind}?v={cov.get('updated', '')}"
    clip0 = p["files"]["clips"][0]["id"] if p["files"].get("clips") else None
    return dict(id=p["id"], name=p["name"], created=p.get("created"), updated=p.get("updated"),
                clips=len(p["files"].get("clips", [])), voices=len(p["files"].get("voices", [])),
                runs=len(p.get("runs", [])), done=sum(1 for r in p.get("runs", []) if r.get("state") == "done"),
                thumb=thumb, clip0=f"/media/{p['id']}/{clip0}" if clip0 else None,
                last_done=last_done)


def project_full(p):
    out = dict(p)
    runs = []
    for r in p.get("runs", []):
        rr = dict(r)
        rr.pop("opts", None)
        rr["manifest"] = run_manifest(p, r)
        live = LIVE.get((p["id"], r["n"]))
        if live:
            rr["progress"] = live["progress"]
            rr["phase"] = live["phase"]
        runs.append(rr)
    out["runs"] = runs
    return out


def new_project(name=None, state=None):
    pid = uuid.uuid4().hex[:12]
    os.makedirs(pdir(pid), exist_ok=True)
    p = {"id": pid, "name": name or f"Project {now()[:16]}", "created": now(), "updated": now(),
         "files": {f: [] for f in FIELDS}, "state": state or {}, "runs": []}
    with LOCK:
        PROJ[pid] = p
        save_project(p)
    return p


def file_path(p, field, fid):
    for f in p["files"].get(field, []):
        if f["id"] == fid:
            return os.path.join(pdir(p["id"]), f["file"])
    return None


# ---------------------------------------------------------------------------
# Render buyrug'i
# ---------------------------------------------------------------------------
def _num(v, lo, hi, default):
    try:
        return min(hi, max(lo, float(v)))
    except (TypeError, ValueError):
        return default


def build_cmd(p, r, o):
    d = os.path.join(pdir(p["id"]), r["dir"])
    base = pdir(p["id"])
    clips = [os.path.join(base, f["file"]) for f in p["files"].get("clips", [])]
    voices = [os.path.join(base, f["file"]) for f in p["files"].get("voices", [])]
    cmd = [sys.executable, "-u", MONTAJ, "--clips", *clips, "--audio", *voices,
           "--out", os.path.join(d, "montaj.mp4")]

    texts = o.get("texts") or []
    if any((t or "").strip() for t in texts):
        paths = []
        for i in range(len(voices)):
            path = os.path.join(d, f"text_{i:02d}.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write((texts[i] if i < len(texts) else "") or "")
            paths.append(path)
        cmd += ["--texts", *paths]

    fmts = [f for f in o.get("formats", []) if f in M.FORMATS or f == "auto"]
    cmd += ["--formats", ",".join(fmts or ["auto"])]

    subs = o.get("subs", "auto")
    if subs in SUB.TEMPLATES or subs in ("auto", "none"):
        cmd += ["--subs", subs]
    ov = {k: v for k, v in (o.get("subOv") or o.get("sub_style") or {}).items()
          if k in SUB.SPEC_KEYS}
    if ov.get("font") and ov["font"] not in FM.load_all():
        ov.pop("font")
    if ov:
        cmd += ["--sub-style", json.dumps(ov, ensure_ascii=False)]
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", o.get("accent") or ""):
        cmd += ["--accent", o["accent"]]
    if o.get("lang") in ("uz", "other"):
        cmd += ["--lang", o["lang"]]
    if o.get("auto_emph"):
        cmd.append("--auto-emph")

    if str(o.get("seed", "")).isdigit():
        cmd += ["--seed", str(int(o["seed"]))]
    if o.get("pack") in ST.PACKS:
        cmd += ["--pack", o["pack"]]
    if o.get("look") in ST.LOOKS:
        cmd += ["--look", o["look"]]
    if o.get("transitions") in ST.TRANSITION_LEVELS:
        cmd += ["--transitions", o["transitions"]]
    if o.get("link") in ("match", "mix"):
        cmd += ["--link", o["link"]]
    cmd += ["--pace", f"{_num(o.get('pace'), 0.5, 1.6, 1.0):.2f}"]
    if o.get("grain") not in (None, "", "auto"):
        cmd += ["--grain", f"{_num(o.get('grain'), 0, 0.5, 0.08):.3f}"]
    if o.get("letterbox") in ("on", "off"):
        cmd += ["--letterbox", o["letterbox"]]
    if o.get("fit") in ("cover", "blur"):
        cmd += ["--fit", o["fit"]]
    if str(o.get("fps")) in ("24", "25", "30", "60"):
        cmd += ["--fps", str(o["fps"])]
    if o.get("quality") in ("small", "standard", "high"):
        cmd += ["--quality", o["quality"]]
    for flag in ("tighten", "smooth"):
        if o.get(flag):
            cmd.append("--" + flag)
    if o.get("sfx") is False:
        cmd.append("--no-sfx")
    if o.get("punch") is False:
        cmd.append("--no-punch")
    if o.get("target"):
        cmd += ["--target", str(o["target"])]
    cmd += ["--max-tempo", f"{_num(o.get('max_tempo'), 1.0, 1.5, 1.25):.2f}"]

    music = p["files"].get("music", [])
    if music:
        cmd += ["--music", os.path.join(base, music[-1]["file"]),
                "--music-volume", f"{_num(o.get('music_volume'), 0, 1, 0.18):.2f}"]
        if o.get("beat_sync"):
            cmd.append("--beat-sync")
    logo = p["files"].get("logo", [])
    if logo and o.get("logo_on", True):
        cmd += ["--logo", os.path.join(base, logo[-1]["file"])]
        if o.get("logo_pos") in ("tr", "tl", "br", "bl"):
            cmd += ["--logo-pos", o["logo_pos"]]

    title = (o.get("title") or "").strip()
    els = []
    for e in o.get("elements") or []:
        if not isinstance(e, dict) or e.get("on") is False:
            continue
        e = dict(e)
        if not (e.get("text") or "").strip() and e.get("kind", "text") == "text" and title:
            e["text"] = title                        # bo'sh hook — video sarlavhasi
        els.append(e)
    if els:
        path = os.path.join(d, "overlays.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(els, f, ensure_ascii=False)
        cmd += ["--overlays", "@" + path]
    if o.get("progress") in ("top", "bottom"):
        cmd += ["--progress-bar", o["progress"]]

    covers = p.get("covers") or {}
    cov = o.get("cover") or {}
    if cov.get("use", True):
        for kind, flag in (("yt", "--cover-yt"), ("vertical", "--cover-vertical")):
            c = covers.get(kind)
            if c and os.path.exists(os.path.join(base, c["file"])):
                cmd += [flag, os.path.join(base, c["file"])]
        if covers and _num(cov.get("intro"), 0, 2, 0) > 0:
            cmd += ["--cover-intro", f"{_num(cov.get('intro'), 0, 2, 0):.2f}"]

    for key, flag in (("title", "--title"), ("thumb_text", "--thumb-text"),
                      ("description", "--description"), ("hashtags", "--hashtags")):
        if (o.get(key) or "").strip():
            cmd += [flag, o[key].strip()]
    return cmd


# ---------------------------------------------------------------------------
# Navbat va render
# ---------------------------------------------------------------------------
def worker():
    while True:
        with QCOND:
            while not QUEUE:
                QCOND.wait()
            pid, n = QUEUE.pop(0)
        p = get_project(pid)
        if not p:
            continue
        r = next((x for x in p["runs"] if x["n"] == n), None)
        if not r or r.get("state") != "queued":
            continue
        execute(p, r)


def execute(p, r):
    key = (p["id"], r["n"])
    live = {"log": [], "progress": 0.0, "phase": "Starting…", "proc": None}
    LIVE[key] = live
    r.update(state="running", started=time.time())
    save_project(p)
    o = r.get("opts") or {}
    if not p["files"].get("clips") or not p["files"].get("voices"):
        live["log"].append("[ERROR] At least 1 video and 1 voice are required.")
        r["state"] = "error"
        finish(p, r, live)
        return
    try:
        cmd = build_cmd(p, r, o)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1, start_new_session=True)
        live["proc"] = proc
        for line in proc.stdout:
            line = line.rstrip("\n")
            m = re.match(r"PROGRESS ([0-9.]+)", line)
            if m:
                live["progress"] = float(m.group(1))
                continue
            if line.strip():
                live["log"].append(line)
                if not line.startswith("   ["):
                    live["phase"] = line.strip()[:110]
                m = re.search(r"Seed: (\d+)", line)
                if m:
                    r["seed"] = int(m.group(1))
            if len(live["log"]) > 800:
                del live["log"][:200]
        proc.wait()
        code = proc.returncode
    except Exception as e:
        live["log"].append(f"[ERROR] {e}")
        code = -1
    man = os.path.join(pdir(p["id"]), r["dir"], "montaj.json")
    if r.get("cancelled"):
        r["state"] = "cancelled"
    elif code == 0 and os.path.exists(man):
        r["state"] = "done"
        try:
            with open(man, encoding="utf-8") as f:
                m = json.load(f)
            r["seed"] = m.get("style", {}).get("seed", r.get("seed"))
            r["summary"] = m.get("style", {}).get("summary")
        except Exception:
            pass
    else:
        r["state"] = "error"
        live["log"].append(f"[ERROR] Render did not finish (code {code}).")
    r["elapsed"] = round(time.time() - r["started"])
    finish(p, r, live)
    yt = (o.get("youtube") or {})
    mode = yt.get("mode") or ("auto" if yt.get("auto") else "off")
    if r["state"] == "done" and mode == "auto" and yt_ready():
        start_youtube_upload(p, r, yt)
    elif r["state"] == "done" and mode in ("ask", "auto"):
        # foydalanuvchidan "YouTube'ga jo'natishga rozimisiz?" deb so'raladi —
        # holat diskda saqlanadi, sahifa yangilansa ham so'rov yo'qolmaydi
        r["yt"] = {"state": "pending"}
        with LOCK:
            save_project(p)


def finish(p, r, live):
    r["log"] = live["log"][-400:]
    live["proc"] = None
    with LOCK:
        save_run(p, r)
        save_project(p)


def enqueue(p, opts, count=1):
    ns = []
    with QCOND:
        for k in range(count):
            n = max([x["n"] for x in p["runs"]] + [0]) + 1
            o = dict(opts)
            if k > 0:
                o.pop("seed", None)                   # har bir qo'shimcha variant — yangi seed
            r = {"n": n, "dir": f"runs/{n}", "state": "queued", "created": now(), "opts": o,
                 "label": opts.get("label") or ""}
            p["runs"].append(r)
            os.makedirs(os.path.join(pdir(p["id"]), r["dir"]), exist_ok=True)
            QUEUE.append((p["id"], n))
            ns.append(n)
        save_project(p)
        QCOND.notify_all()
    return ns


def queue_info(pid, n):
    try:
        return QUEUE.index((pid, n)) + 1
    except ValueError:
        return 0


def yt_ready():
    st = YT.status()
    return st["libs"] and st["secret"] and (st["token"] or AUTH.get("state") == "ok")


def start_youtube_upload(p, r, meta):
    yt = r.setdefault("yt", {})
    if yt.get("state") == "uploading":
        return False
    r["yt"] = {"state": "uploading", "progress": 0.0, "log": [], "started": now()}
    with LOCK:
        save_project(p)

    def work():
        y = r["yt"]
        try:
            res = YT.upload_from_manifest(
                os.path.join(pdir(p["id"]), r["dir"], "montaj.json"),
                fmt=meta.get("format"),
                log=lambda m: y["log"].append(m),
                on_progress=lambda pr: y.update(progress=pr),
                title=meta.get("title"),
                description=meta.get("description", ""),
                tags=meta.get("tags", ""),
                hashtags=[h for h in re.split(r"[,\s]+", meta.get("hashtags", "")) if h],
                category=meta.get("category", "27"),
                privacy=meta.get("privacy", "private"),
                publish_at=YT.parse_publish_at(meta.get("publish_at")),
                made_for_kids=bool(meta.get("kids")),
                synthetic=bool(meta.get("synthetic")),
                language=meta.get("language") or "uz",
                youtube=YT.get_service(interactive=False, log=lambda m: y["log"].append(m)),
            )
            y.update(state="done", progress=100.0, uploaded=now(), **res)
        except Exception as e:
            y.update(state="error", error=str(e))
        with LOCK:
            save_project(p)

    threading.Thread(target=work, daemon=True).start()
    return True


def start_auth():
    if AUTH["state"] == "running":
        return

    def work():
        AUTH.update(state="running", error=None, url=None)
        try:
            yt = YT.get_service(interactive=True, log=lambda m: None,
                                on_url=lambda u: AUTH.update(url=u))
            AUTH.update(state="ok", channel=YT.channel_info(yt), url=None)
        except Exception as e:
            AUTH.update(state="error", error=str(e))

    threading.Thread(target=work, daemon=True).start()


def config():
    tmpl = {}
    for k in SUB.TEMPLATE_ORDER:
        spec = SUB.resolve_spec(k, accent="#FFD400")
        spec.update(label=SUB.TEMPLATES[k]["label"], desc=SUB.TEMPLATES[k]["desc"])
        spec["hl_color"] = None
        tmpl[k] = spec
    return {
        "version": M.VERSION,
        "formats": [dict(id=k, label=v["label"], short=v["short"], w=v["W"], h=v["H"],
                         safe=v["safe"], max_len=v["max_len"],
                         aspect=ST.aspect_class(v["W"], v["H"]))
                    for k, v in M.FORMATS.items() if k != "custom"],
        "packs": [dict(id=k, label=ST.PACKS[k]["label"], desc=ST.PACKS[k]["desc"],
                       seg=ST.PACKS[k]["seg"]) for k in ST.PACK_ORDER],
        "looks": [dict(id=k, label=v["label"], css=v["css"]) for k, v in ST.LOOKS.items()],
        "templates": tmpl, "template_order": SUB.TEMPLATE_ORDER,
        "entrances": SUB.ENTRANCES, "word_fx": SUB.WORD_FX,
        "overlays": OV.catalog(),
        "fonts": FM.catalog(),
        "categories": [[k, v] for k, v in YT.CATEGORIES.items()],   # tartib saqlansin
        "youtube": dict(YT.status(), auth=AUTH),
        "ffmpeg": ffbin.status(),
        "studio_url": os.environ.get("KADRIX_STUDIO_URL", ""),
    }


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # ------------------------------------------------------------ GET
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        arg = lambda k, d="": q.get(k, [d])[0]
        try:
            if u.path in ("/", "/index.html"):
                with open(os.path.join(HERE, "ui.html"), encoding="utf-8") as f:
                    return self._send(200, f.read().encode("utf-8"), "text/html; charset=utf-8",
                                      {"Cache-Control": "no-store"})
            if u.path in ("/montaj_20.html", "/designs"):
                with open(os.path.join(HERE, "montaj_20.html"), encoding="utf-8") as f:
                    return self._send(200, f.read().encode("utf-8"), "text/html; charset=utf-8",
                                      {"Cache-Control": "no-store"})
            if u.path == "/api/designs":
                return self._json(200, {"designs": list_designs()})
            if u.path == "/api/config":
                return self._json(200, config())
            if u.path == "/api/projects":
                load_all()
                items = sorted((project_summary(p) for p in PROJ.values()),
                               key=lambda x: x["updated"] or "", reverse=True)
                return self._json(200, {"projects": items})
            if u.path == "/api/project":
                p = get_project(arg("id"))
                if not p:
                    return self._json(404, {"error": "project not found"})
                return self._json(200, project_full(p))
            if u.path == "/api/status":
                p = get_project(arg("id"))
                if not p:
                    return self._json(404, {"error": "not found"})
                n = int(arg("run", "0") or 0)
                r = next((x for x in p["runs"] if x["n"] == n), None)
                if not r:
                    return self._json(404, {"error": "variant not found"})
                since = int(arg("since", "0") or 0)
                live = LIVE.get((p["id"], n))
                log = live["log"] if live and r["state"] == "running" else r.get("log", [])
                yt = {k: v for k, v in (r.get("yt") or {}).items() if k != "log"}
                yt["log"] = (r.get("yt") or {}).get("log", [])[-8:]
                return self._json(200, {
                    "run": n, "state": r["state"],
                    "progress": round(live["progress"] if live else (100 if r["state"] == "done" else 0), 1),
                    "phase": live["phase"] if live else "", "log": log[since:], "total": len(log),
                    "queue": queue_info(p["id"], n), "manifest": run_manifest(p, r),
                    "elapsed": r.get("elapsed"), "seed": r.get("seed"), "yt": yt})
            if u.path == "/api/run/opts":
                p = get_project(arg("id"))
                r = next((x for x in (p or {}).get("runs", []) if str(x["n"]) == arg("run")), None)
                if not r:
                    return self._json(404, {"error": "not found"})
                return self._json(200, {"opts": r.get("opts") or {}, "seed": r.get("seed")})
            m = re.match(r"^/ui/([a-z0-9_.-]+\.(?:woff2|css|svg))$", u.path)
            if m:   # Kadrix shell assets (fonts, logo)
                ctype = {"woff2": "font/woff2", "css": "text/css", "svg": "image/svg+xml"}[m.group(1).rsplit(".", 1)[1]]
                with open(os.path.join(HERE, "ui", m.group(1)), "rb") as f:
                    return self._send(200, f.read(), ctype, {"Cache-Control": "max-age=86400"})
            if u.path == "/cover.js":
                with open(os.path.join(HERE, "cover.js"), encoding="utf-8") as f:
                    return self._send(200, f.read().encode("utf-8"),
                                      "application/javascript; charset=utf-8",
                                      {"Cache-Control": "no-store"})
            m = re.match(r"^/cover/([0-9a-f]{12})/(yt|vertical)$", u.path)
            if m:
                p = get_project(m.group(1))
                c = ((p or {}).get("covers") or {}).get(m.group(2))
                return self._file(os.path.join(pdir(p["id"]), c["file"]) if c else "")
            m = re.match(r"^/media/([0-9a-f]{12})/([0-9a-f]{10})$", u.path)
            if m:
                p = get_project(m.group(1))
                path = None
                for field in FIELDS:
                    path = path or (file_path(p, field, m.group(2)) if p else None)
                return self._file(path or "", cache=True)
            m = re.match(r"^/file/([0-9a-f]{12})/(\d+)/([^/]+)$", u.path)
            if m:
                p = get_project(m.group(1))
                r = next((x for x in (p or {}).get("runs", []) if x["n"] == int(m.group(2))), None)
                if not r:
                    return self._send(404, b"", "text/plain")
                name = os.path.basename(unquote(m.group(3)))
                return self._file(os.path.join(pdir(p["id"]), r["dir"], name), download="dl" in q)
            m = re.match(r"^/fonts/([A-Za-z0-9._ -]+\.(?:ttf|otf))$", unquote(u.path))
            if m:
                return self._file(os.path.join(FONTS_DIR, m.group(1)), cache=True)
            return self._send(404, b"404", "text/plain")
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ------------------------------------------------------------ POST
    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        length = int(self.headers.get("Content-Length", "0") or 0)
        try:
            return self._post(u, q, length)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _post(self, u, q, length):
        arg = lambda k, d="": q.get(k, [d])[0]
        if u.path == "/api/upload":
            p = get_project(arg("id"))
            field = arg("field")
            if not p or field not in FIELDS:
                self._drain(length)
                return self._json(400, {"error": "bad request"})
            name = os.path.basename(arg("name", "fayl"))
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)[-80:] or "fayl"
            token = arg("upload")
            if token:   # chunked upload (proxies/tunnels cap one request at ~100 MB)
                if not re.fullmatch(r"[A-Za-z0-9]{8,40}", token):
                    self._drain(length)
                    return self._json(400, {"error": "bad upload id"})
                part_path = os.path.join(pdir(p["id"]), f".up_{token}")
                with open(part_path, "ab" if int(arg("part", "0") or 0) > 0 else "wb") as f:
                    remaining = length
                    while remaining > 0:
                        chunk = self.rfile.read(min(1 << 20, remaining))
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                if arg("last") != "1":
                    return self._json(200, {"ok": True})
            with LOCK:
                used = [int(m.group(1)) for x in os.listdir(pdir(p["id"]))
                        for m in [re.match(field + r"_(\d+)_", x)] if m]
                idx = max(used + [-1]) + 1                 # o'chirilganlar o'rnini egallamaydi
                path = os.path.join(pdir(p["id"]), f"{field}_{idx:03d}_{safe}")
            if token:
                os.replace(part_path, path)
            else:
                self._save_body(path, length)
            entry = _file_entry(name, path)
            with LOCK:
                if field in ("music", "logo"):
                    for old in p["files"][field]:
                        try:
                            os.remove(os.path.join(pdir(p["id"]), old["file"]))
                        except OSError:
                            pass
                    p["files"][field] = []
                p["files"][field].append(entry)
                save_project(p)
            return self._json(200, {"file": entry})

        if u.path == "/api/cover":
            p = get_project(arg("id"))
            kind = arg("kind")
            if not p or kind not in COVER_KINDS or length > 15 * 1024 * 1024:
                self._drain(length)
                return self._json(400, {"error": "bad request"})
            name = f"cover_{kind}.jpg"
            self._save_body(os.path.join(pdir(p["id"]), name), length)
            with LOCK:
                p.setdefault("covers", {})[kind] = {"file": name, "updated": now(),
                                                    "size": length}
                save_project(p)
            return self._json(200, {"ok": True, "cover": p["covers"][kind]})

        if u.path == "/api/font":
            name = os.path.basename(arg("name", "font.ttf"))
            name = re.sub(r"[^A-Za-z0-9._-]", "_", name)[-80:]
            if not name.lower().endswith((".ttf", ".otf")) or length > 30 * 1024 * 1024:
                self._drain(length)
                return self._json(400, {"error": "only .ttf or .otf"})
            tmp = os.path.join(FONTS_DIR, ".upload_" + name)
            self._save_body(tmp, length)
            try:
                font = FM.Font(tmp)
            except Exception:
                os.remove(tmp)
                return self._json(400, {"error": "could not read the font file"})
            os.replace(tmp, os.path.join(FONTS_DIR, name))
            FM._CACHE.clear()
            return self._json(200, {"ok": True, "name": font.name, "fonts": FM.catalog()})

        # MUHIM: tanani har doim to'liq o'qish — aks holda keep-alive ulanishida
        # qolgan baytlar keyingi so'rovni buzadi
        body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        try:
            data = json.loads(body or "{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "invalid JSON"})

        if u.path == "/api/project/new":
            p = new_project(data.get("name"), data.get("state"))
            return self._json(200, project_full(p))

        if u.path == "/api/designs/save":
            items = data.get("designs") if isinstance(data.get("designs"), list) else [data.get("design")]
            try:
                saved = [save_design(d) for d in items]
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            return self._json(200, {"saved": saved})
        if u.path == "/api/designs/delete":
            path = os.path.join(DESIGNS_DIR, "custom", os.path.basename(str(data.get("id", ""))) + ".json")
            if not os.path.isfile(path):
                return self._json(404, {"error": "only your own (custom) designs can be deleted"})
            os.remove(path)
            return self._json(200, {"ok": True})

        if u.path == "/api/youtube/auth":
            if not YT.libs_available():
                return self._json(400, {"error": "Libraries are not installed"})
            if not os.path.exists(YT.CLIENT_SECRET):
                return self._json(400, {"error": "client_secret.json not found — see README.md, “Connecting YouTube”"})
            start_auth()
            return self._json(200, {"ok": True})

        p = get_project(data.get("id", ""))
        if u.path.startswith("/api/") and not p:
            return self._json(404, {"error": "project not found"})

        if u.path == "/api/project/save":
            with LOCK:
                if isinstance(data.get("name"), str) and data["name"].strip():
                    p["name"] = data["name"].strip()[:80]
                if isinstance(data.get("state"), dict):
                    p["state"] = data["state"]
                save_project(p)
            return self._json(200, {"ok": True, "updated": p["updated"]})

        if u.path == "/api/project/delete":
            if any(r.get("state") == "running" for r in p["runs"]):
                return self._json(409, {"error": "a render is running — stop it first"})
            with LOCK:
                QUEUE[:] = [x for x in QUEUE if x[0] != p["id"]]
                PROJ.pop(p["id"], None)
                shutil.rmtree(pdir(p["id"]), ignore_errors=True)
            return self._json(200, {"ok": True})

        if u.path == "/api/project/duplicate":
            np_ = new_project(p["name"] + " (nusxa)", json.loads(json.dumps(p.get("state", {}))))
            with LOCK:
                for field in FIELDS:
                    for f in p["files"].get(field, []):
                        src = os.path.join(pdir(p["id"]), f["file"])
                        dst = os.path.join(pdir(np_["id"]), f["file"])
                        try:
                            os.link(src, dst)                 # disk joyini tejash
                        except OSError:
                            shutil.copy2(src, dst)
                        np_["files"][field].append(dict(f))
                save_project(np_)
            return self._json(200, project_full(np_))

        if u.path == "/api/file/delete":
            field, fid = data.get("field"), data.get("fid")
            with LOCK:
                lst = p["files"].get(field, [])
                idx = next((i for i, f in enumerate(lst) if f["id"] == fid), None)
                if idx is None:
                    return self._json(404, {"error": "file not found"})
                f = lst.pop(idx)
                # boshqa loyiha (nusxa) bilan bo'lishilgan bo'lishi mumkin — faqat havolani o'chiramiz
                try:
                    os.remove(os.path.join(pdir(p["id"]), f["file"]))
                except OSError:
                    pass
                st = p.setdefault("state", {})
                if field == "voices" and isinstance(st.get("texts"), list) and idx < len(st["texts"]):
                    st["texts"].pop(idx)
                save_project(p)
            return self._json(200, {"ok": True, "index": idx})

        if u.path == "/api/file/move":
            field, fid, d = data.get("field"), data.get("fid"), int(data.get("dir", 0))
            with LOCK:
                lst = p["files"].get(field, [])
                i = next((k for k, f in enumerate(lst) if f["id"] == fid), None)
                j = (i + d) if i is not None else None
                if i is None or not (0 <= j < len(lst)):
                    return self._json(400, {"error": "cannot move"})
                lst[i], lst[j] = lst[j], lst[i]
                st = p.setdefault("state", {})
                tx = st.get("texts")
                if field == "voices" and isinstance(tx, list):
                    while len(tx) <= max(i, j):
                        tx.append("")
                    tx[i], tx[j] = tx[j], tx[i]
                save_project(p)
            return self._json(200, {"ok": True})

        if u.path == "/api/start":
            opts = data.get("opts") or {}
            count = int(_num(data.get("count"), 1, 5, 1))
            if not p["files"].get("clips") or not p["files"].get("voices"):
                return self._json(400, {"error": "at least 1 video and 1 voice are required"})
            ns = enqueue(p, opts, count)
            return self._json(200, {"ok": True, "runs": ns})

        if u.path == "/api/cancel":
            n = data.get("run")
            with LOCK:
                for r in p["runs"]:
                    if n and r["n"] != n:
                        continue
                    if r["state"] == "queued":
                        r["state"] = "cancelled"
                        QUEUE[:] = [x for x in QUEUE if x != (p["id"], r["n"])]
                    live = LIVE.get((p["id"], r["n"]))
                    if r["state"] == "running" and live and live.get("proc"):
                        r["cancelled"] = True
                        try:
                            os.killpg(live["proc"].pid, signal.SIGTERM)
                        except (ProcessLookupError, PermissionError):
                            live["proc"].terminate()
                save_project(p)
            return self._json(200, {"ok": True})

        if u.path == "/api/run/delete":
            n = data.get("run")
            with LOCK:
                r = next((x for x in p["runs"] if x["n"] == n), None)
                if not r:
                    return self._json(404, {"error": "not found"})
                if r["state"] == "running":
                    return self._json(409, {"error": "a render is running"})
                QUEUE[:] = [x for x in QUEUE if x != (p["id"], n)]
                p["runs"].remove(r)
                shutil.rmtree(os.path.join(pdir(p["id"]), r["dir"]), ignore_errors=True)
                save_project(p)
            return self._json(200, {"ok": True})

        if u.path == "/api/run/label":
            with LOCK:
                r = next((x for x in p["runs"] if x["n"] == data.get("run")), None)
                if r:
                    r["label"] = str(data.get("label", ""))[:60]
                    r["star"] = bool(data.get("star", r.get("star")))
                    save_project(p)
            return self._json(200, {"ok": True})

        if u.path == "/api/cover/delete":
            with LOCK:
                c = (p.get("covers") or {}).pop(data.get("kind"), None)
                if c:
                    try:
                        os.remove(os.path.join(pdir(p["id"]), c["file"]))
                    except OSError:
                        pass
                save_project(p)
            return self._json(200, {"ok": True})

        if u.path == "/api/run/cover":
            # yangi muqovani tayyor variantga qo'llash — videoni qayta render qilmasdan
            r = next((x for x in p["runs"] if x["n"] == data.get("run")), None)
            man_path = os.path.join(pdir(p["id"]), r["dir"], "montaj.json") if r else ""
            if not r or not os.path.exists(man_path):
                return self._json(404, {"error": "variant not found"})
            with open(man_path, encoding="utf-8") as f:
                man = json.load(f)
            thumbs = [t for t in man.get("thumbnails", [])]
            applied = 0
            for kind, (w, h) in COVER_KINDS.items():
                c = (p.get("covers") or {}).get(kind)
                if not c:
                    continue
                name = "montaj_muqova.jpg" if kind == "yt" else "montaj_muqova_vertical.jpg"
                shutil.copy2(os.path.join(pdir(p["id"]), c["file"]),
                             os.path.join(pdir(p["id"]), r["dir"], name))
                label = ("YouTube cover 1280×720" if kind == "yt" else
                         "Vertical cover 1080×1920") + " (yours)"
                thumbs = [t for t in thumbs if t["file"] != name]
                thumbs.append(dict(file=name, width=w, height=h, label=label, custom=True))
                applied += 1
            if not applied:
                return self._json(400, {"error": "Save the cover first (section 8)"})
            thumbs.sort(key=lambda t: 0 if t["width"] > t["height"] else 1)
            man["thumbnails"] = thumbs
            man["thumbnail"] = thumbs[0]["file"]
            man["cover_updated"] = now()
            with open(man_path, "w", encoding="utf-8") as f:
                json.dump(man, f, ensure_ascii=False, indent=2)
            return self._json(200, {"ok": True, "manifest": man})

        if u.path == "/api/youtube/dismiss":
            with LOCK:
                r = next((x for x in p["runs"] if x["n"] == data.get("run")), None)
                if r and (r.get("yt") or {}).get("state") in ("pending", "error"):
                    r["yt"] = {"state": "idle"}
                    save_project(p)
            return self._json(200, {"ok": True})

        if u.path == "/api/youtube/upload":
            if not yt_ready():
                return self._json(400, {"error": "YouTube is not connected — click “Connect YouTube” in section 9"})
            if not (data.get("title") or "").strip():
                return self._json(400, {"error": "Title cannot be empty"})
            r = next((x for x in p["runs"] if x["n"] == data.get("run")), None)
            if not r or r["state"] != "done":
                return self._json(400, {"error": "the video is not ready yet"})
            try:
                YT.parse_publish_at(data.get("publish_at"))
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            ok = start_youtube_upload(p, r, data)
            return self._json(200 if ok else 409, {"ok": ok})

        return self._send(404, b"404", "text/plain")

    # ------------------------------------------------------------ yordamchi
    def _save_body(self, path, length):
        with open(path, "wb") as f:
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(min(1 << 20, remaining))
                if not chunk:
                    break
                f.write(chunk)
                remaining -= len(chunk)

    def _drain(self, n):
        while n > 0:
            chunk = self.rfile.read(min(1 << 20, n))
            if not chunk:
                break
            n -= len(chunk)

    def _send(self, code, body, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _file(self, path, download=False, cache=False):
        if not path or not os.path.isfile(path):
            return self._send(404, b"", "text/plain")
        size = os.path.getsize(path)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith((".srt", ".txt")):
            ctype = "text/plain; charset=utf-8"
        if path.endswith((".ttf", ".otf")):
            ctype = "font/ttf" if path.endswith(".ttf") else "font/otf"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            # Video bo'laklab beriladi: brauzer bitta serverga ~6 ta ulanish ochadi,
            # uzun "stream"lar ularni band qilib qo'ysa boshqa videolar yuklanmay qoladi
            end = min(end, start + 4 * 1024 * 1024 - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if cache:
            self.send_header("Cache-Control", "max-age=3600")
        if download:
            self.send_header("Content-Disposition",
                             f'attachment; filename="{os.path.basename(path)}"')
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(1 << 20, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Brauzer ulanishni o'zi uzadi (video preview'da Range so'rovlari,
        # sahifani yangilash) — bu xato emas, jurnalni to'ldirmaymiz
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError,
                            TimeoutError)):
            return
        super().handle_error(request, client_address)


# ---------------------------------------------------------------------------
# Designs: ready-made looks (format + style + subtitles + hooks/CTA + cover).
# Every *.json under designs/ is one design — drop a file in to add more.
# designs/custom/ holds the ones saved or imported from the app.
# ---------------------------------------------------------------------------
def list_designs():
    out = []
    for root, _, files in os.walk(DESIGNS_DIR):
        for fn in sorted(files):
            if not fn.lower().endswith(".json"):
                continue
            path = os.path.join(root, fn)
            try:
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict) or d.get("kind") not in ("short", "long") or not d.get("id"):
                continue
            d["custom"] = os.path.basename(root) == "custom"
            d["file"] = os.path.relpath(path, DESIGNS_DIR)
            out.append(d)
    seen, uniq = set(), []
    for d in sorted(out, key=lambda d: (d["kind"] != "short", d["custom"], d.get("order", 999),
                                        d.get("name", ""))):
        if d["id"] not in seen:
            seen.add(d["id"])
            uniq.append(d)
    return uniq


def save_design(d):
    if not isinstance(d, dict) or d.get("kind") not in ("short", "long"):
        raise ValueError("a design needs kind = short or long")
    name = str(d.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("a design needs a name")
    d = {k: v for k, v in d.items() if k not in ("custom", "file")}
    d["name"] = name
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", str(d.get("id") or "")) or \
            any(x["id"] == d["id"] and not x["custom"] for x in list_designs()):
        d["id"] = "c-" + uuid.uuid4().hex[:8]
    d.setdefault("order", 100)
    folder = os.path.join(DESIGNS_DIR, "custom")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, d["id"] + ".json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    return d


def main():
    missing = [p for p in (MONTAJ, os.path.join(HERE, "subtitles.py"), FONTS_DIR,
                           os.path.join(HERE, "ui.html")) if not os.path.exists(p)]
    if missing:
        raise SystemExit("[ERROR] Project files are incomplete: " + ", ".join(missing))
    st = ffbin.status()
    if not st.get("name"):
        raise SystemExit(st.get("error") or "[ERROR] ffmpeg not found.")
    load_all()
    threading.Thread(target=worker, daemon=True).start()
    srv = Server((HOST, PORT), Handler)
    yt = YT.status()
    warn = "".join(f"\n  !  {w}" for w in st.get("warnings", []))
    print(f"""
  Montaj Pro Studio {M.VERSION} is running.

     Open in your browser  ->  http://localhost:{PORT}

  ffmpeg : {st['name']}  (encoder: {st['encoder']}){warn}
  YouTube: {"ready" if all(yt.values()) else
            "libraries missing" if not yt["libs"] else
            "client_secret.json missing" if not yt["secret"] else "not authorized"}
  Projects: {len(PROJ)}    Fonts: {len(FM.load_all())}
  Stop: Ctrl+C
""", flush=True)
    if st.get("advice"):
        print(st["advice"] + "\n", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopped.")


if __name__ == "__main__":
    main()
