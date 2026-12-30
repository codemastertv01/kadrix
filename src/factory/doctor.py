import importlib.util
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from factory.content.llm import claude_path
from factory.settings import Settings

REQUIRED_KEYS = ["fernet_key"]
OPTIONAL_KEYS = ["telegram_bot_token", "telegram_chat_id", "gemini_api_key", "elevenlabs_api_key"]


@dataclass
class Check:
    name: str
    ok: bool
    required: bool = True
    detail: str = ""


def _ffmpeg_check():
    from factory.media import ffmpeg

    label, _, _, ok = ffmpeg.resolve()
    return Check("ffmpeg + libx264 (H.264)", ok, detail=label if ok else f"{label}: libx264 yo'q")


def run_checks(settings: Settings) -> list[Check]:
    py_ok = sys.version_info[:2] == (3, 12)
    tts = (
        "piper"
        if settings.piper_model and shutil.which("piper")
        else ("espeak-ng" if shutil.which("espeak-ng") else "")
    )
    checks = [
        Check("python 3.12", py_ok, detail=sys.version.split()[0]),
        _ffmpeg_check(),
        Check("claude CLI", claude_path() is not None),
        Check("TTS (piper/espeak-ng)", bool(tts), required=False, detail=tts or "ovozsiz bo'ladi"),
        Check(
            "faster-whisper",
            importlib.util.find_spec("faster_whisper") is not None,
            required=False,
            detail="uv sync --extra media",
        ),
        Check("shrift", Path(settings.font_path).exists(), detail=settings.font_path),
        Check(
            "client_secret.json",
            Path(settings.google_client_secret_path).exists(),
            required=False,
            detail=settings.google_client_secret_path,
        ),
        Check(
            "DRY_RUN yoqilgan",
            settings.dry_run,
            required=False,
            detail="" if settings.dry_run else "PULLIK rejim!",
        ),
        Check(
            "YOUTUBE_UPLOAD",
            settings.youtube_upload,
            required=False,
            detail="real yuklash (private)" if settings.youtube_upload else "o'chiq (DRY)",
        ),
    ]
    for key in REQUIRED_KEYS:
        checks.append(Check(f".env: {key.upper()}", bool(getattr(settings, key))))
    for key in OPTIONAL_KEYS:
        checks.append(Check(f".env: {key.upper()}", bool(getattr(settings, key)), required=False))
    return checks
