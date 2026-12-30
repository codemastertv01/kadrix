"""Channel DNA: watch the channel's own videos and learn its character, look, sound and format.

New videos must look like the channel, not like a template. On connect (and on demand) we download a
handful of the channel's public videos, sample frames, measure narration with Whisper, and ask Claude
(skill `channel-dna`) to write a reusable profile: character bible, visual style, audio, format,
title pattern, topics and the production settings that fit."""

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

from factory.channel_config import load_config, save_config
from factory.content.llm import run_skill_json
from factory.content.schemas import DNA
from factory.media import ffmpeg
from factory.settings import get_settings
from factory.timeutil import utcnow

log = logging.getLogger("factory")
MAX_VIDEOS = 6


def work_dir(cid: str) -> Path:
    d = get_settings().production_dir / "_dna" / cid
    d.mkdir(parents=True, exist_ok=True)
    return d


def ref_dir(cid: str) -> Path:
    """Character reference frames (used as Veo reference images and shown with Flow prompts)."""
    return get_settings().config_dir / f"{cid}_ref"


def ref_images(cid: str) -> list[Path]:
    d = ref_dir(cid)
    return sorted(d.glob("ref_*.jpg"))[:3] if d.exists() else []


def pick_videos(videos: list[dict[str, Any]], n: int = MAX_VIDEOS) -> list[dict[str, Any]]:
    """Half most viewed (what works), half most recent (current style); public, not too long."""
    pool = [v for v in videos if v.get("privacy", "public") == "public" and 0 < v.get("duration_s", 0) <= 900]
    top = sorted(pool, key=lambda v: -v.get("views", 0))[: n // 2]
    recent = sorted(pool, key=lambda v: v.get("published_at", ""), reverse=True)
    out = list(top)
    for v in recent:
        if len(out) >= n:
            break
        if v not in out:
            out.append(v)
    return out


def download(video_id: str, out_dir: Path, timeout: int = 300) -> Path | None:
    """The owner's own public video, 480p, via yt-dlp. None when unavailable."""
    out = out_dir / f"{video_id}.mp4"
    if out.exists():
        return out
    if not shutil.which("yt-dlp"):
        log.warning("yt-dlp yo'q: kanal videolari tahlil qilinmaydi")
        return None
    cmd = ["yt-dlp", "-q", "--no-playlist", "-f", "b[height<=480]/bv*[height<=480]+ba/b"]
    node = _node()
    if node:
        cmd += ["--js-runtimes", f"node:{node}"]
    cmd += ["--merge-output-format", "mp4", "-o", str(out), f"https://www.youtube.com/watch?v={video_id}"]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        log.warning("yt-dlp %s: vaqt tugadi", video_id)
    return out if out.exists() else None


def _node() -> str | None:
    """yt-dlp needs a JS runtime for YouTube; nvm installs are not on a service's PATH."""
    found = shutil.which("node")
    if found:
        return found
    cands = sorted(Path.home().glob(".nvm/versions/node/*/bin/node"), reverse=True)
    return str(cands[0]) if cands else None


def sample_frames(video: Path, out_dir: Path, tag: str, n: int = 4) -> tuple[Path, list[Path]]:
    """n frames + one contact sheet (what Claude looks at)."""
    d = ffmpeg.duration(video)
    frames = []
    for i in range(n):
        p = out_dir / f"{tag}f{i}.jpg"
        t = d * (0.08 + 0.84 * i / max(n - 1, 1))
        ffmpeg.run(["-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=-2:480", str(p)])
        frames.append(p)
    sheet = out_dir / f"{tag}_sheet.jpg"
    ins = [x for f in frames for x in ("-i", str(f))]
    ffmpeg.run([*ins, "-filter_complex", f"hstack=inputs={len(frames)},scale=-2:360", str(sheet)])
    return sheet, frames


def audio_profile(video: Path) -> dict[str, Any]:
    """Is there narration? Words per second, language and a transcript excerpt (Whisper, CPU)."""
    info = ffmpeg.probe(video)
    if not any(s["codec_type"] == "audio" for s in info["streams"]):
        return {"has_audio": False, "narration_wps": 0.0}
    dur = float(info["format"]["duration"]) or 1.0
    try:
        import faster_whisper  # noqa: F401 - availability check
        import numpy as np
    except ImportError:
        return {"has_audio": True, "narration_wps": None, "note": "whisper o'rnatilmagan"}
    pcm = video.with_suffix(".pcm")
    ffmpeg.run(["-i", str(video), "-ac", "1", "-ar", "16000", "-f", "s16le", str(pcm)])
    model = _whisper()
    pcm_audio = np.fromfile(pcm, dtype=np.int16).astype(np.float32) / 32768
    segs, wi = model.transcribe(pcm_audio, vad_filter=True)
    text = " ".join(s.text.strip() for s in segs).strip()
    pcm.unlink(missing_ok=True)
    words = len(text.split())
    return {
        "has_audio": True,
        "narration_wps": round(words / dur, 2),
        "language": wi.language,
        "transcript": text[:600],
    }


_MODEL = None


def _whisper():
    global _MODEL
    if _MODEL is None:
        from faster_whisper import WhisperModel

        _MODEL = WhisperModel("small", device="cpu", compute_type="int8")
    return _MODEL


def _recent_videos(cid: str) -> list[dict[str, Any]]:
    reports = sorted((get_settings().reports_dir / cid).glob("audit-*.json"))
    if reports:
        return json.loads(reports[-1].read_text("utf-8")).get("videos", [])
    from factory.youtube.auth import get_credentials
    from factory.youtube.data import YouTubeDataClient

    data = YouTubeDataClient(get_credentials(cid))
    return data.recent_videos(data.my_channel(), 25)


INSTRUCTION = (
    "You are watching a YouTube channel to learn its DNA so new videos look and sound exactly like it. "
    "Each attached image is a contact sheet of 4 frames from one video; sheet k (1-based, in the order of "
    "`videos`) holds frames named v<k>f0..v<k>f3 from left to right. Using the sheets, titles, durations "
    "and audio profiles (narration_wps < 0.4 means essentially no narration), describe: the recurring "
    "character if any (prompt = one precise English paragraph usable verbatim in every image/video prompt: "
    "species/age look, hair, eyes, outfit, colours, art style; best_frames = up to 3 frame names that show "
    "the character most clearly, front-facing first), the visual style (medium, setting, palette, camera, "
    "and prompt_suffix = an English style suffix to append to every scene prompt), audio (narration or not, "
    "voice style, music, sound effects, language), format (typical short length in seconds, scenes per "
    "short, whether captions or text overlays are used, structure), the title pattern with 3 real examples, "
    "main topics, and recommended settings: visual_mode (veo for AI footage with a character/realistic "
    "scenes, motion only for code/text explainers, image for slideshows), voiceover and captions booleans. "
    "Write `summary` in Uzbek (3-5 sentences for the channel owner); everything else in English."
)


def analyze(cid: str, apply: bool = True, videos: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    cfg = load_config(cid)
    wd = work_dir(cid)
    chosen = pick_videos(videos if videos is not None else _recent_videos(cid))
    sheets, frames_by_name, metas = [], {}, []
    for v in chosen:
        path = download(v["id"], wd)
        if not path:
            continue
        try:
            sheet, frames = sample_frames(path, wd, f"v{len(sheets) + 1}")
            prof = audio_profile(path)
        except Exception as e:  # noqa: BLE001 - one broken video must not stop the analysis
            log.warning("DNA %s: %s", v["id"], e)
            continue
        sheets.append(sheet)
        for i, f in enumerate(frames):
            frames_by_name[f"v{len(sheets)}f{i}"] = f
        metas.append(
            {
                "title": v.get("title", ""),
                "duration_s": v.get("duration_s"),
                "format": v.get("format"),
                "views": v.get("views"),
                "audio": prof,
            }
        )
    if not sheets:
        raise RuntimeError("Kanal videolarini yuklab bo'lmadi (yt-dlp/node yoki videolar private)")
    titles = [v.get("title", "") for v in (videos or [])][:30] or [m["title"] for m in metas]
    dna = run_skill_json(
        "channel-dna",
        INSTRUCTION,
        DNA,
        context={
            "channel": cfg.model_dump(include={"name", "niche", "style", "audience", "language"}),
            "videos": metas,
            "other_titles": titles,
        },
        attachments=sheets,
        fake=lambda: _fake(metas),
    )
    # character reference frames
    refs = [frames_by_name[n] for n in dna.get("character", {}).get("best_frames", []) if n in frames_by_name]
    if dna.get("character", {}).get("present") and refs:
        rd = ref_dir(cid)
        if rd.exists():
            shutil.rmtree(rd)
        rd.mkdir(parents=True)
        for i, f in enumerate(refs[:3], 1):
            shutil.copy(f, rd / f"ref_{i}.jpg")
    dna["analyzed_at"] = utcnow().isoformat(timespec="seconds")
    dna["videos"] = [m["title"] for m in metas]
    cfg.dna = dna
    if apply:
        apply_recommendations(cfg)
    save_config(cfg)
    _write_report(cid, dna)
    return dna


def apply_recommendations(cfg) -> None:
    """Make production match the channel. Owner can still change everything in Settings."""
    dna = cfg.dna
    rec = dna.get("recommend", {})
    if rec.get("visual_mode") in ("veo", "motion", "image", "flow"):
        cfg.visual_mode = rec["visual_mode"]
    cfg.voiceover = bool(rec.get("voiceover", cfg.voiceover))
    cfg.captions = bool(rec.get("captions", cfg.captions))
    vs = dna.get("visual_style", {})
    style = ", ".join(x for x in (vs.get("medium"), vs.get("setting"), vs.get("palette")) if x)
    if style:
        cfg.style = style[:300]
    n = (dna.get("format") or {}).get("short_len_s")
    if n:
        cfg.short_target_s = int(max(10, min(60 if cfg.visual_mode in ("veo", "flow") else 180, round(n))))


def _write_report(cid: str, dna: dict[str, Any]) -> Path:
    d = get_settings().reports_dir / cid
    d.mkdir(parents=True, exist_ok=True)
    ch, vs, au, fm = dna["character"], dna["visual_style"], dna["audio"], dna.get("format", {})
    lines = [
        f"# Kanal DNK — {cid} ({dna['analyzed_at'][:10]})",
        "",
        dna["summary"],
        "",
        "## Qahramon",
        (ch.get("prompt") or "—") if ch.get("present") else "Doimiy qahramon yo'q.",
        "",
        "## Uslub",
        f"{vs.get('medium', '')} · {vs.get('setting', '')} · {vs.get('palette', '')}",
        f"Prompt qo'shimchasi: {vs.get('prompt_suffix', '')}",
        "",
        "## Ovoz",
        f"Hikoya ovozi: {'bor' if au.get('narration') else 'yoq'} · {au.get('voice_style', '')}",
        f"Ovoz effektlari: {au.get('sfx', '')}",
        "",
        "## Format",
        f"Short ~{fm.get('short_len_s', '?')} s, {fm.get('scenes_per_short', '?')} sahna, subtitr: "
        f"{'ha' if fm.get('captions') else 'yoq'}",
        f"Sarlavha andozasi: {dna.get('titles', {}).get('pattern', '')}",
        "",
        "## Tahlil qilingan videolar",
        *[f"- {t}" for t in dna.get("videos", [])],
    ]
    p = d / f"dna-{dna['analyzed_at'][:10]}.md"
    p.write_text("\n".join(lines) + "\n", "utf-8")
    return p


def _fake(metas: list[dict[str, Any]]) -> dict[str, Any]:
    narr = any((m["audio"].get("narration_wps") or 0) >= 0.4 for m in metas)
    return {
        "summary": "Namuna DNK (LLM_MODE=fake).",
        "character": {"present": False},
        "visual_style": {"medium": "live action", "prompt_suffix": "cinematic, soft light"},
        "audio": {"narration": narr},
        "format": {"short_len_s": 30, "scenes_per_short": 4, "captions": narr},
        "titles": {"pattern": "Topic | hook", "examples": [m["title"] for m in metas[:3]]},
        "topics": [],
        "recommend": {"visual_mode": "veo", "voiceover": narr, "captions": narr},
    }


def is_running(cid: str) -> bool:
    """True only while the analysis thread is alive. A restart kills the thread but the stored status
    stays "running" — that used to block the study (and character extraction) forever."""
    import threading

    return any(t.name == f"dna-{cid}" and t.is_alive() for t in threading.enumerate())


def status(cid: str) -> str:
    from factory.db import kv_get

    st = kv_get(f"dna_status:{cid}")
    if st == "running" and not is_running(cid):
        return "interrupted"
    return st


def start_background(cid: str, notify: bool = True) -> None:
    """Run the analysis in a thread (connect / re-analyze) and tell the owner what was learned."""
    import threading

    from factory.db import kv_set

    def run() -> None:
        kv_set(f"dna_status:{cid}", "running")
        try:
            dna = analyze(cid)
            kv_set(f"dna_status:{cid}", "done")
            if notify:
                from factory.notify.events import notify_event

                cfg = load_config(cid)
                notify_event(
                    cid,
                    "dna_ready",
                    f"channel/{cid}/settings",
                    summary=dna.get("summary", ""),
                    mode=cfg.visual_mode,
                    voice="on" if cfg.voiceover else "off",
                )
                if (dna.get("character") or {}).get("present"):
                    ask_character(cid)
            if (dna.get("character") or {}).get("present"):
                from factory import characters

                characters.from_dna(cid)  # draft card for the owner to approve
        except Exception as e:  # noqa: BLE001
            log.exception("DNA %s", cid)
            kv_set(f"dna_status:{cid}", "error: " + str(e)[:200])

    threading.Thread(target=run, name=f"dna-{cid}", daemon=True).start()


def ask_character(cid: str) -> None:
    """Ask the owner for an official character image and the character's voice (bot keeps listening)."""
    from factory.db import kv_set
    from factory.notify.events import notify_event
    from factory.users import owner_chat

    chat = owner_chat(cid)
    kv_set(f"await_ref:{chat}", cid)
    kv_set(f"await_voice:{chat}", cid)
    kv_set(f"refcount:{cid}", "0")
    notify_event(cid, "ask_character", f"channel/{cid}/settings")


def save_owner_ref(cid: str, src: Path) -> int:
    """Owner-supplied character image(s) replace the auto-picked frames; up to 3. Returns its number."""
    from factory.db import kv_get, kv_set

    n = int(kv_get(f"refcount:{cid}") or 0) + 1
    rd = ref_dir(cid)
    if n == 1 and rd.exists():
        shutil.rmtree(rd)
    rd.mkdir(parents=True, exist_ok=True)
    n = min(n, 3)
    ffmpeg.run(["-i", str(src), "-vf", "scale='min(1280,iw)':-2", "-q:v", "3", str(rd / f"ref_{n}.jpg")])
    src.unlink(missing_ok=True)
    _to_main_character(cid, rd / f"ref_{n}.jpg", fresh=n == 1)
    kv_set(f"refcount:{cid}", str(n))
    return n


def _to_main_character(cid: str, img: Path, fresh: bool) -> None:
    """The owner's character image also goes to the main character card (and approves it)."""
    from factory import characters

    try:
        card = characters.main(cid)
        if fresh and card.get("source") == "dna" and card.get("status") == "draft":
            for old in characters.images(cid, card["id"]):
                old.unlink()
        characters.add_image(cid, card["id"], img)
        if card.get("status") != "approved":
            characters.save(cid, {"status": "approved"}, card["id"])
    except Exception as e:  # noqa: BLE001
        log.warning("personaj kartasiga rasm qo'shilmadi: %s", e)
