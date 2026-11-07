import shutil
import sys
from dataclasses import dataclass

from factory.settings import Settings

REQUIRED_KEYS = ["fernet_key"]
OPTIONAL_KEYS = ["telegram_bot_token", "telegram_chat_id", "gemini_api_key", "elevenlabs_api_key"]


@dataclass
class Check:
    name: str
    ok: bool
    required: bool = True
    detail: str = ""


def run_checks(settings: Settings) -> list[Check]:
    py_ok = sys.version_info[:2] == (3, 12)
    checks = [
        Check("python 3.12", py_ok, detail=sys.version.split()[0]),
        Check("ffmpeg", shutil.which("ffmpeg") is not None),
        Check("claude CLI", shutil.which("claude") is not None),
        Check("DRY_RUN yoqilgan", settings.dry_run, required=False,
              detail="" if settings.dry_run else "PULLIK rejim!"),
    ]
    for key in REQUIRED_KEYS:
        checks.append(Check(f".env: {key.upper()}", bool(getattr(settings, key))))
    for key in OPTIONAL_KEYS:
        checks.append(Check(f".env: {key.upper()}", bool(getattr(settings, key)), required=False))
    return checks
