"""AI montage for Kadrix Studio: claude -p "watches" the uploaded footage (each clip's 10-frame filmstrip)
and the owner's brief, then plans the edit — order, in/out trims, speed, transitions, on-screen hook/label
texts, music and whoosh SFX on cuts, a cover flash. The plan is checked and repaired by rules (lengths,
pacing, black edges, the hook in the first second) before it becomes the timeline; the old timeline is kept
for one-tap undo. Offline (LLM_MODE=fake or claude unavailable) a rule plan is used."""

from __future__ import annotations

import logging
import secrets
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from factory.content.llm import run_skill_json
from factory.media import ffmpeg
from factory.settings import get_settings
from factory.studio import smart, store
from factory.studio.timeline import ANIMS, TRANSITIONS, Timeline, layout

log = logging.getLogger("factory")
MAX_ASSETS = 24
MIN_CLIP = 0.6

SCHEMA = {
    "type": "object",
    "required": ["clips", "notes"],
    "properties": {
        "aspect": {"enum": ["16:9", "9:16", "1:1", "4:5"]},
        "clips": {
            "type": "array",
            "minItems": 1,
            "maxItems": 120,
            "items": {
                "type": "object",
                "required": ["asset"],
                "properties": {
                    "asset": {"type": "string"},
                    "in": {"type": "number", "minimum": 0},
                    "out": {"type": "number", "minimum": 0},
                    "speed": {"type": "number", "minimum": 0.25, "maximum": 4},
                    "transition": {"enum": TRANSITIONS},
                    "why": {"type": "string"},
                },
            },
        },
        "texts": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "required": ["text", "start"],
                "properties": {
                    "text": {"type": "string", "minLength": 1, "maxLength": 60},
                    "start": {"type": "number", "minimum": 0},
                    "dur": {"type": "number", "minimum": 0.3, "maximum": 8},
                    "pos": {"enum": ["top", "middle", "bottom"]},
                    "anim": {"enum": ANIMS},
                },
            },
        },
        "music": {
            "type": "object",
            "properties": {
                "asset": {"type": "string"},
                "volume": {"type": "number", "minimum": 0, "maximum": 2},
            },
        },
        "sfx": {"type": "boolean"},
        "cover": {"type": "boolean"},
        "notes": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
    },
}


# ------------------------------------------------------------------------------- inputs
def _assets(p: dict[str, Any]) -> list[dict[str, Any]]:
    keep = ("id", "kind", "name", "dur", "w", "h", "has_audio")
    items = [
        {k: a.get(k) for k in keep}
        for a in p["assets"].values()
        if a["kind"] in ("video", "image", "audio") and not a["name"].startswith("ai_")
    ]
    items.sort(key=lambda a: smart.natural_key(a["name"]))
    return items[:MAX_ASSETS]


def _strips(p: dict[str, Any]) -> list[Path]:
    d = store.pdir(p["id"]) / "thumbs"
    out = []
    for a in _assets(p):
        if a["kind"] == "video":
            f = p["assets"][a["id"]].get("strip")
            if f and (d / f).exists():
                out.append(d / f)
    return out


# ------------------------------------------------------------------------------- the plan
def rule_plan(p: dict[str, Any], brief: str = "", target_s: float = 0.0) -> dict[str, Any]:
    """Offline plan: natural order, middle parts trimmed to fit the target, short-form pacing."""
    vids = [a for a in _assets(p) if a["kind"] == "video"]
    if not vids:
        return {"clips": [], "notes": ["Video yo'q"]}
    vertical = sum(1 for a in vids if (a.get("h") or 0) > (a.get("w") or 0)) * 2 > len(vids)
    total = sum(float(a["dur"] or 0) for a in vids)
    target = target_s or (min(total, 45.0) if vertical else total)
    share = target / max(total, 0.1)
    clips = []
    for i, a in enumerate(vids):
        dur = float(a["dur"] or 0)
        keep = max(MIN_CLIP, dur * min(share, 1.0))
        start = max(0.0, (dur - keep) / 2) if share < 1 else 0.0
        clips.append(
            {
                "asset": a["id"],
                "in": round(start, 2),
                "out": round(start + keep, 2),
                "transition": "none" if (i == 0 or vertical) else ("dissolve" if i % 3 else "fadeblack"),
            }
        )
    hook = (brief.strip().splitlines() or [""])[0][:40]
    music = next((a for a in _assets(p) if a["kind"] == "audio"), None)
    return {
        "aspect": "9:16" if vertical else "16:9",
        "clips": clips,
        "texts": [{"text": hook, "start": 0.0, "dur": 2.5, "pos": "top", "anim": "down"}] if hook else [],
        "music": {"asset": music["id"], "volume": 0.35} if music else {},
        "sfx": vertical,
        "cover": any(a["kind"] == "image" for a in _assets(p)),
        "notes": ["Qoidalar bo'yicha montaj (AI ishlamadi yoki o'chirilgan)"],
    }


def plan(p: dict[str, Any], brief: str, target_s: float = 0.0) -> dict[str, Any]:
    assets = _assets(p)
    strips = _strips(p)
    instr = (
        "AI MONTAGE. You are a senior short-form video editor. The owner uploaded the footage listed in "
        "CONTEXT.assets (seconds, size). For every video you get its filmstrip image: 10 frames left→right, "
        "evenly spaced over the clip (frame k ≈ (k+0.5)/10 × dur). Look at them, then plan the edit for the "
        "owner's brief: order, `in`/`out` seconds per clip (cut dead air, shaky starts, black frames; a clip "
        "may be used twice with different parts), `speed`, `transition` INTO each clip (first = none; Shorts: "
        "mostly hard cuts, a transition only where the mood changes), `texts` = on-screen hook in the first "
        "second (≤ 6 words, top) plus short labels where they help, `music` = one of the audio assets with a "
        "volume (0.2–0.5 under speech, 0.6–0.9 without), `sfx` = whoosh on transitions, `cover` = flash the "
        "first image asset ≤ 0.5 s at the start. Strong hook first: start on the most striking moment. "
        + (
            f"Target length: {target_s:.0f} s."
            if target_s
            else "Target length: what the footage and brief need."
        )
        + " `notes` = 3–6 short lines for the owner in Uzbek: what you did and why. Use only asset ids from "
        "CONTEXT.assets."
    )
    try:
        return run_skill_json(
            "video-editor",
            instr,
            SCHEMA,
            context={"brief": brief, "assets": assets},
            attachments=strips,
            fake=lambda: rule_plan(p, brief, target_s),
        )
    except Exception as e:  # noqa: BLE001
        log.warning("AI montaj rejasi claude orqali bo'lmadi, qoidalar: %s", e)
        return rule_plan(p, brief, target_s)


# ------------------------------------------------------------------------------- self-check
def check(p: dict[str, Any], pl: dict[str, Any], target_s: float = 0.0) -> tuple[dict[str, Any], list[str]]:
    """Repair the plan with hard rules. Returns (plan, what was fixed)."""
    fixes: list[str] = []
    A = p["assets"]
    clips = []
    for c in pl.get("clips", []):
        a = A.get(c.get("asset", ""))
        if not a or a["kind"] not in ("video", "image"):
            fixes.append("noma'lum fayl olib tashlandi")
            continue
        if a["kind"] == "image":
            clips.append({**c, "in": 0.0, "out": 0.0, "still": 2.5})
            continue
        dur = float(a.get("dur") or 0)
        i = min(max(float(c.get("in", 0) or 0), 0.0), max(dur - MIN_CLIP, 0.0))
        o = float(c.get("out", 0) or 0) or dur
        o = min(max(o, i + MIN_CLIP), dur)
        if i < 0.3:  # black/frozen frames at the very start of a phone clip
            t_in, _ = smart.black_edges(store.pdir(p["id"]) / "media" / a["file"], dur)
            if t_in > i and t_in < o - MIN_CLIP:
                i = t_in
                fixes.append(f"{a['name']}: boshidagi qora kadr kesildi")
        speed = min(max(float(c.get("speed", 1.0) or 1.0), 0.5), 2.0)
        clips.append({**c, "in": round(i, 3), "out": round(o, 3), "speed": speed})
    if not clips:
        return rule_plan(p), ["AI rejasi bo'sh edi — qoidalar bo'yicha montaj"]
    vertical = pl.get("aspect") in ("9:16", "4:5")
    clips[0]["transition"] = "none"
    if vertical:  # Shorts: rhythm comes from hard cuts
        trans = [k for k, c in enumerate(clips) if k and c.get("transition", "none") != "none"]
        if len(trans) > max(1, len(clips) // 3):
            for k in trans[1::2]:
                clips[k]["transition"] = "none"
            fixes.append("Shorts uchun o'tishlar kamaytirildi (tez kesish)")
    lengths = [
        ((c["out"] - c["in"]) / c.get("speed", 1.0)) if "still" not in c else c["still"] for c in clips
    ]
    total = sum(lengths)
    if target_s and total > target_s * 1.15:
        k = target_s / total
        for c, n in zip(clips, lengths, strict=True):
            if "still" in c:
                c["still"] = max(1.0, c["still"] * k)
                continue
            keep = max(MIN_CLIP, n * k) * c.get("speed", 1.0)
            c["out"] = round(c["in"] + keep, 3)
        fixes.append(f"uzunlik {total:.0f}s → ~{target_s:.0f}s ga qisqartirildi")
        total = target_s
    texts = []
    for x in pl.get("texts", []) or []:
        st = min(max(float(x.get("start", 0)), 0.0), max(total - 0.5, 0.0))
        texts.append({**x, "start": round(st, 2), "dur": min(float(x.get("dur", 2.0) or 2.0), 6.0)})
    if texts and min(x["start"] for x in texts) > 1.0:
        first = min(texts, key=lambda x: x["start"])
        first["start"] = 0.0
        fixes.append("hook yozuvi birinchi soniyaga ko'chirildi")
    music = pl.get("music") or {}
    if music.get("asset") and (A.get(music["asset"]) or {}).get("kind") != "audio":
        music = {}
        fixes.append("musiqa fayli topilmadi")
    return {**pl, "clips": clips, "texts": texts, "music": music}, fixes


# ------------------------------------------------------------------------------- building the timeline
def _font(size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(get_settings().font_path, size)
    except OSError:
        return ImageFont.load_default(size)


def text_png(text: str, out: Path, width: int = 1600) -> Path:
    """Bold white words with a black outline on transparency (an overlay asset)."""
    f = _font(int(width / 11))
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lines, cur = [], ""
    for w in text.upper().split():
        trial = f"{cur} {w}".strip()
        if probe.textlength(trial, font=f) <= width * 0.92 or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    lh = int(f.size * 1.18)
    img = Image.new("RGBA", (width, lh * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for k, line in enumerate(lines):
        tw = d.textlength(line, font=f)
        d.text(
            ((width - tw) / 2, 20 + k * lh), line, font=f, fill="white", stroke_width=10, stroke_fill="black"
        )
    img.save(out)
    return out


def whoosh(out: Path) -> Path:
    ffmpeg.run(
        [
            "-f", "lavfi", "-i", "anoisesrc=d=0.55:c=pink:a=0.6",
            "-af", "highpass=f=400,lowpass=f=5000,afade=t=in:d=0.25,afade=t=out:st=0.25:d=0.3,volume=0.8",
            "-ar", "44100", str(out),
        ]
    )  # fmt: skip
    return out


def _add_generated(p: dict[str, Any], src: Path, name: str) -> dict[str, Any]:
    tmp = store.pdir(p["id"]) / "media" / f"_up_{secrets.token_hex(4)}{src.suffix}"
    src.replace(tmp)
    return store.add_asset(p, tmp, name)


def build(p: dict[str, Any], pl: dict[str, Any]) -> dict[str, Any]:
    """Plan -> timeline dict (validated). Adds text PNGs / whoosh as `ai_*` assets of the project
    (earlier ones stay: the undo timeline may still use them)."""
    work = store.pdir(p["id"]) / "cache"
    work.mkdir(exist_ok=True)
    clips = []
    for k, c in enumerate(pl["clips"]):
        clips.append(
            {
                "id": f"c{k:02d}{secrets.token_hex(2)}",
                "asset": c["asset"],
                "in": c.get("in", 0.0),
                "out": c.get("out", 0.0),
                "speed": c.get("speed", 1.0),
                "still": c.get("still", 2.5),
                "volume": 1.0,
                "transition": {"type": c.get("transition", "none") if k else "none", "dur": 0.35},
            }
        )
    out = {**Timeline().output.model_dump(), "aspect": pl.get("aspect") or "16:9"}
    tl = Timeline.model_validate({"clips": clips, "output": out})
    lay, main = layout(tl, store.durations(p))
    overlays, audio = [], []
    imgs = [a for a in _assets(p) if a["kind"] == "image"]
    if pl.get("cover") and imgs:
        overlays.append({"id": "ocover", "asset": imgs[0]["id"], "start": 0.0, "dur": 0.4, "full": True,
                         "w": 1.0, "anim_in": "none", "anim_out": "fade", "anim_dur": 0.12})  # fmt: skip
    ypos = {"top": 0.16, "middle": 0.5, "bottom": 0.78}
    for k, x in enumerate(pl.get("texts", [])):
        png = text_png(x["text"], work / f"ai_text_{k}.png")
        a = _add_generated(p, png, f"ai_text_{k + 1}.png")
        overlays.append({"id": f"otext{k}", "asset": a["id"], "start": x["start"], "dur": x.get("dur", 2.0),
                         "lane": 1, "x": 0.5, "y": ypos.get(x.get("pos", "top"), 0.16), "w": 0.9,
                         "anim_in": x.get("anim", "fade"), "anim_out": "fade", "anim_dur": 0.2})  # fmt: skip
    music = pl.get("music") or {}
    if music.get("asset"):
        audio.append({"id": "amusic", "asset": music["asset"], "start": 0.0, "dur": 0.0,
                      "volume": float(music.get("volume", 0.4)), "fade_in": 0.3, "fade_out": 1.5, "duck": True})  # fmt: skip
    cuts = [x for x in lay if x["trans"] > 0][:20]
    if pl.get("sfx") and cuts:
        w = _add_generated(p, whoosh(work / "ai_whoosh.wav"), "ai_whoosh.wav")
        for k, x in enumerate(cuts):
            audio.append({"id": f"asfx{k}", "asset": w["id"], "start": max(0.0, x["start"] - 0.1), "dur": 0.55,
                          "volume": 0.5, "fade_in": 0.0, "fade_out": 0.1, "duck": False})  # fmt: skip
    final = Timeline.model_validate({"clips": clips, "overlays": overlays, "audio": audio, "output": out})
    return final.model_dump(by_alias=True)


def run(pid: str, brief: str, target_s: float = 0.0) -> dict[str, Any]:
    """Plan → check → timeline. Saves the old timeline in `ai_prev` and the notes in `ai_notes`."""
    p = store.load(pid)
    if not any(a["kind"] == "video" for a in p["assets"].values()):
        raise store.StudioError("no_video")
    pl = plan(p, brief, target_s)
    pl, fixes = check(p, pl, target_s)
    with store._lock:
        p = store.load(pid)
        prev = p["timeline"]
        p["timeline"] = build(p, pl)
        p["ai_prev"] = prev
        p["ai_notes"] = list(pl.get("notes", []))[:8] + [f"✔ {f}" for f in fixes]
        p["ai_brief"] = brief[:500]
        store.save(p)
    return p


def undo(pid: str) -> dict[str, Any]:
    with store._lock:
        p = store.load(pid)
        if p.get("ai_prev") is None:
            raise store.StudioError("nothing_to_undo")
        p["timeline"], p["ai_prev"] = p["ai_prev"], None
        store.save(p)
    return p
