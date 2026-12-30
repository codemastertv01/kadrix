"""Timeline model for Kadrix Studio: many clips joined in order + overlays + audio, then mastered.

Times are seconds on the output timeline. The main track is sequential: clip i starts where clip i-1
ends minus the transition into clip i (a crossfade overlaps both). `layout()` is the single source of
those numbers; the browser mirrors it (studio.html `layout()`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

TRANSITIONS = [
    "none", "fade", "dissolve", "fadeblack", "fadewhite", "wipeleft", "wiperight", "slideleft",
    "slideright", "slideup", "smoothleft", "circleopen", "zoomin", "pixelize", "radial",
]  # fmt: skip
ANIMS = ["none", "fade", "left", "right", "up", "down"]  # slides: from/to that frame edge
ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5)}
RESOLUTIONS = {"720p": 720, "1080p": 1080, "1440p": 1440, "2160p": 2160}
MAX_CLIPS = 300


class Transition(BaseModel):
    type: str = "none"
    dur: float = Field(0.5, ge=0.0, le=3.0)

    @field_validator("type")
    @classmethod
    def _known(cls, v: str) -> str:
        return v if v in TRANSITIONS else "none"


class Clip(BaseModel):
    id: str
    asset: str
    src_in: float = Field(0.0, ge=0.0, alias="in")
    src_out: float = Field(0.0, ge=0.0, alias="out")  # 0 = to the end of the asset
    volume: float = Field(1.0, ge=0.0, le=4.0)
    speed: float = Field(1.0, ge=0.25, le=4.0)
    still: float = Field(4.0, gt=0.05, le=600.0)  # how long an image shows on the main track
    transition: Transition = Field(default_factory=Transition)  # transition INTO this clip

    model_config = {"populate_by_name": True}


class Overlay(BaseModel):
    """An image (cover, sticker, logo) or video on top of the main track."""

    id: str
    asset: str
    start: float = Field(0.0, ge=0.0)
    dur: float = Field(0.5, gt=0.02, le=3600.0)
    src_in: float = Field(0.0, ge=0.0, alias="in")  # video overlays: where in the source to start
    lane: int = Field(0, ge=0, le=20)
    full: bool = False  # cover the whole frame (thumbnail/cover card)
    x: float = 0.5  # centre, fraction of the frame
    y: float = 0.5
    w: float = Field(0.4, gt=0.01, le=3.0)  # width as a fraction of the frame width
    opacity: float = Field(1.0, ge=0.0, le=1.0)
    anim_in: str = "fade"
    anim_out: str = "fade"
    anim_dur: float = Field(0.2, ge=0.0, le=2.0)
    volume: float = Field(0.0, ge=0.0, le=4.0)  # video overlays: 0 = muted

    model_config = {"populate_by_name": True}

    @field_validator("anim_in", "anim_out")
    @classmethod
    def _anim(cls, v: str) -> str:
        return v if v in ANIMS else "fade"


class AudioItem(BaseModel):
    id: str
    asset: str
    start: float = Field(0.0, ge=0.0)
    src_in: float = Field(0.0, ge=0.0, alias="in")
    dur: float = Field(0.0, ge=0.0)  # 0 = to the end of the asset / video
    volume: float = Field(0.6, ge=0.0, le=4.0)
    fade_in: float = Field(0.5, ge=0.0, le=10.0)
    fade_out: float = Field(1.0, ge=0.0, le=10.0)
    duck: bool = True  # lower under the main track's voice

    model_config = {"populate_by_name": True}


class Output(BaseModel):
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "16:9"
    resolution: Literal["720p", "1080p", "1440p", "2160p"] = "1080p"
    fps: int = Field(30, ge=12, le=60)
    fit: Literal["cover", "blur", "fit"] = "blur"
    enhance: Literal["off", "fast", "hq", "ultra"] = "hq"  # ultra = GPU ewa_lanczossharp (slower)
    denoise: float = Field(0.35, ge=0.0, le=1.0)
    sharpen: float = Field(0.45, ge=0.0, le=1.0)
    color: float = Field(0.0, ge=0.0, le=1.0)  # gentle contrast/saturation lift
    loudnorm: bool = True
    encoder: Literal["auto", "gpu", "cpu"] = "auto"
    quality: Literal["balanced", "high", "max"] = "high"

    def size(self) -> tuple[int, int]:
        """Output pixels: the short side is the resolution (1080p 9:16 = 1080x1920), even numbers."""
        aw, ah = ASPECTS[self.aspect]
        short = RESOLUTIONS[self.resolution]
        if aw >= ah:
            h, w = short, short * aw / ah
        else:
            w, h = short, short * ah / aw
        return int(round(w / 2) * 2), int(round(h / 2) * 2)


class Timeline(BaseModel):
    clips: list[Clip] = Field(default_factory=list, max_length=MAX_CLIPS)
    overlays: list[Overlay] = Field(default_factory=list, max_length=500)
    audio: list[AudioItem] = Field(default_factory=list, max_length=50)
    output: Output = Field(default_factory=Output)

    @model_validator(mode="after")
    def _unique_ids(self) -> Timeline:
        ids = [c.id for c in self.clips] + [o.id for o in self.overlays] + [a.id for a in self.audio]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate item id")
        return self


def clip_len(clip: Clip, asset_dur: float | None) -> float:
    """Seconds the clip occupies on the timeline (before transitions overlap)."""
    if asset_dur is None:  # image on the main track
        return clip.still
    end = clip.src_out if clip.src_out > 0 else asset_dur
    end = min(end, asset_dur)
    return max(0.05, (end - clip.src_in) / clip.speed)


def layout(tl: Timeline, durations: dict[str, float | None]) -> tuple[list[dict], float]:
    """[{id, start, len, trans}] for the main track and the total length.

    durations: asset id -> seconds (None for images). A transition is clamped so it never eats more
    than 40% of either neighbour."""
    out: list[dict] = []
    t = 0.0
    prev_len = 0.0
    for i, c in enumerate(tl.clips):
        n = clip_len(c, durations.get(c.asset))
        tr = 0.0
        if i > 0 and c.transition.type != "none":
            tr = min(c.transition.dur, 0.4 * n, 0.4 * prev_len)
            tr = round(max(tr, 0.0), 3)
        start = max(0.0, t - tr)
        out.append({"id": c.id, "start": round(start, 3), "len": round(n, 3), "trans": tr})
        t = start + n
        prev_len = n
    return out, round(t, 3)


def total_length(tl: Timeline, durations: dict[str, float | None]) -> float:
    _, main = layout(tl, durations)
    ends = [o.start + o.dur for o in tl.overlays]
    return round(max([main, *ends]) if (tl.clips or ends) else 0.0, 3)
