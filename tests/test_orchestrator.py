import json
from datetime import timedelta
from unittest.mock import MagicMock

import pytest

from factory import orchestrator
from factory.db import PublishSlot, session
from factory.pipeline import Production, QAFailed, get_slot, slot_dir
from factory.publish.approval import apply_decision
from factory.publish.publisher import publish_slot
from factory.timeutil import utcnow


@pytest.fixture
def fake_pipeline(monkeypatch):
    calls = []

    def run(self, until=None, on_step=None, retries=3):
        calls.append(self.slot.id)
        d = slot_dir(self.slot.id)
        (d / "storyboard.json").write_text(
            json.dumps({"scenes": [{"n": 1, "kind": "veo", "kind_used": "veo", "realistic": True}]})
        )
        (d / "package.json").write_text(
            json.dumps({"metadata": {"title": "Sinov", "description": "d", "tags": []}})
        )
        (d / "qa.json").write_text(json.dumps({"pass": True}))
        (d / "final.mp4").write_bytes(b"v")
        (d / "thumbnail.jpg").write_bytes(b"t")
        self.slot.step = "thumbnail"

    monkeypatch.setattr(Production, "run", run)
    return calls


def _slot(hours: float, fmt="short") -> str:
    s = PublishSlot(channel_id="moribitefood", format=fmt, publish_at=utcnow() + timedelta(hours=hours))
    with session() as db:
        db.add(s)
        db.commit()
    return s.id


def _approval(mode: str, fallback: str = "skip"):
    from factory.channel_config import load_config, save_config

    cfg = load_config("moribitefood")
    cfg.schedule.approval, cfg.schedule.approval_fallback = mode, fallback
    save_config(cfg)


def test_auto_flow_to_scheduled_then_published(fake_pipeline, monkeypatch):
    _approval("auto")
    sid = _slot(3)
    assert orchestrator.advance(sid) == "scheduled"
    slot = get_slot(sid)
    assert slot.video_id.startswith("dry-") and slot.title == "Sinov"
    with session() as db:
        s = db.get(PublishSlot, sid)
        s.publish_at = utcnow() - timedelta(minutes=1)
        db.add(s)
        db.commit()
    assert orchestrator.advance(sid) == "published"


def test_not_produced_before_lead(fake_pipeline):
    sid = _slot(10)  # short lead = 6 h
    assert orchestrator.advance(sid) == "planned" and not fake_pipeline
    assert orchestrator.advance(_slot(10, "long")) == "review"  # long lead = 24 h


def test_manual_waits_then_fallback_skip(fake_pipeline):
    _approval("manual", "skip")
    sid = _slot(3)
    assert orchestrator.advance(sid) == "review"
    assert get_slot(sid).approval == "pending"
    with session() as db:
        s = db.get(PublishSlot, sid)
        s.publish_at = utcnow() + timedelta(minutes=30)
        db.add(s)
        db.commit()
    assert orchestrator.advance(sid) == "skipped"


def test_manual_fallback_auto(fake_pipeline):
    _approval("manual", "auto")
    sid = _slot(0.5)
    assert orchestrator.advance(sid) == "scheduled"


def test_manual_approve_publishes(fake_pipeline):
    _approval("manual")
    sid = _slot(3)
    orchestrator.advance(sid)
    apply_decision(sid, "approved")
    assert orchestrator.advance(sid) == "scheduled"


def test_regenerate_resets(fake_pipeline, tmp_path):
    sid = _slot(3)
    orchestrator.advance(sid)
    apply_decision(sid, "regenerate")
    s = get_slot(sid)
    assert s.status == "planned" and s.step == ""
    assert (tmp_path / f"production/{sid}.old1").exists()


def test_failure_retries_then_fails(monkeypatch):
    monkeypatch.setattr(Production, "run", lambda self, **kw: (_ for _ in ()).throw(RuntimeError("x")))
    sid = _slot(3)
    for _ in range(2):
        assert orchestrator.advance(sid) == "producing"
    assert orchestrator.advance(sid) == "failed"
    assert get_slot(sid).attempts == 3


def test_qa_fail_marks_failed(monkeypatch):
    def boom(self, **kw):
        raise QAFailed(["duration: 50s"])

    monkeypatch.setattr(Production, "run", boom)
    sid = _slot(3)
    assert orchestrator.advance(sid) == "failed"
    assert "duration" in get_slot(sid).error


def test_economy_when_budget_spent(fake_pipeline):
    from factory import budget
    from factory.channel_config import load_config, save_config

    cfg = load_config("moribitefood")
    cfg.budget.monthly_cap_usd = 1
    save_config(cfg)
    budget.record("moribitefood", "veo", 1.0)
    sid = _slot(3)
    orchestrator.advance(sid)
    assert get_slot(sid).economy


def test_publisher_real_upload_private(fake_pipeline):
    sid = _slot(30)
    Production(get_slot(sid)).run()
    up = MagicMock()
    up.upload.return_value = "YT123"
    up.find_recent_upload.return_value = None
    assert publish_slot(sid, uploader=up) == "YT123"
    _, meta, publish_at, synthetic = up.upload.call_args.args
    assert publish_at == get_slot(sid).publish_at and synthetic is True
    up.set_thumbnail.assert_called_once()
    assert get_slot(sid).status == "scheduled"


def test_run_due_lock(fake_pipeline, tmp_path):
    with orchestrator.run_lock(tmp_path / "l.lock"):
        with pytest.raises(orchestrator.AlreadyRunning):
            with orchestrator.run_lock(tmp_path / "l.lock"):
                pass


def test_run_due_tick(fake_pipeline):
    _approval("auto")
    stats = orchestrator.run_due(lead_override_h=48)
    assert stats["advanced"] >= 1  # slots within 24 h got produced/scheduled


def test_publish_never_uploads_twice(fake_pipeline, monkeypatch):
    """Regression: a crash after upload (e.g. in a notification) must not cause a duplicate upload."""
    from factory.publish import publisher

    sid = _slot(30)
    Production(get_slot(sid)).run()
    up = MagicMock()
    up.upload.return_value = "YT1"
    up.find_recent_upload.return_value = None
    monkeypatch.setattr(publisher, "notify_event", lambda *a, **k: 1 / 0)
    assert publish_slot(sid, uploader=up) == "YT1"  # notification error is swallowed
    assert get_slot(sid).video_id == "YT1" and get_slot(sid).status == "scheduled"
    assert publish_slot(sid, uploader=up) == "YT1"  # retry -> no second upload
    assert up.upload.call_count == 1


def test_publish_adopts_existing_copy(fake_pipeline):
    sid = _slot(30)
    Production(get_slot(sid)).run()
    up = MagicMock()
    up.find_recent_upload.return_value = "OLD1"
    assert publish_slot(sid, uploader=up) == "OLD1"
    up.upload.assert_not_called()


def test_missing_encoder_pauses_without_burning_attempts(fake_pipeline, monkeypatch):
    from factory.media import ffmpeg
    from factory.notify import events

    sent = []
    monkeypatch.setattr(ffmpeg, "encoder_ok", lambda: False)
    monkeypatch.setattr(events, "notify_event", lambda *a, **k: sent.append(a[1]))
    monkeypatch.setattr(orchestrator, "notify_event", lambda *a, **k: sent.append(a[1]))
    sid = _slot(2)
    orchestrator.produce(get_slot(sid))
    s = get_slot(sid)
    assert s.status == "planned" and s.attempts == 0 and not fake_pipeline
    assert sent == ["ffmpeg_broken"]
    orchestrator.produce(get_slot(sid))
    assert sent == ["ffmpeg_broken"]  # once per day


def test_ffmpeg_resolver_prefers_host_in_flatpak(monkeypatch):
    from factory.media import ffmpeg

    ffmpeg.resolve.cache_clear()
    monkeypatch.setattr(ffmpeg, "in_flatpak", lambda: True)
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(ffmpeg, "_has_encoder", lambda cmd: cmd[0] == "flatpak-spawn")
    try:
        label, ff, _, ok = ffmpeg.resolve()
        assert ok and ff[:2] == ("flatpak-spawn", "--host")
        assert any(a.startswith("--directory=") for a in ffmpeg.ffmpeg_cmd())
    finally:
        ffmpeg.resolve.cache_clear()
