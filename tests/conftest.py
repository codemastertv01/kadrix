import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet

    monkeypatch.chdir(tmp_path)
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GEMINI_API_KEY", "ELEVENLABS_API_KEY"):
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("DRY_RUN", "true")
    monkeypatch.setenv("YOUTUBE_UPLOAD", "false")
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("FERNET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/t.db")
    (tmp_path / "config/channels").mkdir(parents=True)
    shutil.copy(ROOT / "config/channels/_example.yaml", tmp_path / "config/channels/moribitefood.yaml")
    _clear()
    yield tmp_path
    _clear()


def _clear():
    from factory.db import get_engine
    from factory.settings import get_settings

    get_settings.cache_clear()
    get_engine.cache_clear()
