from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    dry_run: bool = True
    # Real YouTube upload (always private). Off by default so dry runs never touch the channel.
    youtube_upload: bool = False
    # Owner's explicit permission for paid calls ("ruxsat"). Set per command with --allow-paid.
    allow_paid: bool = False
    # claude = real `claude -p` (owner's subscription); fake = offline templates (tests, quick dry runs)
    llm_mode: Literal["claude", "fake"] = "claude"
    claude_bin: str = "claude"
    claude_timeout_s: int = 600

    fernet_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    gemini_api_key: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""

    veo_model: str = "veo-3.1-fast-generate-preview"
    veo_price_per_s: float = 0.10
    elevenlabs_price_per_1k_chars: float = 0.30

    tts_engine: Literal["auto", "edge", "piper", "espeak", "elevenlabs", "gemini"] = "auto"
    # Free Microsoft neural voices (uz-UZ-SardorNeural / uz-UZ-MadinaNeural). Needs internet.
    edge_voice: str = "uz-UZ-SardorNeural"
    edge_rate: str = "+5%"
    gemini_tts_model: str = "gemini-2.5-flash-preview-tts"
    gemini_tts_voice: str = "Charon"  # Kore, Puck, Charon, Fenrir, Aoede, ...
    gemini_tts_style: str = "O'zbek tilida, tabiiy, quvnoq va tez gapir:"
    gemini_tts_price_per_1m: float = 10.0
    piper_model: str = ""
    font_path: str = "/usr/share/fonts/liberation-sans-fonts/LiberationSans-Bold.ttf"
    mono_font_path: str = "/usr/share/fonts/liberation-mono-fonts/LiberationMono-Bold.ttf"

    database_url: str = "sqlite:///data/factory.db"
    google_client_secret_path: str = "secrets/client_secret.json"
    log_file: str = "logs/factory.log"
    config_dir: Path = Path("config/channels")
    production_dir: Path = Path("production")
    reports_dir: Path = Path("reports")
    music_dir: Path = Path("assets/music")

    @property
    def paid_enabled(self) -> bool:
        return (not self.dry_run) and self.allow_paid

    @property
    def secret_values(self) -> list[str]:
        vals = [
            self.fernet_key,
            self.telegram_bot_token,
            self.gemini_api_key,
            self.elevenlabs_api_key,
        ]
        return [v for v in vals if v]


@lru_cache
def get_settings() -> Settings:
    return Settings()
