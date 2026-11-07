from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    dry_run: bool = True
    fernet_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    gemini_api_key: str = ""
    elevenlabs_api_key: str = ""
    database_url: str = "sqlite:///data/factory.db"
    google_client_secret_path: str = "secrets/client_secret.json"
    log_file: str = "logs/factory.log"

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
