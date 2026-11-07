import pytest

from factory import budget
from factory.channel_config import load_config, save_config
from factory.settings import get_settings


def _cap(v):
    cfg = load_config("moribitefood")
    cfg.budget.monthly_cap_usd = v
    save_config(cfg)


def test_dry_run_refuses():
    with pytest.raises(budget.PaidCallRefused):
        budget.authorize("moribitefood", "veo", 0.8)


def test_needs_owner_permission(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "false")
    get_settings.cache_clear()
    _cap(100)
    with pytest.raises(budget.PaidCallRefused, match="ruxsat"):
        budget.authorize("moribitefood", "veo", 0.8)


def test_cap_enforced(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("ALLOW_PAID", "true")
    get_settings.cache_clear()
    _cap(1.0)
    budget.authorize("moribitefood", "veo", 0.8)
    budget.record("moribitefood", "veo", 0.8)
    with pytest.raises(budget.BudgetExceeded):
        budget.authorize("moribitefood", "veo", 0.8)
    assert budget.usage_ratio("moribitefood") == pytest.approx(0.8)
    assert not budget.economy_mode("moribitefood")
    budget.record("moribitefood", "veo", 0.3)
    assert budget.economy_mode("moribitefood")


def test_zero_cap_means_closed(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("ALLOW_PAID", "true")
    get_settings.cache_clear()
    _cap(0)
    with pytest.raises(budget.BudgetExceeded):
        budget.authorize("moribitefood", "veo", 0.01)


def test_gemini_tts_refused_in_dry_run_falls_back(tmp_path, monkeypatch):
    monkeypatch.setenv("TTS_ENGINE", "gemini")
    get_settings.cache_clear()
    from factory.media import tts
    from factory.media.tts import gemini_cost, synth_raw

    used = {}

    def fake_edge(text, out, voice, rate):
        used.update(voice=voice, rate=rate)
        out.write_bytes(b"RIFF")
        return out, []

    monkeypatch.setattr(tts, "_edge", fake_edge)
    assert 0 < gemini_cost("bir ikki uch " * 30) < 0.05
    out, _ = synth_raw("salom dunyo", tmp_path / "a.wav", "uz", "moribitefood")
    assert out.exists()  # DRY_RUN -> free neural edge-tts, no Gemini call
    assert used["voice"].startswith("uz-UZ")
    synth_raw("hello world", tmp_path / "b.wav", "en", "moribitefood", voice="uz-UZ-MadinaNeural")
    assert used["voice"] == "en-US-AndrewNeural"  # voice of another language is ignored
    synth_raw("привет", tmp_path / "c.wav", "ru", "moribitefood", voice="ru-RU-SvetlanaNeural", rate="+10%")
    assert used == {"voice": "ru-RU-SvetlanaNeural", "rate": "+10%"}
