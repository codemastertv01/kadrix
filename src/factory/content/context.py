from typing import Any

from factory.channel_config import ChannelConfig
from factory.db import PublishSlot
from factory.media.voices import LANGUAGES
from factory.timeutil import fmt_local


def dna_brief(dna: dict[str, Any]) -> dict[str, Any]:
    """What the writers need from the channel DNA (keeps prompts small)."""
    if not dna:
        return {}
    ch = dna.get("character") or {}
    return {
        "character": {k: ch.get(k) for k in ("present", "name", "prompt", "personality", "voice")}
        if ch.get("present")
        else None,
        "visual_style": dna.get("visual_style"),
        "audio": dna.get("audio"),
        "format": dna.get("format"),
        "titles": dna.get("titles"),
        "topics": dna.get("topics"),
    }


def _characters(cid: str) -> list[dict[str, Any]]:
    from factory.characters import brief

    try:
        return brief(cid)
    except Exception:  # noqa: BLE001 - a broken card never blocks production
        return []


def slot_context(cfg: ChannelConfig, slot: PublishSlot) -> dict[str, Any]:
    target = cfg.short_target_s if slot.format == "short" else cfg.long_target_s
    if slot.format == "short" and cfg.scene_plan:
        target = int(round(sum(cfg.scene_plan)))
    lang = cfg.language
    return {
        "language_rule": f"ALL spoken and written text must be in language '{lang}' "
        f"({LANGUAGES.get(lang, lang)}), natural for native speakers of that language.",
        "channel": cfg.model_dump(
            include={
                "id",
                "name",
                "language",
                "seo_languages",
                "category_id",
                "niche",
                "style",
                "audience",
                "learnings",
                "visual_mode",
                "voiceover",
                "captions",
                "character_voice",
            }
        ),
        "dna": dna_brief(cfg.dna),
        "characters": _characters(cfg.id),
        "slot": {
            "id": slot.id,
            "format": slot.format,
            "target_s": target,
            "aspect": "9:16" if slot.format == "short" else "16:9",
            "publish_at_tashkent": fmt_local(slot.publish_at),
            "scene_plan": cfg.scene_plan if slot.format == "short" else [],
        },
    }
