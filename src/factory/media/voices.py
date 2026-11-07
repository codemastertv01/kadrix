"""Video languages and free edge-tts voices. A channel picks a language; the voice must match it."""

from factory.settings import get_settings

# Languages whose script our caption font (Latin + Cyrillic) can render.
LANGUAGES: dict[str, str] = {
    "uz": "O'zbekcha",
    "ru": "Русский",
    "en": "English",
    "tr": "Türkçe",
    "kk": "Қазақша",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
}

# (voice id, label). First entry = default for the language.
VOICES: dict[str, list[tuple[str, str]]] = {
    "uz": [("uz-UZ-SardorNeural", "Sardor ♂"), ("uz-UZ-MadinaNeural", "Madina ♀")],
    "ru": [
        ("ru-RU-SvetlanaNeural", "Светлана ♀"),
        ("ru-RU-DmitryNeural", "Дмитрий ♂"),
    ],
    "en": [
        ("en-US-AndrewNeural", "Andrew ♂ (US)"),
        ("en-US-ChristopherNeural", "Christopher ♂ (US)"),
        ("en-US-AvaNeural", "Ava ♀ (US)"),
        ("en-US-AriaNeural", "Aria ♀ (US)"),
        ("en-GB-RyanNeural", "Ryan ♂ (UK)"),
        ("en-GB-SoniaNeural", "Sonia ♀ (UK)"),
    ],
    "tr": [("tr-TR-AhmetNeural", "Ahmet ♂"), ("tr-TR-EmelNeural", "Emel ♀")],
    "kk": [("kk-KZ-DauletNeural", "Даулет ♂"), ("kk-KZ-AigulNeural", "Айгүл ♀")],
    "de": [("de-DE-ConradNeural", "Conrad ♂"), ("de-DE-KatjaNeural", "Katja ♀")],
    "es": [("es-ES-AlvaroNeural", "Álvaro ♂"), ("es-ES-ElviraNeural", "Elvira ♀")],
    "fr": [("fr-FR-HenriNeural", "Henri ♂"), ("fr-FR-DeniseNeural", "Denise ♀")],
}


def _lang_of(voice: str) -> str:
    return voice.split("-", 1)[0].lower() if voice else ""


def resolve_voice(language: str, voice: str = "") -> str:
    """Channel voice if it speaks the channel language, else the language default."""
    if voice and _lang_of(voice) == language:
        return voice
    glob = get_settings().edge_voice
    if _lang_of(glob) == language:
        return glob
    opts = VOICES.get(language)
    return opts[0][0] if opts else "en-US-AndrewNeural"


def resolve_rate(rate: str = "") -> str:
    return rate or get_settings().edge_rate


def catalog() -> dict:
    return {
        "languages": [{"code": c, "name": n} for c, n in LANGUAGES.items()],
        "voices": {c: [{"id": v, "label": lb} for v, lb in vs] for c, vs in VOICES.items()},
    }
