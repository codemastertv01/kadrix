"""Stage 12 H: paid generation from Telegram only after price + «ruxsat» (+ DRY_RUN=false), one-off grants."""

import json

import pytest

from factory import budget
from factory.channel_config import load_config, save_config
from factory.pipeline import Production, flow_clip, get_slot
from factory.publish import paid
from factory.settings import get_settings
from test_pack import FakeTG, _slot


def _cap(v):
    cfg = load_config("moribitefood")
    cfg.budget.monthly_cap_usd = v
    save_config(cfg)


@pytest.fixture
def live(monkeypatch):
    """Real-money settings (nothing real is called: the clients are faked in each test)."""
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    get_settings.cache_clear()
    _cap(20)


@pytest.fixture
def owner(monkeypatch):
    from factory.users import get_or_create, update_user

    FakeTG.sent = []
    monkeypatch.setattr(paid, "TelegramClient", FakeTG)
    u, _ = get_or_create({"id": 77, "first_name": "Ega"})
    return update_user(u.id, status="active", role="admin")


def _msg(text="ruxsat"):
    return {"chat": {"id": 77}, "text": text}


def test_grant_allows_only_that_service_and_amount(live):
    with pytest.raises(budget.PaidCallRefused, match="ruxsat"):
        budget.authorize("moribitefood", "veo", 0.8)
    budget.grant("moribitefood", "veo", 1.0)
    budget.authorize("moribitefood", "veo", 0.8)
    with pytest.raises(budget.PaidCallRefused):
        budget.authorize("moribitefood", "elevenlabs", 0.1)  # other service: still refused
    budget.record("moribitefood", "veo", 0.8)
    assert budget.grant_left("moribitefood", "veo") == pytest.approx(0.2)
    with pytest.raises(budget.PaidCallRefused, match="ruxsat etilgan summa"):
        budget.authorize("moribitefood", "veo", 0.8)
    budget.revoke("moribitefood", "veo")
    assert budget.grant_left("moribitefood", "veo") == 0


def test_grant_never_beats_dry_run():
    budget.grant("moribitefood", "veo", 5.0)
    with pytest.raises(budget.PaidCallRefused, match="DRY_RUN"):
        budget.authorize("moribitefood", "veo", 0.8)


def test_quote_counts_missing_flow_scenes():
    sid = _slot(scenes=(1, 2, 3))
    assert paid.quote(sid, "veo") == pytest.approx(3 * 8 * get_settings().veo_price_per_s)
    f = flow_clip(Production(get_slot(sid)).dir, 2)
    f.parent.mkdir(exist_ok=True)
    f.write_bytes(b"x")
    assert [sc["n"] for sc in paid.targets(sid, "veo")] == [1, 3]
    assert paid.quote(sid, "img") == pytest.approx(0.12)
    assert paid.button(sid, "veo", "uz")[1] == f"pq:{sid}:veo"
    assert paid.button(sid, "vo", "uz") is None  # no voiceover in these scenes


def test_dry_run_explains_instead_of_offering(owner):
    sid = _slot()
    assert paid.handle_callback(owner, "pq", f"{sid}:veo") == "⛔"
    assert "DRY_RUN" in FakeTG.sent[-1][1]
    assert not paid.handle_text(owner, _msg(), "ruxsat")  # nothing pending


def test_offer_then_ruxsat_starts_one_job(live, owner, monkeypatch):
    started = []
    monkeypatch.setattr(paid, "start_job", lambda *a: started.append(a))
    sid = _slot(scenes=(1, 2))
    paid.handle_callback(owner, "pq", f"{sid}:veo")
    assert "ruxsat" in FakeTG.sent[-1][1] and "$1.60" in FakeTG.sent[-1][1]
    assert not paid.handle_text(owner, _msg("salom"), "salom")  # other text is not consumed
    assert paid.handle_text(owner, _msg(), "Ruxsat!")
    assert started == [(sid, "veo", 1.6, "77", owner.language)]
    assert not paid.handle_text(owner, _msg(), "ruxsat")  # the word is used once


def test_expired_offer_and_cancel(live, owner, monkeypatch):
    from factory.db import kv_get, kv_set

    started = []
    monkeypatch.setattr(paid, "start_job", lambda *a: started.append(a))
    sid = _slot()
    paid.handle_callback(owner, "pq", f"{sid}:veo")
    off = json.loads(kv_get("paid_pending:77"))
    kv_set("paid_pending:77", json.dumps({**off, "exp": 0}))
    assert paid.handle_text(owner, _msg(), "ruxsat") and not started
    paid.handle_callback(owner, "pq", f"{sid}:veo")
    paid.handle_callback(owner, "px", sid)
    assert not paid.handle_text(owner, _msg(), "ruxsat") and not started


def test_budget_cap_blocks(live, owner):
    _cap(1.0)
    sid = _slot()
    assert paid.handle_callback(owner, "pq", f"{sid}:veo") == "⛔"
    assert "limit" in FakeTG.sent[-1][1]


def test_not_owner_cannot_pay(live, monkeypatch):
    from factory.users import get_or_create, update_user

    monkeypatch.setattr(paid, "TelegramClient", FakeTG)
    u, _ = get_or_create({"id": 88, "first_name": "Boshqa"})
    u = update_user(u.id, status="active", role="client")
    assert paid.handle_callback(u, "pq", f"{_slot()}:veo") == paid.t("pd_owner_only", u.language)


def test_veo_job_uses_grant_saves_clips_and_revokes(live, owner, monkeypatch):
    from factory.media import veo
    from factory.publish import flow

    sid = _slot(scenes=(1, 2))
    resumed = []
    monkeypatch.setattr(flow, "resume_async", lambda s: resumed.append(s))

    def fake_generate(self, prompt, size, aspect, out, label="", duration_s=8, reference_images=None):
        budget.authorize(self.channel_id, "veo", 0.8)  # the real client checks the grant like this
        out.write_bytes(b"clip")
        budget.record(self.channel_id, "veo", 0.8)
        return out

    monkeypatch.setattr(veo.VeoClient, "generate", fake_generate)

    class Sync:
        def __init__(self, target, **_k):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(paid.threading, "Thread", Sync)
    paid.start_job(sid, "veo", paid.quote(sid, "veo"), "77", "uz")
    d = Production(get_slot(sid)).dir
    assert flow_clip(d, 1).read_bytes() == b"clip" and flow_clip(d, 2).exists()
    assert resumed == [sid]
    assert budget.month_spent("moribitefood") == pytest.approx(1.6)
    assert budget.grant_left("moribitefood", "veo") == 0
    assert any("Sarflandi: $1.60" in x[1] for x in FakeTG.sent if x[0] == "send")


def test_review_message_has_dub_and_shorts_buttons(monkeypatch):
    from factory.publish.extras import review_row

    sid = _slot()
    assert [b[1] for b in review_row(sid, "long", "uz")] == [f"sh:{sid}"]  # no voice -> nothing to dub
    cfg = load_config("moribitefood")
    cfg.voiceover = True
    save_config(cfg)
    (Production(get_slot(sid)).dir / "video_raw.mp4").write_bytes(b"v")
    assert [b[1] for b in review_row(sid, "long", "uz")] == [f"db:{sid}:-", f"sh:{sid}"]
    assert [b[1] for b in review_row(sid, "short", "uz")] == [f"db:{sid}:-"]
