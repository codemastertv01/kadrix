from typing import Any

from factory.channel_config import ChannelConfig
from factory.db import PublishSlot
from factory.media.voices import LANGUAGES
from factory.timeutil import fmt_local


def slot_context(cfg: ChannelConfig, slot: PublishSlot) -> dict[str, Any]:
    target = cfg.short_target_s if slot.format == "short" else cfg.long_target_s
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
            }
        ),
        "slot": {
            "id": slot.id,
            "format": slot.format,
            "target_s": target,
            "aspect": "9:16" if slot.format == "short" else "16:9",
            "publish_at_tashkent": fmt_local(slot.publish_at),
        },
    }
