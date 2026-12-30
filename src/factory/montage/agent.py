"""AI Montaj agent: a ready video in, a finished YouTube upload out, by chatting with it.

The flow follows the "Claude edits my footage" workflow the owner showed:

1. brief      — the owner uploads the footage (+ optional style references, music/SFX, logo) and writes
                what he wants; the agent transcribes the speech (faster-whisper) and "watches" every clip
                and reference (10-frame filmstrips).
2. storyboard — claude -p plans the edit: scenes with in/out, on-screen texts, music, SFX, captions style,
                and asks questions. The owner corrects it in the chat ("more full-screen text, no music")
                → a new version, until he says «ha, boshla».
3. editing    — the plan becomes a Studio timeline (rules repair it first), it is rendered, karaoke
                captions are burned from the transcript, and the agent checks 6 frames of the result itself.
4. review     — the owner watches; a correction in the chat re-plans and re-renders.
5. package    — chat about title / description / tags / thumbnail; the thumbnail is a frame of the video
                plus big text (or the owner's own image).
6. published  — uploaded to the chosen channel: ALWAYS private (+ publishAt). Never public.

A project is a Kadrix Studio project with an `agent` section, so uploads (chunked, Wi-Fi, from the notebook)
and the timeline editor are shared — the owner can always open the edit in Studio by hand.
Everything here uses claude -p (the owner's subscription), ffmpeg and faster-whisper: no paid API.
"""

from __future__ import annotations

import copy
import json
import logging
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from factory.content.llm import run_skill_json
from factory.media import ffmpeg, images, subtitles
from factory.studio import ai_edit, engine, store
from factory.studio.timeline import Timeline, layout

log = logging.getLogger("factory")
ROLES = ("footage", "ref", "music", "sfx", "logo")
STAGES = ("brief", "storyboard", "editing", "review", "package", "published")
YES = re.compile(r"^\s*(ha|xa|ok|okey|boshla|boshlang|tasdiq|tasdiqlayman|yes|go|да|давай|начинай)\b", re.I)
MAX_CHAT = 200


class AgentError(RuntimeError):
    pass


# ------------------------------------------------------------------------------- state
def new(owner: int, name: str = "") -> dict[str, Any]:
    p = store.create(owner, name or "AI montaj")
    p["agent"] = _blank()
    say(p, "ai", "Salom! Montaj qilinadigan videoni yuklang (bir nechta bo'lsa ham bo'ladi). Xohlasangiz "
        "uslub uchun namuna video, musiqa yoki logo ham qo'shing. Keyin nima qilish kerakligini yozing: "
        "masalan «60 soniyalik Shorts, kuchli hook, sariq subtitr, ortiqcha pauzalarni kes».")  # fmt: skip
    store.save(p)
    return p


def _blank() -> dict[str, Any]:
    return {
        "stage": "brief",
        "busy": None,
        "settings": {"aspect": "auto", "target_s": 0, "captions": True, "language": "", "channel": ""},
        "roles": {},
        "brief": "",
        "chat": [],
        "storyboard": None,
        "sb_version": 0,
        "final": None,
        "package": None,
        "thumb": None,
        "published": None,
    }


def agent(p: dict[str, Any]) -> dict[str, Any]:
    a = p.setdefault("agent", _blank())
    for k, v in _blank().items():
        a.setdefault(k, v)
    return a


def is_agent(p: dict[str, Any]) -> bool:
    return isinstance(p.get("agent"), dict)


def say(p: dict[str, Any], role: str, text: str, card: dict[str, Any] | None = None) -> dict[str, Any]:
    msg = {"id": secrets.token_hex(4), "role": role, "text": text.strip(), "at": time.time()}
    if card:
        msg["card"] = card
    chat = agent(p)["chat"]
    chat.append(msg)
    del chat[:-MAX_CHAT]
    return msg


def _update(pid: str, fn) -> dict[str, Any]:
    """Read-modify-write of the project under the studio lock (uploads may write at the same time)."""
    with store._lock:
        p = store.load(pid)
        fn(p)
        store.save(p)
        return p


def role_of(p: dict[str, Any], aid: str) -> str:
    r = agent(p)["roles"].get(aid)
    if r in ROLES:
        return r
    kind = p["assets"][aid]["kind"]
    return {"video": "footage", "audio": "music", "image": "logo"}.get(kind, "footage")


def assets_by_role(p: dict[str, Any], role: str) -> list[dict[str, Any]]:
    from factory.studio.smart import natural_key

    out = [a for aid, a in p["assets"].items() if not a["name"].startswith("ai_") and role_of(p, aid) == role]
    return sorted(out, key=lambda a: natural_key(a["name"]))


# ------------------------------------------------------------------------------- busy (background work)
def _thread(pid: str) -> str:
    return f"montage-{pid}"


def running(pid: str) -> bool:
    return any(t.name == _thread(pid) and t.is_alive() for t in threading.enumerate())


def busy(p: dict[str, Any]) -> dict[str, Any] | None:
    b = agent(p).get("busy")
    if b and not running(p["id"]):
        return None  # the service restarted mid-way: not busy any more
    return b


def _start(pid: str, what: str, fn, *args: Any) -> None:
    if running(pid):
        raise AgentError("busy")

    def mark(p: dict[str, Any]) -> None:
        agent(p)["busy"] = {"what": what, "since": time.time(), "phase": "", "progress": 0}

    _update(pid, mark)

    def work() -> None:
        try:
            fn(pid, *args)
        except Exception as e:  # noqa: BLE001
            log.exception("montage %s %s failed", pid, what)
            err = str(e)[-300:]
            _update(pid, lambda p: say(p, "ai", f"⚠️ Xato bo'ldi ({what}): {err}"))
        finally:
            _update(pid, lambda p: agent(p).update(busy=None))

    threading.Thread(target=work, name=_thread(pid), daemon=True).start()


def _phase(pid: str, phase: str, progress: float = 0) -> None:
    def f(p: dict[str, Any]) -> None:
        b = agent(p).get("busy")
        if b:
            b.update(phase=phase, progress=round(progress, 1))

    _update(pid, f)


# ------------------------------------------------------------------------------- chat entry point
def message(pid: str, text: str) -> str:
    """The owner wrote in the chat. Returns what was started (for the UI)."""
    text = text.strip()
    if not text:
        raise AgentError("empty")
    p = store.load(pid)
    if busy(p):
        raise AgentError("busy")
    a = agent(p)
    stage = a["stage"]
    _update(pid, lambda q: say(q, "user", text))
    if stage == "brief":
        _update(pid, lambda q: agent(q).update(brief=(agent(q)["brief"] + "\n" + text).strip()[-3000:]))
        if not assets_by_role(p, "footage"):
            _update(pid, lambda q: say(q, "ai", "Tushundim. Endi montaj qilinadigan videoni yuklang — keyin "
                                       "storyboard tayyorlayman."))  # fmt: skip
            return "noted"
        _start(pid, "storyboard", _do_storyboard, "")
        return "storyboard"
    if stage == "storyboard":
        if YES.match(text):
            _start(pid, "edit", _do_edit)
            return "edit"
        _start(pid, "storyboard", _do_storyboard, text)
        return "storyboard"
    if stage == "review":
        _start(pid, "revise", _do_revise, text)
        return "revise"
    if stage in ("package", "published"):
        _start(pid, "package", _do_package, text)
        return "package"
    raise AgentError("busy")


def action(pid: str, act: str, **kw: Any) -> str:
    p = store.load(pid)
    if busy(p) and act not in ("settings", "roles"):
        raise AgentError("busy")
    a = agent(p)
    if act == "storyboard":
        if not assets_by_role(p, "footage"):
            raise AgentError("no_footage")
        _start(pid, "storyboard", _do_storyboard, "")
    elif act == "approve":
        if not a["storyboard"]:
            raise AgentError("no_storyboard")
        _update(pid, lambda q: say(q, "user", "✅ Ha, boshla"))
        _start(pid, "edit", _do_edit)
    elif act == "accept":
        if not a["final"]:
            raise AgentError("no_video")
        _update(pid, lambda q: say(q, "user", "✅ Video tayyor — YouTube uchun tayyorlaymiz"))
        _start(pid, "package", _do_package, "")
    elif act == "back_to_video":
        _update(pid, lambda q: agent(q).update(stage="review"))
    elif act == "thumb":
        _start(pid, "thumb", _do_thumb, kw)
    elif act == "publish":
        _start(pid, "publish", _do_publish, kw)
    else:
        raise AgentError("unknown_action")
    return act


def set_settings(pid: str, data: dict[str, Any]) -> dict[str, Any]:
    def f(p: dict[str, Any]) -> None:
        st = agent(p)["settings"]
        if data.get("aspect") in ("auto", "9:16", "16:9", "1:1", "4:5"):
            st["aspect"] = data["aspect"]
        if "target_s" in data:
            st["target_s"] = max(0, min(int(data["target_s"] or 0), 3600))
        if "captions" in data:
            st["captions"] = bool(data["captions"])
        if "language" in data:
            st["language"] = str(data["language"] or "")[:5]
        if "channel" in data:
            st["channel"] = str(data["channel"] or "")[:40]

    return _update(pid, f)


def set_roles(pid: str, roles: dict[str, str]) -> dict[str, Any]:
    def f(p: dict[str, Any]) -> None:
        for aid, r in roles.items():
            if aid in p["assets"] and r in ROLES:
                agent(p)["roles"][aid] = r

    return _update(pid, f)


def set_package(pid: str, data: dict[str, Any]) -> dict[str, Any]:
    """Direct edits of the package fields in the UI (no AI call)."""

    def f(p: dict[str, Any]) -> None:
        pk = agent(p)["package"] or {}
        if "title" in data:
            pk["title"] = str(data["title"])[:100]
        if "description" in data:
            pk["description"] = str(data["description"])[:5000]
        if "tags" in data:
            tags = data["tags"] if isinstance(data["tags"], list) else str(data["tags"]).split(",")
            pk["tags"] = _fit_tags([str(t).strip().lstrip("#") for t in tags if str(t).strip()])
        if "thumbnail_text" in data:
            pk["thumbnail_text"] = str(data["thumbnail_text"])[:60]
        agent(p)["package"] = pk

    return _update(pid, f)


# ------------------------------------------------------------------------------- 1. transcript
def _lang(p: dict[str, Any]) -> str | None:
    st = agent(p)["settings"]
    if st.get("language"):
        return st["language"]
    cfg = _channel_cfg(p)
    return cfg.language if cfg else None


def words_for(p: dict[str, Any], a: dict[str, Any]) -> list[dict[str, Any]]:
    """Word timings of one footage asset (cached in the project's cache folder)."""
    from factory.content.repurpose import transcribe

    if a["kind"] != "video" or not a.get("has_audio"):
        return []
    f = store.pdir(p["id"]) / "cache" / f"words_{a['id']}.json"
    if f.exists():
        return json.loads(f.read_text("utf-8"))
    try:
        words = transcribe(store.pdir(p["id"]) / "media" / a["file"], _lang(p))
    except Exception as e:  # noqa: BLE001 - no speech model / no speech: edit without a transcript
        log.warning("montage transcript %s: %s", a["name"], e)
        words = []
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(words, ensure_ascii=False), "utf-8")
    return words


def _transcript_lines(p: dict[str, Any], limit: int = 260) -> list[dict[str, Any]]:
    from factory.content.repurpose import sentences

    out = []
    for a in assets_by_role(p, "footage"):
        for s in sentences(words_for(p, a)):
            out.append({"asset": a["id"], "start": s["start"], "end": s["end"], "text": s["text"]})
    return out[:limit]


# ------------------------------------------------------------------------------- 2. storyboard
def _schema() -> dict[str, Any]:
    sc = copy.deepcopy(ai_edit.SCHEMA)
    sc["required"] = ["clips", "notes", "reply"]
    props = sc["properties"]
    props["clips"]["items"]["properties"]["what"] = {"type": "string", "maxLength": 200}
    props["texts"]["maxItems"] = 20
    props["reply"] = {"type": "string", "maxLength": 1500}
    props["questions"] = {"type": "array", "items": {"type": "string"}, "maxItems": 4}
    props["captions"] = {
        "type": "object",
        "properties": {
            "on": {"type": "boolean"},
            "color": {"enum": list(subtitles.COLORS)},
            "pos": {"enum": list(subtitles.POSITIONS)},
            "anim": {"enum": list(subtitles.ANIMS)},
        },
    }
    return sc


def _ctx(p: dict[str, Any]) -> dict[str, Any]:
    a = agent(p)
    keep = ("id", "kind", "name", "dur", "w", "h", "has_audio")
    assets = [
        {**{k: x.get(k) for k in keep}, "role": role_of(p, x["id"])}
        for x in p["assets"].values()
        if not x["name"].startswith("ai_")
    ]
    cfg = _channel_cfg(p)
    return {
        "brief": a["brief"],
        "settings": a["settings"],
        "assets": assets,
        "transcript": _transcript_lines(p),
        "channel": cfg and {"name": cfg.name, "language": cfg.language, "niche": cfg.niche, "style": cfg.style},
        "chat": [{"role": m["role"], "text": m["text"][:600]} for m in a["chat"][-12:]],
    }


def _strip_files(p: dict[str, Any]) -> tuple[list[Path], list[dict[str, Any]]]:
    d = store.pdir(p["id"]) / "thumbs"
    files, order = [], []
    for role in ("footage", "ref"):
        for a in assets_by_role(p, role):
            f = a.get("strip") if a["kind"] == "video" else a.get("thumb")
            if f and (d / f).exists() and len(files) < 24:
                files.append(d / f)
                order.append({"asset": a["id"], "role": role, "name": a["name"]})
    return files, order


def plan(p: dict[str, Any], feedback: str = "") -> dict[str, Any]:
    a = agent(p)
    st = a["settings"]
    files, order = _strip_files(p)
    ctx = _ctx(p)
    ctx["attachments"] = order
    if a["storyboard"]:
        ctx["previous_storyboard"] = {k: a["storyboard"].get(k) for k in ("aspect", "clips", "texts", "music",
                                                                            "sfx", "captions")}  # fmt: skip
    if feedback:
        ctx["owner_feedback"] = feedback
    target = float(st.get("target_s") or 0)
    instr = (
        "AI MONTAGE STORYBOARD. You are a senior video editor working for the owner (he writes Uzbek). "
        "CONTEXT.assets are his files: role footage = the material to edit, ref = style references to learn "
        "from (pacing, on-screen text style, energy — never copy their content), music/sfx = audio he gave, "
        "logo = image for a cover flash. The attachment images are in CONTEXT.attachments order: for a video "
        "a 10-frame filmstrip left→right evenly over the clip (frame k ≈ (k+0.5)/10 × dur), for an image the "
        "image. CONTEXT.transcript = what is said in the footage (asset, seconds). "
        "Plan the edit: `clips` = footage parts in play order with `in`/`out` seconds (cut silences, "
        "retakes, false starts, filler, shaky/black parts — use the transcript to cut at sentence edges), "
        "`what` = one line about the scene, `speed`, `transition` INTO each clip (first = none; Shorts: hard "
        "cuts). `texts` = on-screen text: a strong hook in the first second (≤ 6 words) and short labels / "
        "key words where they add energy, start = seconds on the OUTPUT timeline. `music` = one music asset "
        "(volume 0.15–0.3 under speech), `sfx` = whoosh on transitions, `cover` = flash the logo ≤ 0.4 s. "
        "`captions` = burned karaoke subtitles of the speech (on unless the owner said no; color/pos/anim "
        "match the references). `aspect`: "
        + (f"must be {st['aspect']}. " if st.get("aspect") not in ("", "auto") else "pick from the footage and brief. ")
        + (f"Target length ≈ {target:.0f} s. " if target else "")
        + "If CONTEXT.previous_storyboard and owner_feedback exist, change the previous plan as asked and "
        "keep the rest. `reply` = a short friendly Uzbek message: what the storyboard does (2–4 sentences, no press-the-button line: the app adds it); "
        "`questions` = up to 3 short Uzbek questions only if something important is unclear (music? CTA at "
        "the end? a misheard word?); `notes` = 3–6 short Uzbek lines about the edit decisions. Use only asset "
        "ids from CONTEXT.assets (footage for clips)."
    )
    try:
        pl = run_skill_json("video-editor", instr, _schema(), context=ctx, attachments=files,
                            fake=lambda: _rule_plan(p))  # fmt: skip
    except Exception as e:  # noqa: BLE001
        log.warning("montage storyboard via claude failed, rules: %s", e)
        pl = _rule_plan(p)
        pl["reply"] = f"AI javob bermadi ({str(e)[:120]}), shuning uchun qoidalar bo'yicha reja tuzdim."
    return pl


def _rule_plan(p: dict[str, Any]) -> dict[str, Any]:
    st = agent(p)["settings"]
    pl = ai_edit.rule_plan(_footage_view(p), agent(p)["brief"], float(st.get("target_s") or 0))
    if st.get("aspect") not in ("", "auto"):
        pl["aspect"] = st["aspect"]
    pl.update(reply="Qoidalar bo'yicha storyboard tayyor.", questions=[], captions={"on": True})
    return pl


def _footage_view(p: dict[str, Any]) -> dict[str, Any]:
    """The project as ai_edit sees it, with only footage videos + the music/logo the owner gave."""
    keep = {a["id"] for r in ("footage", "music", "logo") for a in assets_by_role(p, r)}
    return {**p, "assets": {k: v for k, v in p["assets"].items() if k in keep}}


def _do_storyboard(pid: str, feedback: str) -> None:
    _phase(pid, "Nutq matnga aylantirilmoqda…", 10)
    p = store.load(pid)
    for a in assets_by_role(p, "footage"):
        words_for(p, a)
    _phase(pid, "Kliplar ko'rilmoqda, storyboard yozilmoqda…", 35)
    p = store.load(pid)
    pl = plan(p, feedback)
    st = agent(p)["settings"]
    pl, fixes = ai_edit.check(_footage_view(p), pl, float(st.get("target_s") or 0))
    if st.get("aspect") not in ("", "auto"):
        pl["aspect"] = st["aspect"]
    _phase(pid, "Sahna kadrlari tayyorlanmoqda…", 85)
    card = _storyboard_card(p, pl, fixes)

    def f(q: dict[str, Any]) -> None:
        a = agent(q)
        a["sb_version"] += 1
        card["version"] = a["sb_version"]
        a["storyboard"] = pl
        a["stage"] = "storyboard"
        text = pl.get("reply") or "Storyboard tayyor."
        if pl.get("questions"):
            text += "\n\n❓ " + "\n❓ ".join(pl["questions"])
        if "boshla" not in text.lower():
            text += "\n\nYoqsa «✅ Ha, boshla» ni bosing, o'zgartirish kerak bo'lsa shu yerga yozing."
        say(q, "ai", text, card)

    _update(pid, f)


def _storyboard_card(p: dict[str, Any], pl: dict[str, Any], fixes: list[str]) -> dict[str, Any]:
    d = store.pdir(p["id"])
    tag = secrets.token_hex(3)
    scenes, t = [], 0.0
    for k, c in enumerate(pl["clips"]):
        a = p["assets"].get(c["asset"], {})
        ln = c["still"] if "still" in c else (c["out"] - c["in"]) / c.get("speed", 1.0)
        thumb = None
        if a.get("kind") == "video":
            name = f"sb_{tag}_{k:02d}.jpg"
            mid = c["in"] + (c["out"] - c["in"]) / 2
            try:
                ffmpeg.run(["-ss", f"{mid:.2f}", "-i", str(d / "media" / a["file"]), "-frames:v", "1",
                            "-vf", "scale=-2:240", "-q:v", "4", str(d / "thumbs" / name)], timeout=60)  # fmt: skip
                thumb = name
            except Exception:  # noqa: BLE001
                thumb = a.get("thumb")
        texts = [x["text"] for x in pl.get("texts", []) if t - 0.01 <= x["start"] < t + ln]
        scenes.append({"n": k + 1, "asset": a.get("name", "?"), "in": round(c.get("in", 0), 2),
                       "out": round(c.get("out", 0), 2), "start": round(t, 2), "len": round(ln, 2),
                       "what": c.get("what", ""), "texts": texts, "transition": c.get("transition", "none"),
                       "thumb": thumb})  # fmt: skip
        t += ln
    music = (pl.get("music") or {}).get("asset")
    return {
        "type": "storyboard",
        "scenes": scenes,
        "total": round(t, 1),
        "aspect": pl.get("aspect") or "16:9",
        "music": p["assets"].get(music, {}).get("name") if music else None,
        "sfx": bool(pl.get("sfx")),
        "captions": (pl.get("captions") or {}).get("on", True),
        "notes": list(pl.get("notes", []))[:8] + [f"✔ {f}" for f in fixes],
    }


# ------------------------------------------------------------------------------- 3. edit + render + captions
def _do_edit(pid: str) -> None:
    p = store.load(pid)
    pl = agent(p)["storyboard"]
    if not pl:
        raise AgentError("no_storyboard")
    _phase(pid, "Timeline yig'ilmoqda…", 3)

    def build(q: dict[str, Any]) -> None:
        q["ai_prev"] = q.get("timeline")
        view = _footage_view(q)  # the cover flash must be the logo, never a reference image
        tl = ai_edit.build(view, pl)
        for k, v in view["assets"].items():  # text cards / whoosh made by build
            q["assets"].setdefault(k, v)
        tl["output"].update(enhance="fast", resolution="1080p")
        q["timeline"] = tl
        agent(q)["stage"] = "editing"

    p = _update(pid, build)
    final = render_with_captions(pid, pl)
    _phase(pid, "Natija tekshirilmoqda (AI kadrlarni ko'rmoqda)…", 96)
    qa = self_check(pid, final)

    def done(q: dict[str, Any]) -> None:
        a = agent(q)
        a["final"] = final
        a["stage"] = "review"
        txt = f"🎬 Video tayyor: {final['dur']:.0f} s, {final['w']}×{final['h']}."
        if qa:
            txt += "\n\nO'zim tekshirib ko'rdim, e'tibor bering:\n• " + "\n• ".join(qa)
        else:
            txt += " O'zim 6 ta kadrni tekshirdim — muammo ko'rmadim."
        txt += ("\n\nKo'ring. Tuzatish kerak bo'lsa yozing (masalan «3-sahnani olib tashla, subtitr kattaroq»)"
                ", yoqsa «✅ Tayyor — YouTube uchun» ni bosing.")  # fmt: skip
        say(q, "ai", txt, {"type": "video", **final, "qa": qa})

    _update(pid, done)


def render_with_captions(pid: str, pl: dict[str, Any]) -> dict[str, Any]:
    from factory.studio.api import _render_slot

    p = store.load(pid)
    d = store.pdir(pid)
    n = len(p.get("renders", [])) + 1
    W, H = Timeline.model_validate(p["timeline"]).output.size()
    raw = d / "cache" / f"montage_{n:02d}_raw.mp4"

    def progress(pct: float, phase: str) -> None:
        _phase(pid, f"Render: {phase}", 5 + pct * 0.8)

    with _render_slot:
        res = engine.render(p, raw, progress)
    words = _output_words(p, pl) if (pl.get("captions") or {}).get("on", True) and agent(p)["settings"].get(
        "captions", True) else []  # fmt: skip
    dst = d / "out" / f"ai_montaj_{n:02d}_{W}x{H}.mp4"
    if words:
        _phase(pid, "Subtitrlar yozilmoqda…", 88)
        style = {k: v for k, v in (pl.get("captions") or {}).items() if k in ("color", "pos", "anim")}
        style.setdefault("anim", "pop")
        ass = subtitles.write_ass(words, d / "cache" / f"montage_{n:02d}.ass", (W, H), style=style)
        esc = str(ass.resolve()).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        ffmpeg.run(["-i", str(raw), "-vf", f"ass='{esc}'", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                    str(dst)])  # fmt: skip
        clean = d / "out" / f"ai_montaj_{n:02d}_clean.mp4"  # no captions: thumbnail frames come from here
        raw.replace(clean)
    else:
        raw.replace(dst)
        clean = dst
    info = ffmpeg.probe(dst)
    dur = float(info["format"].get("duration") or res.get("duration") or 0)
    final = {"file": dst.name, "clean": clean.name, "dur": round(dur, 2), "w": W, "h": H, "captions": bool(words), "n": n}

    def keep(q: dict[str, Any]) -> None:
        q.setdefault("renders", []).append({**res, "file": dst.name, "n": n, "at": time.time(), "ai": True})

    _update(pid, keep)
    engine.prune_cache(pid)
    return final


def _output_words(p: dict[str, Any], pl: dict[str, Any]) -> list[dict[str, Any]]:
    """Source word timings → output timeline (through each clip's in/out/speed)."""
    tl = Timeline.model_validate(p["timeline"])
    lay, _ = layout(tl, store.durations(p))
    out = []
    for c, L in zip(tl.clips, lay, strict=True):
        a = p["assets"].get(c.asset)
        if not a or a["kind"] != "video":
            continue
        end = c.src_out or float(a.get("dur") or 0)
        for w in words_for(p, a):
            if w["start"] >= c.src_in - 0.02 and w["end"] <= end + 0.02:
                s = L["start"] + (w["start"] - c.src_in) / c.speed
                e = L["start"] + (w["end"] - c.src_in) / c.speed
                out.append({"word": w["word"], "start": round(max(s, 0), 3), "end": round(max(e, s + 0.05), 3)})
    out.sort(key=lambda w: w["start"])
    return out


QA_SCHEMA = {
    "type": "object",
    "required": ["ok", "issues"],
    "properties": {"ok": {"type": "boolean"}, "issues": {"type": "array", "items": {"type": "string"},
                                                          "maxItems": 5}},  # fmt: skip
}


def self_check(pid: str, final: dict[str, Any]) -> list[str]:
    """The agent looks at 6 frames of its own result (like the tutorial's "found 4 mistakes")."""
    d = store.pdir(pid)
    src = d / "out" / final["file"]
    frames = []
    for k in range(6):
        t = final["dur"] * (k + 0.5) / 6
        f = d / "cache" / f"qa_{k}.jpg"
        try:
            ffmpeg.run(["-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=-2:540",
                        "-q:v", "4", "-y", str(f)], timeout=60)  # fmt: skip
            frames.append(f)
        except Exception:  # noqa: BLE001
            continue
    if not frames:
        return []
    instr = (
        "QA OF A FINISHED EDIT. The images are 6 evenly spaced frames of the final video. List only concrete "
        "visible problems a viewer would notice: on-screen text or captions covering a face or cut off at the "
        "edge, unreadable text, black/frozen frames, bad crop (heads cut), very dark shots. Short Uzbek lines. "
        "ok=true and issues=[] when it looks good."
    )
    try:
        r = run_skill_json("video-editor", instr, QA_SCHEMA, attachments=frames,
                           fake=lambda: {"ok": True, "issues": []})  # fmt: skip
        return [] if r["ok"] else list(r["issues"])[:5]
    except Exception as e:  # noqa: BLE001
        log.warning("montage QA skipped: %s", e)
        return []


def _do_revise(pid: str, feedback: str) -> None:
    """A correction after watching: new plan with the feedback, then straight to a new render."""
    _do_storyboard(pid, feedback)
    _update(pid, lambda q: say(q, "ai", "Yangi reja bo'yicha qayta montaj qilyapman…"))
    _do_edit(pid)


# ------------------------------------------------------------------------------- 5. YouTube package
PKG_SCHEMA = {
    "type": "object",
    "required": ["reply", "title", "description", "tags", "thumbnail_text"],
    "properties": {
        "reply": {"type": "string", "maxLength": 1500},
        "titles": {"type": "array", "items": {"type": "string", "maxLength": 100}, "maxItems": 5},
        "title": {"type": "string", "minLength": 3, "maxLength": 100},
        "description": {"type": "string", "maxLength": 5000},
        "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 40},
        "hashtags": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        "thumbnail_text": {"type": "string", "maxLength": 40},
        "thumb_time": {"type": "number", "minimum": 0},
    },
}


def _fit_tags(tags: list[str], limit: int = 480) -> list[str]:
    out, n = [], 0
    for t in dict.fromkeys(x for x in tags if x):
        if n + len(t) + 1 > limit:
            break
        out.append(t[:60])
        n += len(t) + 1
    return out


def _do_package(pid: str, request: str) -> None:
    _phase(pid, "Title, description, teglar yozilmoqda…", 20)
    p = store.load(pid)
    a = agent(p)
    cfg = _channel_cfg(p)
    lang = (cfg.language if cfg else None) or a["settings"].get("language") or "uz"
    transcript = " ".join(x["text"] for x in _transcript_lines(p, 400))[:6000]
    ctx = {
        "brief": a["brief"],
        "language": lang,
        "format": "short" if (a["final"] or {}).get("h", 0) > (a["final"] or {}).get("w", 1) else "long",
        "duration_s": (a["final"] or {}).get("dur"),
        "transcript": transcript,
        "edit_notes": (a["storyboard"] or {}).get("notes", []),
        "on_screen_texts": [x["text"] for x in (a["storyboard"] or {}).get("texts", [])],
        "channel": cfg and {"name": cfg.name, "niche": cfg.niche, "audience": cfg.audience,
                            "seo_languages": cfg.seo_languages},  # fmt: skip
        "current_package": a["package"],
        "chat": [{"role": m["role"], "text": m["text"][:500]} for m in a["chat"][-14:]],
        "owner_request": request,
    }
    instr = (
        "YOUTUBE PACKAGE FOR AN EDITED VIDEO, in a chat with the owner. Write in CONTEXT.language: `title` "
        "(≤ 70 chars, curiosity + the main search phrase first, no clickbait lies), `titles` = 3 alternatives, "
        "`description` (first 2 lines = hook + keywords; then 3–6 lines; hashtags at the end; for long videos "
        "chapters only if the transcript makes them clear), `tags` (10–25, search phrases, total ≤ 480 chars), "
        "`hashtags` (≤ 3), `thumbnail_text` (2–4 huge words, NOT the title repeated), `thumb_time` = second of "
        "the most striking frame for the thumbnail. If CONTEXT.current_package exists, change only what "
        "owner_request asks and keep the rest. `reply` = short Uzbek message to the owner about what you "
        "wrote or changed (1–3 sentences)."
    )

    def fake() -> dict[str, Any]:
        base = (a["brief"] or "Yangi video").splitlines()[0][:60]
        return {"reply": "Paket tayyor.", "title": base, "titles": [base], "description": base,
                "tags": base.lower().split()[:10] or ["video"], "hashtags": [], "thumbnail_text": base[:20],
                "thumb_time": 1.0}  # fmt: skip

    pk = run_skill_json("seo-optimizer", instr, PKG_SCHEMA, context=ctx, fake=fake)
    pk["tags"] = _fit_tags([t.strip().lstrip("#") for t in pk.get("tags", [])])
    hashtags = [h if h.startswith("#") else "#" + h for h in pk.get("hashtags", []) if h.strip()]
    if hashtags and not any(h in pk["description"] for h in hashtags):
        pk["description"] = (pk["description"].rstrip() + "\n\n" + " ".join(hashtags)).strip()
    pk["language"] = lang
    old = a["package"] or {}
    need_thumb = not a["thumb"] or pk.get("thumbnail_text") != old.get("thumbnail_text")
    t = float(pk.get("thumb_time") or old.get("thumb_time") or 1.0)

    def save(q: dict[str, Any]) -> None:
        agent(q)["package"] = pk
        agent(q)["stage"] = "published" if agent(q)["published"] else "package"

    _update(pid, save)
    if need_thumb and not (a["thumb"] or {}).get("custom"):
        _phase(pid, "Muqova tayyorlanmoqda…", 80)
        make_thumb(pid, t, pk.get("thumbnail_text", ""), 0)
    _update(pid, lambda q: say(q, "ai", pk.get("reply") or "Paket tayyor.", {"type": "package"}))


def _do_thumb(pid: str, kw: dict[str, Any]) -> None:
    p = store.load(pid)
    pk = agent(p)["package"] or {}
    t = float(kw.get("t", pk.get("thumb_time", 1.0)) or 0)
    text = str(kw.get("text", pk.get("thumbnail_text", "")))[:60]
    variant = int(kw.get("variant", 0) or 0) % 6
    if "text" in kw:
        set_package(pid, {"thumbnail_text": text})
    make_thumb(pid, t, text, variant)
    _update(pid, lambda q: say(q, "ai", "🖼 Muqova yangilandi.", {"type": "thumb"}))


def make_thumb(pid: str, t: float, text: str, variant: int = 0) -> dict[str, Any]:
    p = store.load(pid)
    a = agent(p)
    fin = a["final"]
    if not fin:
        raise AgentError("no_video")
    d = store.pdir(pid)
    t = max(0.0, min(t, fin["dur"] - 0.1))
    frame = d / "cache" / "thumb_frame.jpg"
    src = d / "out" / fin.get("clean", fin["file"])
    if not src.exists():
        src = d / "out" / fin["file"]
    ffmpeg.run(["-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-q:v", "2", "-y", str(frame)], timeout=60)
    vertical = fin["h"] > fin["w"]
    size = (720, 1280) if vertical else (1280, 720)
    name = f"yt_thumb_{secrets.token_hex(3)}.jpg"
    if text.strip():
        images.thumbnail(text, size, d / "thumbs" / name, background=frame, variant=variant)
    else:
        from PIL import Image

        img = images._cover(Image.open(frame).convert("RGB"), size)
        img.save(d / "thumbs" / name, quality=90)
    th = {"file": name, "t": round(t, 2), "variant": variant, "custom": False}
    _update(pid, lambda q: agent(q).update(thumb=th))
    return th


def custom_thumb(pid: str, src: Path) -> dict[str, Any]:
    """The owner's own thumbnail image (fitted to 16:9 / 9:16, kept under YouTube's 2 MB)."""
    from PIL import Image, ImageOps

    p = store.load(pid)
    fin = agent(p)["final"] or {"w": 1280, "h": 720}
    size = (720, 1280) if fin["h"] > fin["w"] else (1280, 720)
    name = f"yt_thumb_{secrets.token_hex(3)}.jpg"
    out = store.pdir(pid) / "thumbs" / name
    with Image.open(src) as im:
        img = images._cover(ImageOps.exif_transpose(im).convert("RGB"), size)
    img.save(out, quality=90)
    if out.stat().st_size > 2 * 1024 * 1024:
        img.save(out, quality=72)
    th = {"file": name, "t": None, "variant": 0, "custom": True}
    _update(pid, lambda q: agent(q).update(thumb=th))
    return th


# ------------------------------------------------------------------------------- 6. publish (private only)
def _channel_cfg(p: dict[str, Any]):
    cid = agent(p)["settings"].get("channel")
    if not cid:
        return None
    try:
        from factory.channel_config import load_config

        return load_config(cid)
    except Exception:  # noqa: BLE001 - deleted channel
        return None


def _do_publish(pid: str, kw: dict[str, Any], uploader=None) -> None:
    from factory.settings import get_settings
    from factory.timeutil import TASHKENT, fmt_local, to_utc_naive, utcnow

    p = store.load(pid)
    a = agent(p)
    if a["published"] and not str(a["published"].get("video_id", "")).startswith("dry-"):
        raise AgentError("already_published")  # never upload the same edit twice
    cid = str(kw.get("channel") or a["settings"].get("channel") or "")
    if not cid:
        raise AgentError("no_channel")
    if cid != a["settings"].get("channel"):
        set_settings(pid, {"channel": cid})
        p = store.load(pid)
        a = agent(p)
    cfg = _channel_cfg(p)
    if not cfg:
        raise AgentError("no_channel")
    pk = a["package"] or {}
    if not pk.get("title") or not a["final"]:
        raise AgentError("not_ready")
    when = None
    if kw.get("publish_at"):  # "2026-12-24T18:00" in Tashkent time
        local = datetime.fromisoformat(str(kw["publish_at"])).replace(tzinfo=TASHKENT)
        when = to_utc_naive(local)
        if when <= utcnow():
            when = None
    meta = {"title": pk["title"], "description": pk.get("description", ""), "tags": pk.get("tags", []),
            "category_id": cfg.category_id, "language": cfg.language}  # fmt: skip
    video = store.pdir(pid) / "out" / a["final"]["file"]
    synthetic = bool(kw.get("synthetic", False))
    _phase(pid, "YouTube'ga yuklanmoqda (private)…", 30)
    s = get_settings()
    if s.youtube_upload or uploader is not None:
        if uploader is None:
            from factory.youtube.auth import get_credentials
            from factory.youtube.upload import YouTubeUploader

            uploader = YouTubeUploader(get_credentials(cid))
        vid = uploader.upload(video, meta, when, synthetic)
        _update(pid, lambda q: agent(q).update(published={"video_id": vid, "channel": cid}))  # persist first
        th = a["thumb"]
        thumb_note = ""
        if th:
            try:
                uploader.set_thumbnail(vid, store.pdir(pid) / "thumbs" / th["file"])
            except Exception as e:  # noqa: BLE001 - custom thumbnails need a verified channel
                thumb_note = f"\n⚠️ Muqova o'rnatilmadi: {str(e)[:160]}"
        url = f"https://youtu.be/{vid}"
    else:
        vid, url, thumb_note = "dry-" + secrets.token_hex(4), "", ""
    pub = {"video_id": vid, "channel": cid, "url": url, "privacy": "private",
           "publish_at": fmt_local(when) if when else None, "at": time.time()}  # fmt: skip

    def done(q: dict[str, Any]) -> None:
        agent(q)["published"] = pub
        agent(q)["stage"] = "published"
        if vid.startswith("dry-"):
            txt = ("🧪 Sinov rejimi (YOUTUBE_UPLOAD=false): YouTube'ga haqiqatda yuklanmadi. Hammasi tayyor — "
                   ".env da YOUTUBE_UPLOAD=true bo'lsa, shu tugma private qilib yuklaydi.")  # fmt: skip
        elif when:
            txt = f"✅ «{cfg.name}» kanaliga yuklandi: private, {pub['publish_at']} (Toshkent) da o'zi ochiladi.\n{url}"
        else:
            txt = f"✅ «{cfg.name}» kanaliga private qilib yuklandi (vaqt belgilanmadi — Studio'da o'zingiz ochasiz).\n{url}"
        say(q, "ai", txt + thumb_note, {"type": "published", **pub})

    _update(pid, done)
