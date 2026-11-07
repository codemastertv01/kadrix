from factory.content import keywords
from factory.content.package import _fit_tags
from factory.media.voices import catalog, resolve_voice
from factory.settings import get_settings
from factory.youtube.upload import build_body, parts_for


def test_body_has_language_and_localizations():
    meta = {
        "title": "Python ro'yxatlar",
        "description": "d",
        "tags": ["python"],
        "language": "uz",
        "category_id": "27",
        "localizations": {
            "ru": {"title": "Списки Python", "description": "о"},
            "en": {"title": "Python lists", "description": "e"},
            "uz": {"title": "dup", "description": "x"},  # default language is not a localization
        },
    }
    body = build_body(meta, None, synthetic=False)
    assert body["status"]["privacyStatus"] == "private"
    assert body["snippet"]["defaultAudioLanguage"] == "uz"
    assert set(body["localizations"]) == {"ru", "en"}
    assert parts_for(body) == "snippet,status,localizations"
    assert parts_for(build_body({"title": "t"}, None, False)) == "snippet,status"


def test_fit_tags_dedup_and_limit():
    tags = ["#python", "Python", "python dasturlash"] + [f"teg{i} uzun kalit soz" for i in range(60)]
    out = _fit_tags(tags)
    assert out[:2] == ["python", "python dasturlash"]
    assert sum(len(t) + (2 if " " in t else 0) + 1 for t in out) <= 480


def test_keyword_research(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "claude")
    get_settings.cache_clear()
    calls = []

    def fake(q, lang, timeout=6.0):
        calls.append((q, lang))
        return [q + " tutorial", "Python Lists"]

    monkeypatch.setattr(keywords, "suggest", fake)
    out = keywords.research(["Python ro'yxatlar: 3 ta sir!"], "en")
    assert calls[0] == ("Python ro'yxatlar", "en")
    assert "python lists" in out and len(out) == len(set(out))


def test_keyword_research_off_in_fake_mode(monkeypatch):
    monkeypatch.setattr(keywords, "suggest", lambda *a, **k: 1 / 0)
    assert keywords.research(["anything"], "uz") == []


def test_voice_catalog():
    c = catalog()
    assert {x["code"] for x in c["languages"]} >= {"uz", "ru", "en"}
    assert resolve_voice("ru") == "ru-RU-SvetlanaNeural"
    assert resolve_voice("uz", "uz-UZ-MadinaNeural") == "uz-UZ-MadinaNeural"


def test_context_language_rule():
    from factory.channel_config import ChannelConfig
    from factory.content.context import slot_context
    from factory.db import PublishSlot
    from factory.timeutil import utcnow

    cfg = ChannelConfig(id="x", language="en", seo_languages=["ru"])
    ctx = slot_context(cfg, PublishSlot(id="s", channel_id="x", format="short", publish_at=utcnow()))
    assert "'en'" in ctx["language_rule"] and ctx["channel"]["seo_languages"] == ["ru"]


def test_upload_records_quota():
    from unittest.mock import MagicMock

    from factory.youtube import quota
    from factory.youtube.upload import YouTubeUploader

    yt = MagicMock()
    yt.videos().insert().next_chunk.return_value = (None, {"id": "V1"})
    up = YouTubeUploader(service=yt)
    before = quota.day(quota.quota_day()).get("total", 0)
    up.set_thumbnail("V1", __import__("pathlib").Path(__file__))
    assert quota.day(quota.quota_day())["total"] - before == 50
