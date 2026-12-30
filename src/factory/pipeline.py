"""Per-slot production pipeline. Every step is idempotent: it skips when its output exists."""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlmodel import select

from factory import budget
from factory.budget import PaidCallRefused
from factory.channel_config import ChannelConfig, load_config
from factory.content.context import slot_context
from factory.content.ideas import generate_ideas
from factory.content.package import make_package
from factory.content.script import write_script
from factory.content.storyboard import make_storyboard
from factory.db import PublishSlot, session
from factory.media import audio, edit, images, motion, subtitles, tts
from factory.media.qa import run_qa
from factory.media.specs import aspect_for, size_for
from factory.media.veo import VeoClient
from factory.settings import get_settings
from factory.timeutil import utcnow

log = logging.getLogger("factory")

STEPS = [
    "ideas",
    "script",
    "storyboard",
    "visuals",
    "voice",
    "assemble",
    "captions",
    "audio",
    "render",
    "qa",
    "package",
    "thumbnail",
    "intro",
]


class AwaitingClips(RuntimeError):
    """Flow mode: the owner still has to make these scene clips in Google Flow."""

    def __init__(self, scenes: list[int]):
        super().__init__(f"Flow kliplari kutilmoqda: {scenes}")
        self.scenes = scenes


def flow_clip(d: Path, n: int) -> Path:
    return d / "clips" / f"flow_{n:02d}.mp4"


class QAFailed(RuntimeError):
    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def slot_dir(slot_id: str) -> Path:
    d = get_settings().production_dir / slot_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _save(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


class Production:
    def __init__(self, slot: PublishSlot, cfg: ChannelConfig | None = None):
        self.slot = slot
        self.cfg = cfg or load_config(slot.channel_id)
        self.dir = slot_dir(slot.id)
        self.ctx = slot_context(self.cfg, slot)
        self.size = size_for(slot.format)
        self.target = float(self.ctx["slot"]["target_s"])
        self.tts_engine = ""  # one-job override (paid ElevenLabs voice from Telegram)

    # ---- content -------------------------------------------------------
    def step_ideas(self) -> None:
        if (self.dir / "idea.json").exists():
            return
        with session() as s:
            recent = [
                x.title
                for x in s.exec(
                    select(PublishSlot)
                    .where(PublishSlot.channel_id == self.slot.channel_id, PublishSlot.title != "")
                    .order_by(PublishSlot.publish_at.desc())
                    .limit(30)
                )
            ]
        generate_ideas(self.ctx, self.dir, recent)

    def idea(self) -> dict[str, Any]:
        ideas = _load(self.dir / "idea.json")
        return ideas["ideas"][ideas["best"]]

    def step_script(self) -> None:
        if not (self.dir / "script.json").exists():
            write_script(self.ctx, self.idea(), self.dir)

    def script(self) -> dict[str, Any]:
        return _load(self.dir / "script.json")

    def step_storyboard(self) -> None:
        if not (self.dir / "storyboard.json").exists():
            economy = (
                self.slot.economy or budget.economy_mode(self.slot.channel_id)
                if not get_settings().dry_run
                else self.slot.economy
            )
            make_storyboard(self.ctx, self.script(), self.dir, economy=economy)

    def storyboard(self) -> dict[str, Any]:
        return _load(self.dir / "storyboard.json")

    # ---- media ---------------------------------------------------------
    def step_visuals(self) -> None:
        sb = self.storyboard()
        clips = self.dir / "clips"
        clips.mkdir(exist_ok=True)
        veo = VeoClient(self.slot.channel_id)
        refs = self._ref_images()
        character = bool((self.cfg.dna.get("character") or {}).get("present"))
        missing: list[int] = []
        for sc in sb["scenes"]:
            n, dur = sc["n"], float(sc["duration_s"])
            norm = clips / f"norm_{n:02d}.mp4"
            if norm.exists():
                continue
            used = sc["kind"]
            if used == "flow" or (used == "veo" and flow_clip(self.dir, n).exists()):
                src = flow_clip(self.dir, n)
                if not src.exists():
                    missing.append(n)
                    continue
                edit.normalize_clip(
                    src, dur, self.size, norm, zoom=False, audio_out=clips / f"ca_{n:02d}.wav"
                )
                sc["kind_used"] = "flow"
                continue
            if used == "motion":
                motion.render_scene(
                    sc.get("motion") or {"type": "title", "title": sc["on_screen_text"]}, self.size, dur, norm
                )
            if used == "veo":
                raw = clips / f"veo_{n:02d}.mp4"
                try:
                    if (
                        not raw.exists()
                        and get_settings().dry_run
                        and (character or get_settings().youtube_upload)
                    ):
                        # DRY_RUN would make a test-pattern clip; a real channel gets a Flow request instead
                        raise PaidCallRefused("DRY_RUN")
                    if not raw.exists():
                        veo.generate(
                            sc["visual_prompt"],
                            self.size,
                            aspect_for(self.slot.format),
                            raw,
                            label=sc["on_screen_text"],
                            duration_s=min(dur, 8.0),
                            reference_images=self._ref_images(sc.get("characters"))
                            if sc.get("characters")
                            else refs,
                        )
                    edit.normalize_clip(
                        raw, dur, self.size, norm, zoom=not character, audio_out=clips / f"ca_{n:02d}.wav"
                    )
                except PaidCallRefused as e:
                    if character or self.cfg.visual_mode == "veo":
                        log.info("scene %d: Veo ruxsat etilmadi -> Google Flow (%s)", n, e)
                        sc["kind"] = "flow"
                        missing.append(n)
                        continue
                    log.info("scene %d: Veo o'rniga rasm (%s)", n, e)
                    used = "image"
            if used == "image":
                img = images.scene_image(
                    self.slot.channel_id, sc["visual_prompt"], self.size, clips / f"img_{n:02d}.png"
                )
                # Ken-Burns output already has the exact size/fps/length -> no second encode
                images.image_to_clip(img, dur, self.size, norm, zoom_in=n % 2 == 1)
            sc["kind_used"] = used
        _save(self.dir / "storyboard.json", sb)
        if missing:
            raise AwaitingClips(missing)

    def _ref_images(self, ids: list[str] | None = None) -> list[Path]:
        from factory.characters import ref_images

        return ref_images(self.slot.channel_id, ids)

    def flow_status(self) -> tuple[list[int], list[int]]:
        """(scenes needing a Flow clip, scenes still missing one)."""
        need = [sc["n"] for sc in self.storyboard()["scenes"] if sc["kind"] == "flow"]
        return need, [n for n in need if not flow_clip(self.dir, n).exists()]

    def step_voice(self) -> None:
        if (self.dir / "voice.wav").exists() and (self.dir / "words.json").exists():
            return
        work = self.dir / "voice"
        work.mkdir(exist_ok=True)
        parts, words, t = [], [], 0.0
        for sc in self.storyboard()["scenes"]:
            dur = float(sc["duration_s"])
            if not self.cfg.voiceover or not sc["voiceover"].strip() or sc.get("veo_speech"):
                wav = work / f"vo_{sc['n']:02d}.wav"
                audio.silence(dur, wav)
                parts.append(wav)
                t += dur
                continue
            wav, w = tts.scene_voice(
                sc["voiceover"],
                dur,
                work,
                sc["n"],
                self.cfg.language,
                self.slot.channel_id,
                self.cfg.voice,
                self.cfg.voice_rate,
                engine=self.tts_engine,
            )
            parts.append(wav)
            words += [
                {"word": x["word"], "start": round(x["start"] + t, 3), "end": round(x["end"] + t, 3)}
                for x in w
            ]
            t += dur
        edit.concat_audio(parts, self.dir / "voice.wav")
        _save(self.dir / "words.json", words)

    # ---- edit ----------------------------------------------------------
    def montaged(self) -> bool:
        """True when Montaj Pro produced final.mp4 (captions/audio/render are then already done)."""
        return (self.dir / "montaj.json").exists() and (self.dir / "final.mp4").exists()

    def step_assemble(self) -> None:
        if self.cfg.editor == "montaj_pro" and not self.montaged():
            try:
                self._montaj()
                return
            except Exception as e:  # noqa: BLE001 - never lose a video because of the external editor
                log.warning("%s: Montaj Pro ishlamadi, ichki montaj ishlatiladi: %s", self.slot.id, e)
                (self.dir / "final.mp4").unlink(missing_ok=True)
        if self.montaged():
            return
        out = self.dir / "video_raw.mp4"
        if not out.exists():
            clips = [self.dir / "clips" / f"norm_{sc['n']:02d}.mp4" for sc in self.storyboard()["scenes"]]
            edit.concat_video(clips, out)

    def _montaj(self) -> None:
        from factory.media import montaj_pro

        scenes = self.storyboard()["scenes"]
        texts_dir = self.dir / "voice"
        texts = []
        for sc in scenes:
            tp = texts_dir / f"text_{sc['n']:02d}.txt"
            tp.write_text(sc["voiceover"], "utf-8")
            texts.append(tp)
        music = audio.pick_music(get_settings().music_dir, self.slot.id)
        out = self.dir / "final.mp4"
        cmd = montaj_pro.build_cmd(
            clips=[self.dir / "clips" / f"norm_{sc['n']:02d}.mp4" for sc in scenes],
            voices=[texts_dir / f"vo_{sc['n']:02d}.wav" for sc in scenes],
            texts=texts,
            out=out,
            fmt=self.slot.format,
            language=self.cfg.language,
            style=self.cfg.montaj.model_dump(),
            seed=montaj_pro.seed_for(self.slot.id),
            music=music,
            title=self.idea().get("title", ""),
            motion=self.cfg.visual_mode == "motion",
        )
        man = montaj_pro.render(cmd, out)
        srt = self.dir / "final.srt"
        if srt.exists():
            srt.replace(self.dir / "captions.srt")
        _save(self.dir / "montaj.json", {"style": man.get("style", {}), "duration": man.get("duration")})

    def step_captions(self) -> None:
        if (self.dir / "captions.ass").exists() or self.montaged():
            return
        words = _load(self.dir / "words.json") if self.cfg.captions else []
        if words and not get_settings().dry_run:
            words = subtitles.whisper_align(self.dir / "voice.wav", words, self.cfg.language)
        subtitles.write_srt(words, self.dir / "captions.srt")
        subtitles.write_ass(words, self.dir / "captions.ass", self.size, style=self.style()["captions"])

    def step_audio(self) -> None:
        out = self.dir / "audio.wav"
        if not out.exists() and not self.montaged():
            music = audio.pick_music(get_settings().music_dir, self.slot.id)
            scenes = self.storyboard()["scenes"]
            total = sum(float(sc["duration_s"]) for sc in scenes)
            bed = None
            beds = [self.dir / "clips" / f"ca_{sc['n']:02d}.wav" for sc in scenes]
            if any(b.exists() for b in beds):  # keep the clips' own sound (ASMR, Veo/Flow audio)
                for sc, b in zip(scenes, beds, strict=True):
                    if not b.exists():
                        audio.silence(float(sc["duration_s"]), b)
                bed = edit.concat_audio(beds, self.dir / "clip_audio.wav")
            mix = self.style()["mix"]
            audio.mix_and_normalize(
                self.dir / "voice.wav",
                music,
                total,
                out,
                bed=bed,
                narration=self.cfg.voiceover,
                music_gain=mix["music"],
                bed_gain=mix["clip"],
                voice_gain=mix["voice"],
            )

    def step_render(self) -> None:
        out = self.dir / "final.mp4"
        if not out.exists():
            on = self.cfg.captions and self.style()["captions"].get("on", True)
            ass = self.dir / "captions.ass" if on else None
            edit.final_render(self.dir / "video_raw.mp4", self.dir / "audio.wav", ass, out)

    def step_qa(self) -> None:
        qa_path = self.dir / "qa.json"
        if qa_path.exists() and _load(qa_path)["pass"]:
            return
        text = " ".join(sc["voiceover"] for sc in self.storyboard()["scenes"])
        tol = 2.0 if self.slot.format == "short" else 10.0
        res = run_qa(
            self.dir / "final.mp4",
            self.dir / "captions.srt",
            text,
            self.target,
            self.size,
            self.dir,
            tolerance_s=tol,
        )
        if not res["pass"]:
            raise QAFailed(res["reasons"])

    # ---- packaging -----------------------------------------------------
    def step_package(self) -> None:
        if not (self.dir / "package.json").exists():
            make_package(self.ctx, self.idea(), self.script(), self.dir)

    def step_thumbnail(self) -> None:
        if (self.dir / "thumbnail.jpg").exists():
            return
        pkg = _load(self.dir / "package.json")["package"]
        bg = self.dir / "clips" / "thumb_bg.jpg"
        from factory.media import ffmpeg

        src = self.dir / "video_raw.mp4"
        if not src.exists():
            src = self.dir / "final.mp4"  # Montaj Pro edit
        ffmpeg.run(["-ss", "1.0", "-i", str(src), "-frames:v", "1", str(bg)])
        tsize = (1280, 720)  # YouTube thumbnail is 16:9 for both formats
        n = 1 if self.slot.format == "short" else 3  # long: A/B candidates
        for v in range(n):
            name = "thumbnail.jpg" if v == 0 else f"thumbnail_{chr(65 + v)}.jpg"
            images.thumbnail(pkg["thumbnail_text"], tsize, self.dir / name, background=bg, variant=v)
        if n > 1:  # keep A explicitly named too
            (self.dir / "thumbnail_A.jpg").write_bytes((self.dir / "thumbnail.jpg").read_bytes())

    # ---- owner edits (natural-language revisions write style.json) -------
    def style(self) -> dict[str, Any]:
        p = self.dir / "style.json"
        st = _load(p) if p.exists() else {}
        return {
            "captions": {"on": True, "anim": "fade", "pos": "bottom", "size": 1.0, "color": "yellow"}
            | st.get("captions", {}),
            "mix": {"music": 1.0, "clip": 1.0, "voice": 1.0} | st.get("mix", {}),
        }

    # ---- cover intro (thumbnail flash at the start, ≤ 0.5 s) -------------
    def intro_state(self) -> dict[str, Any]:
        p = self.dir / "intro.json"
        return _load(p) if p.exists() else {}

    def intro_wanted(self) -> bool:
        st = self.intro_state()
        return bool(st["on"]) if "on" in st else self.cfg.cover_intro_s > 0

    def step_intro(self) -> None:
        from factory.media import cover

        st = self.intro_state()
        if not self.intro_wanted() or st.get("applied") or not (self.dir / "final.mp4").exists():
            return
        body, final = self.dir / "final_body.mp4", self.dir / "final.mp4"
        if not body.exists():
            final.replace(body)
        frame = self.dir / "cover_frame.jpg"
        if not frame.exists():
            pkg = _load(self.dir / "package.json")["package"]
            bg = self.dir / "clips" / "thumb_bg.jpg"
            images.thumbnail(pkg["thumbnail_text"], self.size, frame, background=bg if bg.exists() else None)
        secs = cover.clamp(self.cfg.cover_intro_s or cover.DEFAULT_S)
        cover.prepend_cover(body, frame, secs, self.size, final)
        _save(self.dir / "intro.json", {**st, "applied": True, "s": secs})

    def set_intro(self, on: bool) -> None:
        """Owner toggle from the review message: add or remove the cover flash (no full re-render)."""
        st = {**self.intro_state(), "on": on}
        _save(self.dir / "intro.json", st)
        if on:
            self.step_intro()
        elif st.get("applied") and (self.dir / "final_body.mp4").exists():
            (self.dir / "final_body.mp4").replace(self.dir / "final.mp4")
            _save(self.dir / "intro.json", {**st, "applied": False})

    # ---- runner --------------------------------------------------------
    def synthetic(self) -> bool:
        return any(
            sc.get("kind_used") == "veo" and sc.get("realistic", True) for sc in self.storyboard()["scenes"]
        )

    def run(
        self, until: str | None = None, on_step: Callable[[str], None] | None = None, retries: int = 3
    ) -> None:
        start = STEPS.index(self.slot.step) + 1 if self.slot.step in STEPS else 0
        stop = STEPS.index(until) + 1 if until else len(STEPS)
        for name in STEPS[start:stop]:
            for attempt in range(1, retries + 1):
                try:
                    getattr(self, f"step_{name}")()
                    break
                except (QAFailed, AwaitingClips):
                    raise
                except Exception as e:  # noqa: BLE001
                    log.warning("%s/%s urinish %d xato: %s", self.slot.id, name, attempt, e)
                    if attempt == retries:
                        raise
            self.slot.step = name
            self.slot.updated_at = utcnow()
            if on_step:
                on_step(name)


def get_slot(slot_id: str) -> PublishSlot:
    with session() as s:
        slot = s.get(PublishSlot, slot_id)
        if not slot:
            raise KeyError(f"slot topilmadi: {slot_id}")
        return slot


def save_slot(slot: PublishSlot) -> None:
    slot.updated_at = utcnow()
    with session() as s:
        s.merge(slot)
        s.commit()
