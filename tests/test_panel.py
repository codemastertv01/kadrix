import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from factory.settings import get_settings

BOT = "123:ABC"


def _init_data(user_id: int, token: str = BOT, age: int = 0) -> str:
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


def test_rejects_forged_and_foreign_and_stale(client):
    assert (
        client.get("/api/me", headers={"X-Telegram-Init-Data": _init_data(777, "999:X")}).status_code == 401
    )
    assert client.get("/api/me", headers={"X-Telegram-Init-Data": _init_data(555)}).status_code == 401
    assert (
        client.get("/api/me", headers={"X-Telegram-Init-Data": _init_data(777, age=90000)}).status_code == 401
    )


def test_owner_telegram_ok(client):
    r = client.get("/api/me", headers={"X-Telegram-Init-Data": _init_data(777)})
    assert r.status_code == 200 and r.json()["user"] == "Ega"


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
    assert "telegram-web-app.js" in client.get("/").text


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
    r = client.post("/api/oauth/finish", headers=h,
                    json={"url": "http://localhost:8000/oauth/callback?error=access_denied"})
    assert r.status_code == 400 and "Test users" in r.json()["detail"]
    r = client.post("/api/oauth/finish", headers=h,
                    json={"url": "http://localhost:8000/oauth/callback?code=x&state=nope"})
    assert r.status_code == 400 and "eskirgan" in r.json()["detail"]
