"""Per-channel YAML config: config/channels/<id>.yaml"""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator

from factory.settings import get_settings


class ScheduleRule(BaseModel):
    format: Literal["short", "long"]
    weekdays: list[int]
    times: list[str]

    @field_validator("weekdays")
    @classmethod
    def _wd(cls, v: list[int]) -> list[int]:
        if not v or any(d < 1 or d > 7 for d in v):
            raise ValueError("weekdays 1..7 bo'lishi kerak (1=Dushanba)")
        return sorted(set(v))

    @field_validator("times")
    @classmethod
    def _times(cls, v: list[str]) -> list[str]:
        for t in v:
            h, m = t.split(":")
            if not (0 <= int(h) < 24 and 0 <= int(m) < 60):
                raise ValueError(f"noto'g'ri vaqt: {t}")
        return v


class ScheduleConfig(BaseModel):
    timezone: str = "Asia/Tashkent"
    approval: Literal["manual", "auto"] = "manual"
    # what to do when no answer by slot time - 1h: auto-approve or skip the slot
    approval_fallback: Literal["auto", "skip"] = "skip"
    rules: list[ScheduleRule] = Field(default_factory=list)


class BudgetConfig(BaseModel):
    monthly_cap_usd: float = 0.0  # 0 = no paid calls at all


class MontajStyle(BaseModel):
    """Montaj Pro options (used when editor == "montaj_pro")."""

    subs: str = "auto"  # subtitle template: karaoke, hormozi, beast, boxed, ...
    pack: str = "auto"  # edit style: minimal, documentary, cinematic, dynamic, ...
    look: str = "auto"  # colour look
    transitions: str = "auto"  # cuts / few / many
    accent: str = "#F4B740"
    progress_bar: Literal["none", "top", "bottom"] = "none"
    hook: bool = False  # big headline over the first seconds
    cta: str = ""  # call to action in the last seconds, e.g. "Obuna bo'ling!"


class ChannelConfig(BaseModel):
    id: str
    name: str = ""
    active: bool = True  # False = paused: no new slots, nothing produced or uploaded
    handle: str = ""
    avatar_url: str = ""
    language: str = "uz"
    niche: str = ""
    style: str = ""
    audience: str = ""
    short_target_s: int = 35
    long_target_s: int = 540
    voice: str = ""  # edge-tts voice id; empty or other language -> default voice for `language`
    voice_rate: str = ""  # e.g. "+5%"; empty -> EDGE_RATE
    # Extra languages for YouTube title/description translations (localizations) -> search reach
    seo_languages: list[str] = Field(default_factory=list)
    category_id: str = "27"  # 27 Education, 28 Science & Tech, 24 Entertainment, 22 People & Blogs
    editor: Literal["builtin", "montaj_pro"] = "builtin"
    montaj: MontajStyle = Field(default_factory=MontajStyle)
    # veo = AI footage (paid Veo; falls back to flow when the budget refuses), motion = free animated
    # code/text scenes, image = still images, flow = owner makes clips in Google Flow from our prompts
    visual_mode: Literal["veo", "motion", "image", "flow"] = "motion"
    voiceover: bool = True  # False = no narration (e.g. ASMR cooking); clip audio is kept
    captions: bool = True  # burned-in word captions
    # Channel DNA: what the agent learned by watching the channel (character, style, audio, format)
    dna: dict = Field(default_factory=dict)
    # Short rhythm: exact scene lengths in seconds, in order (e.g. [4, 4, 5, 5, 5, 7]); empty = model decides
    scene_plan: list[float] = Field(default_factory=list)
    # Thumbnail flashed at the start of the video (0 = off, max 0.5 s); toggled per video in review
    cover_intro_s: float = Field(default=0.0, ge=0, le=0.5)
    # topic strategy: share of slots per bucket (exploit / adjacent / explore) and extra radar seeds
    topic_mix: dict[str, int] = Field(default_factory=lambda: {"exploit": 70, "adjacent": 20, "explore": 10})
    radar_seeds: list[str] = Field(default_factory=list)
    character_voice: str = ""  # how the character sounds (owner's words), used in Veo audio direction
    competitors: list[str] = Field(default_factory=list)  # @handles or UC... ids
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    learnings: list[str] = Field(default_factory=list)


def config_path(channel_id: str) -> Path:
    return get_settings().config_dir / f"{channel_id}.yaml"


def load_config(channel_id: str) -> ChannelConfig:
    p = config_path(channel_id)
    if not p.exists():
        raise FileNotFoundError(f"{p} topilmadi. `factory channel add` yoki namunani nusxalang.")
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    data.setdefault("id", channel_id)
    return ChannelConfig.model_validate(data)


def parse_config_text(text: str, channel_id: str) -> ChannelConfig:
    data = yaml.safe_load(text) or {}
    data.setdefault("id", channel_id)
    return ChannelConfig.model_validate(data)


def save_config(cfg: ChannelConfig) -> Path:
    p = config_path(cfg.id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(cfg.model_dump(), allow_unicode=True, sort_keys=False), encoding="utf-8")
    return p


def default_config(channel_id: str, name: str) -> ChannelConfig:
    return ChannelConfig(
        id=channel_id,
        name=name,
        schedule=ScheduleConfig(
            rules=[ScheduleRule(format="short", weekdays=[1, 2, 3, 4, 5, 6, 7], times=["18:00"])]
        ),
    )
