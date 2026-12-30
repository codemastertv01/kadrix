import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from factory.settings import get_settings

BOT = "123:ABC"


def _init_data(user_id: int, token: str = BOT, age: int = 0) -> str:  # noqa: D103
    fields = {
        "auth_date": str(int(time.time()) - age),
        "query_id": "q",
        "user": json.dumps({"id": user_id, "first_name": "Ega"}),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "777")
    monkeypatch.setenv("PANEL_KEY", "localkey")
    get_settings.cache_clear()
    from factory.panel.app import app

    return TestClient(app)


def test_rejects_without_auth(client):
    assert client.get("/api/channels").status_code == 401


def tg(uid, **kw):
    return {"X-Telegram-Init-Data": _init_data(uid, **kw)}


def test_rejects_forged_and_stale(client):
    assert client.get("/api/me", headers=tg(777, token="999:X")).status_code == 401
    assert client.get("/api/me", headers=tg(777, age=90000)).status_code == 401


def test_stranger_registers_as_pending(client, monkeypatch):
    monkeypatch.setattr("factory.bot._send", lambda *a, **k: None)
    me = client.get("/api/me", headers=tg(555)).json()
    assert me["status"] == "pending" and me["role"] == "client"
    assert client.get("/api/channels", headers=tg(555)).status_code == 403
    assert client.get("/api/admin/users", headers=tg(555)).status_code == 403


def test_owner_telegram_is_admin(client):
    me = client.get("/api/me", headers=tg(777)).json()
    assert me["first_name"] == "Ega" and me["role"] == "admin" and me["status"] == "active"


def test_client_sees_only_own_channels(client, monkeypatch):
    from factory.channels import upsert_channel
    from factory.crypto import encrypt
    from factory.users import find_by_telegram, update_user

    monkeypatch.setattr("factory.bot._send", lambda *a, **k: None)
    h = tg(555)
    client.get("/api/me", headers=h)
    u = find_by_telegram("555")
    admin = {"X-Panel-Key": "localkey"}
    assert (
        client.patch(f"/api/admin/users/{u.id}", headers=admin, json={"status": "active"}).status_code == 200
    )
    upsert_channel("UCmine", "Mening Kanalim", encrypt("{}"), owner_id=u.id)
    ids = [c["id"] for c in client.get("/api/channels", headers=h).json()]
    assert ids == ["meningkanalim"]  # not the admin's moribitefood
    assert client.get("/api/channels/moribitefood", headers=h).status_code == 404
    assert client.post("/api/oauth/start", headers=h, json={}).json()["detail"] == "limit_channels"  # free=1
    client.put(
        "/api/channels/meningkanalim/config", headers=h, json={"data": {"budget": {"monthly_cap_usd": 99}}}
    )
    cfg = client.get("/api/channels/meningkanalim", headers=h).json()["config"]
    assert cfg["budget"]["monthly_cap_usd"] == 0  # clients cannot change the budget
    update_user(u.id, status="blocked")
    assert client.get("/api/channels", headers=h).status_code == 403


def test_i18n_and_admin_texts(client):
    admin = {"X-Panel-Key": "localkey"}
    assert client.get("/api/i18n?lang=ru").json()["texts"]["approve"] == "Одобрить"
    client.put("/api/admin/i18n", headers=admin, json={"key": "approve", "lang": "ru", "text": "Утвердить"})
    assert client.get("/api/i18n?lang=ru").json()["texts"]["approve"] == "Утвердить"
    langs = client.post("/api/admin/languages", headers=admin, json={"code": "kk", "name": "Qazaq"}).json()
    assert "kk" in [x["code"] for x in langs]
    assert client.get("/api/i18n?lang=kk").json()["texts"]["approve"] == "Tasdiqlash"  # falls back to uz


def test_schedule_edit_regenerates(client):
    h = {"X-Panel-Key": "localkey"}
    assert [c["id"] for c in client.get("/api/channels", headers=h).json()] == ["moribitefood"]
    sch = {
        "timezone": "Asia/Tashkent",
        "approval": "auto",
        "approval_fallback": "skip",
        "rules": [{"format": "short", "weekdays": [1, 3], "times": ["09:00", "21:00"]}],
    }
    r = client.put("/api/channels/moribitefood/config", headers=h, json={"data": {"schedule": sch}})
    assert r.status_code == 200 and r.json()["regen"]["added"] > 0
    slots = client.get("/api/channels/moribitefood", headers=h).json()["slots"]
    assert slots and all(s["publish_at"][-5:] in ("09:00", "21:00") for s in slots)
    bad = {"rules": [{"format": "short", "weekdays": [9], "times": ["09:00"]}]}
    assert (
        client.put(
            "/api/channels/moribitefood/config", headers=h, json={"data": {"schedule": bad}}
        ).status_code
        == 422
    )


def test_media_requires_signature(client, tmp_path):
    from factory.panel.auth import sign_media

    d = tmp_path / "production" / "abc"
    d.mkdir(parents=True)
    (d / "final.mp4").write_bytes(b"video")
    assert client.get("/media/abc/final.mp4?exp=9999999999&sig=bad").status_code == 403
    r = client.get(f"/media/abc/final.mp4?{sign_media('abc/final.mp4')}")
    assert r.status_code == 200 and r.content == b"video"


def test_index_served(client):
    assert "telegram-web-app.js" in client.get("/app").text
    r = client.get("/?key=abc", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app?key=abc"


def test_landing_and_legal_pages(client):
    uz = client.get("/?lang=uz").text
    assert "Siz faqat tasdiqlaysiz" in uz and "{{" not in uz and 'href="/privacy?lang=uz"' in uz
    client.cookies.clear()
    assert "Вы только одобряете" in client.get("/", headers={"Accept-Language": "ru-RU,ru;q=0.9"}).text
    assert "You just approve" in client.get("/?lang=en").text
    assert client.cookies.get("lang") == "en"
    for path in ("/privacy", "/terms"):
        for lang in ("uz", "ru", "en"):
            r = client.get(f"{path}?lang={lang}")
            assert r.status_code == 200 and "{" + "contact}" not in r.text
    p = client.get("/privacy?lang=en").text
    assert "Limited Use" in p and "youtube.upload" in p and "youtube.com/t/terms" in p
    assert "myaccount.google.com/permissions" in p


def test_pause_resume_delete(client, tmp_path):
    from factory.channels import upsert_channel
    from factory.crypto import encrypt

    h = {"X-Panel-Key": "localkey"}
    upsert_channel("UC9", "Ikkinchi Kanal", encrypt("{}"), avatar="https://x/a.jpg", handle="@ikki")
    ids = {c["id"]: c for c in client.get("/api/channels", headers=h).json()}
    assert ids["ikkinchikanal"]["avatar_url"] == "https://x/a.jpg"
    client.put("/api/channels/ikkinchikanal/config", headers=h, json={"data": {}})
    assert client.get("/api/channels/ikkinchikanal", headers=h).json()["slots"]
    r = client.post("/api/channels/ikkinchikanal/active", headers=h, json={"active": False})
    assert r.status_code == 200
    assert client.get("/api/channels/ikkinchikanal", headers=h).json()["slots"] == []
    assert client.get("/api/channels/ikkinchikanal", headers=h).json()["config"]["active"] is False
    client.post("/api/channels/ikkinchikanal/active", headers=h, json={"active": True})
    assert client.get("/api/channels/ikkinchikanal", headers=h).json()["slots"]
    d = client.delete("/api/channels/ikkinchikanal", headers=h).json()
    assert d["had_token"] and d["archived_config"]
    assert "ikkinchikanal" not in [c["id"] for c in client.get("/api/channels", headers=h).json()]


def test_oauth_finish_explains_errors(client):
    h = {"X-Panel-Key": "localkey"}
    r = client.post(
        "/api/oauth/finish",
        headers=h,
        json={"url": "http://localhost:8000/oauth/callback?error=access_denied"},
    )
    assert r.status_code == 400 and "Test users" in r.json()["detail"]
    r = client.post(
        "/api/oauth/finish", headers=h, json={"url": "http://localhost:8000/oauth/callback?code=x&state=nope"}
    )
    assert r.status_code == 400 and "eskirgan" in r.json()["detail"]


def test_language_voice_seo_settings(client, monkeypatch):
    k = {"X-Panel-Key": "localkey"}
    cat = client.get("/api/voices", headers=k).json()
    assert "ru" in cat["voices"]

    class FakeComm:
        def __init__(self, text, voice, rate="+0%"):
            self.voice = voice

        async def save(self, path):
            open(path, "wb").write(b"ID3")

    monkeypatch.setattr("edge_tts.Communicate", FakeComm)
    r = client.post("/api/voice/preview", headers=k, json={"language": "ru", "voice": "", "rate": "+10%"})
    assert r.status_code == 200 and r.json()["voice"] == "ru-RU-SvetlanaNeural"
    assert r.json()["audio"].startswith("data:audio/mpeg;base64,")
    assert client.post("/api/voice/preview", headers=k, json={"language": "xx"}).status_code == 422

    data = {
        "language": "en",
        "voice": "en-GB-RyanNeural",
        "voice_rate": "+10%",
        "seo_languages": ["uz", "ru"],
    }
    assert client.put("/api/channels/moribitefood/config", headers=k, json={"data": data}).status_code == 200
    cfg = client.get("/api/channels/moribitefood", headers=k).json()["config"]
    assert (
        cfg["language"] == "en"
        and cfg["seo_languages"] == ["uz", "ru"]
        and cfg["voice"] == "en-GB-RyanNeural"
    )


def test_montaj_settings(client):
    k = {"X-Panel-Key": "localkey"}
    o = client.get("/api/montaj", headers=k).json()
    assert "hormozi" in o["subs"] and "available" in o
    data = {"editor": "montaj_pro", "montaj": {"subs": "hormozi", "cta": "Obuna!", "hook": True}}
    assert client.put("/api/channels/moribitefood/config", headers=k, json={"data": data}).status_code == 200
    cfg = client.get("/api/channels/moribitefood", headers=k).json()["config"]
    assert (
        cfg["editor"] == "montaj_pro" and cfg["montaj"]["subs"] == "hormozi" and cfg["montaj"]["hook"] is True
    )


def test_admin_stats_and_quota(client):
    from factory.youtube import quota

    quota.add("upload")
    quota.add("thumbnail")
    quota.add("list", 3)
    k = {"X-Panel-Key": "localkey"}
    st = client.get("/api/admin/stats", headers=k).json()
    assert st["quota"]["today"] == 1653 and st["quota"]["today_by"]["upload"] == 1600
    assert len(st["quota"]["history"]) == 14 and st["quota"]["uploads_left"] == 5
    assert any(c["id"] == "moribitefood" for c in st["channels"])
    assert client.get("/api/admin/stats", headers=tg(555)).status_code in (401, 403)


def test_dna_and_flow_clip_upload(client, monkeypatch):
    import json as _json
    from datetime import timedelta

    from factory.db import PublishSlot, session
    from factory.pipeline import Production
    from factory.timeutil import utcnow

    k = {"X-Panel-Key": "localkey"}
    assert client.get("/api/channels/moribitefood/dna", headers=k).json()["status"] == "none"
    started = []
    monkeypatch.setattr("factory.analysis.dna.start_background", lambda cid, notify=True: started.append(cid))
    assert client.post("/api/channels/moribitefood/dna", headers=k).json()["status"] == "running"
    assert started == ["moribitefood"]

    s = PublishSlot(channel_id="moribitefood", format="short", publish_at=utcnow() + timedelta(days=2))
    with session() as db:
        db.add(s)
        db.commit()
        db.refresh(s)
    p = Production(s)
    sb = {
        "scenes": [{"n": 1, "kind": "flow", "duration_s": 4, "visual_prompt": "girl cooks", "voiceover": ""}]
    }
    (p.dir / "storyboard.json").write_text(_json.dumps(sb))
    monkeypatch.setattr("factory.publish.flow.resume_async", lambda sid: None)
    info = client.get(f"/api/slots/{s.id}", headers=k).json()["flow"]
    assert info["scenes"][0]["prompt"] == "girl cooks" and info["scenes"][0]["have"] is False
    r = client.put(f"/api/slots/{s.id}/clips/1", headers=k, content=b"\x00" * 5000)
    assert r.status_code == 200 and r.json()["missing"] == []
    assert client.get(f"/api/slots/{s.id}", headers=k).json()["flow"]["scenes"][0]["have"] is True
    assert client.put(f"/api/slots/{s.id}/clips/1", headers=k, content=b"x").status_code == 422


def test_oauth_relay_mode_returns_to_public_url_and_reports(client, tmp_path, monkeypatch):
    import base64
    import json as _json
    from urllib.parse import parse_qs, urlparse

    from factory import channels

    secret = tmp_path / "web.json"
    secret.write_text(_json.dumps({"web": {
        "client_id": "cid", "client_secret": "s", "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["https://relay.example/oauth/callback"],
    }}))  # fmt: skip
    monkeypatch.setenv("GOOGLE_WEB_CLIENT_SECRET_PATH", str(secret))
    monkeypatch.setenv("OAUTH_RELAY_URL", "https://relay.example")
    get_settings.cache_clear()
    h = {"X-Panel-Key": "localkey", "Host": "abc-def.trycloudflare.com"}
    assert client.get("/api/me", headers=h).json()["oauth_auto"] is True
    r = client.post("/api/oauth/start", headers=h, json={}).json()
    q = parse_qs(urlparse(r["url"]).query)
    assert q["redirect_uri"] == ["https://relay.example/oauth/callback"] and r["auto"] is True
    tail = r["state"].split(".")[1]
    assert base64.urlsafe_b64decode(tail + "==").decode() == "https://abc-def.trycloudflare.com"
    assert client.get(f"/api/oauth/status?state={r['state']}", headers=h).json() == {"pending": True}

    class Ch:
        id, title = "kanal", "Mening kanalim"

    monkeypatch.setattr(channels, "complete_web_oauth", lambda code, state: Ch)
    monkeypatch.setattr("factory.panel.app._learn_new_channel", lambda cid: None)
    page = client.get(f"/oauth/callback?code=c&state={r['state']}").text
    assert "Kanal ulandi" in page and "Mening kanalim" in page
    st = client.get(f"/api/oauth/status?state={r['state']}", headers=h).json()
    assert st["ok"] is True and st["id"] == "kanal"


def test_reconnect_clears_cached_expired_state(client):
    from factory.channels import upsert_channel
    from factory.db import kv_get, kv_set

    kv_set("stats:moribitefood", '{"ts": 9999999999, "token_ok": false}')
    upsert_channel("UC1", "Mori", "enc", "moribitefood")
    assert kv_get("stats:moribitefood") == ""


def test_announce_panel_replaces_old_buttons_message(client, monkeypatch):
    from factory import bot
    from factory.db import kv_get, kv_set

    calls = []

    class FakeTG:
        def __init__(self, chat_id=""):
            self.chat_id = chat_id

        def _call(self, method, params):
            calls.append((method, params))

        def send(self, text, buttons=None):
            calls.append(("send", buttons))
            return {"message_id": 77}

    monkeypatch.setattr(bot, "TelegramClient", FakeTG)
    monkeypatch.setattr(bot, "admin_chats", lambda: ["111"])
    kv_set("panel_url", "https://new-host.trycloudflare.com/app")
    kv_set("panel_msg:111", "5")
    assert bot.announce_panel() == 1
    assert calls[0] == ("deleteMessage", {"chat_id": "111", "message_id": 5})
    assert calls[1][1][0][1][1] == "https://new-host.trycloudflare.com/studio"
    assert kv_get("panel_msg:111") == "77"


def test_public_hardening(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "web.telegram.org" in r.headers["content-security-policy"]
    assert client.get("/openapi.json").status_code == 404


def test_shared_tools_are_admin_only(client, monkeypatch):
    from factory.studio import montaj_app
    from factory.users import find_by_telegram, update_user

    monkeypatch.setattr("factory.bot._send", lambda *a, **k: None)
    client.get("/api/me", headers=tg(555))
    uid = find_by_telegram("555").id
    update_user(uid, status="active")
    assert client.get("/api/montaj/launch", headers=tg(555)).status_code == 403
    assert client.get("/api/jobs", headers=tg(555)).status_code == 403
    assert not montaj_app.check_token(montaj_app.make_token(uid, 600))
    client.get("/api/me", headers=tg(777))
    assert montaj_app.check_token(montaj_app.make_token(find_by_telegram("777").id, 600))


def test_image_upload_is_bounded(client, monkeypatch):
    monkeypatch.setattr("factory.panel.app._need_channel", lambda *a: None)
    big = b"x" * (15 * 1024 * 1024 + 1)
    r = client.put("/api/channels/moribitefood/refs", content=big, headers={"X-Panel-Key": "localkey"})
    assert r.status_code == 413
