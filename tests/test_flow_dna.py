import json
from datetime import timedelta
from pathlib import Path

from factory import orchestrator
from factory.analysis import dna
from factory.channel_config import load_config, save_config
from factory.content.storyboard import compose_prompt, normalize
from factory.db import PublishSlot, session
from factory.pipeline import AwaitingClips, Production, flow_clip, get_slot
from factory.timeutil import utcnow

CHAR = "anime chef girl, copper ponytail, green apron"
DNA_ = {
    "character": {"present": True, "prompt": CHAR},
    "visual_style": {"prompt_suffix": "warm cinematic light"},
}


def test_pick_videos_mixes_top_and_recent():
    vids = [
        {"id": str(i), "views": i * 10, "published_at": f"2026-10-{i + 1:02d}", "duration_s": 30}
        for i in range(10)
    ]
    vids.append({"id": "long", "views": 10**6, "published_at": "2026-01-01", "duration_s": 5000})
    ids = [v["id"] for v in dna.pick_videos(vids, 6)]
    assert "long" not in ids and ids[:3] == ["9", "8", "7"] and len(ids) == 6


def test_compose_prompt_adds_character_and_style_once():
    p = compose_prompt("close-up: she flips the steak", DNA_)
    assert p.startswith(CHAR) and p.endswith("warm cinematic light.")
    assert compose_prompt(p, DNA_).count(CHAR) == 1


def test_normalize_flow_no_narration():
    sb = {
        "scenes": [
            {"visual_prompt": "pours sauce", "voiceover": "talk", "on_screen_text": "", "duration_s": 12}
        ]
    }
    fresh = json.loads(json.dumps(sb))
    out = normalize(sb, "short", economy=True, mode="flow", dna=DNA_, voiceover=False)
    sc = out["scenes"][0]
    assert (
        sc["kind"] == "flow"
        and sc["voiceover"] == ""
        and sc["duration_s"] == 8
        and CHAR in sc["visual_prompt"]
    )
    out = normalize(fresh, "short", economy=True, mode="veo", dna=DNA_)
    assert out["scenes"][0]["kind"] == "veo"  # character channels never drop to stills


def test_analyze_applies_dna(monkeypatch, tmp_path):
    def fake_download(vid, out_dir, timeout=300):
        p = out_dir / f"{vid}.mp4"
        p.write_bytes(b"x")
        return p

    def fake_frames(video, out_dir, tag, n=4):
        frames = []
        for i in range(n):
            f = out_dir / f"{tag}f{i}.jpg"
            f.write_bytes(b"jpg")
            frames.append(f)
        return frames[0], frames

    monkeypatch.setattr(dna, "download", fake_download)
    monkeypatch.setattr(dna, "sample_frames", fake_frames)
    monkeypatch.setattr(dna, "audio_profile", lambda v: {"has_audio": True, "narration_wps": 0.0})
    result = {
        "summary": "s",
        "character": {"present": True, "prompt": CHAR, "best_frames": ["v1f1", "v2f0"]},
        "visual_style": {"medium": "2D anime", "prompt_suffix": "warm"},
        "audio": {"narration": False},
        "format": {"short_len_s": 42},
        "titles": {},
        "topics": [],
        "recommend": {"visual_mode": "veo", "voiceover": False, "captions": False},
    }
    monkeypatch.setattr(dna, "run_skill_json", lambda *a, **k: result)
    videos = [{"id": "a", "views": 5, "duration_s": 30}, {"id": "b", "views": 3, "duration_s": 30}]
    dna.analyze("moribitefood", videos=videos)
    cfg = load_config("moribitefood")
    assert cfg.visual_mode == "veo" and not cfg.voiceover and not cfg.captions and cfg.short_target_s == 42
    assert cfg.dna["character"]["prompt"] == CHAR
    assert [p.name for p in dna.ref_images("moribitefood")] == ["ref_1.jpg", "ref_2.jpg"]


def _flow_slot(hours=40) -> str:
    s = PublishSlot(channel_id="moribitefood", format="short", publish_at=utcnow() + timedelta(hours=hours))
    with session() as db:
        db.add(s)
        db.commit()
        db.refresh(s)
    p = Production(s)
    sb = {
        "scenes": [
            {"n": i, "kind": "flow", "duration_s": 4, "visual_prompt": f"p{i}", "voiceover": ""}
            for i in (1, 2)
        ]
    }
    (p.dir / "storyboard.json").write_text(json.dumps(sb))
    (p.dir / "idea.json").write_text(json.dumps({"ideas": [{"title": "T"}], "best": 0}))
    return s.id


def test_save_clip_fills_scenes_in_order(monkeypatch, tmp_path):
    from factory.publish import flow

    resumed = []
    monkeypatch.setattr(flow, "resume_async", lambda sid: resumed.append(sid))
    sid = _flow_slot()
    for expect_n, expect_missing in ((1, [2]), (2, [])):
        f = tmp_path / f"c{expect_n}.mp4"
        f.write_bytes(b"v" * 2000)
        n, missing = flow.save_clip(sid, None, f)
        assert (n, missing) == (expect_n, expect_missing)
    assert flow_clip(Production(get_slot(sid)).dir, 2).exists() and resumed == [sid]


def test_produce_waits_for_flow_then_times_out(monkeypatch):
    sent = []
    monkeypatch.setattr("factory.publish.flow.send_flow_request", lambda sid, scenes: sent.append(scenes))
    monkeypatch.setattr(orchestrator, "notify_event", lambda *a, **k: sent.append(a[1]))
    monkeypatch.setattr(
        orchestrator.Production, "run", lambda self, **k: (_ for _ in ()).throw(AwaitingClips([1, 2]))
    )
    sid = _flow_slot(hours=40)
    orchestrator.produce(get_slot(sid))
    assert get_slot(sid).status == "awaiting" and sent == [[1, 2]]
    orchestrator.produce(get_slot(sid))
    assert sent == [[1, 2]]  # the Flow request goes out once
    assert orchestrator.advance(sid) == "awaiting"  # clips still missing
    with session() as db:
        x = db.get(PublishSlot, sid)
        x.publish_at = utcnow() + timedelta(minutes=30)
        db.add(x)
        db.commit()
    assert orchestrator.advance(sid) == "skipped" and sent[-1] == "flow_timeout"


def test_flow_lead_time():
    cfg = load_config("moribitefood")
    cfg.visual_mode = "flow"
    save_config(cfg)
    assert orchestrator.lead_for(cfg, "short") == orchestrator.FLOW_LEAD
    cfg.visual_mode = "motion"
    assert orchestrator.lead_for(cfg, "short") == timedelta(hours=6)


def test_ref_images_empty_without_dna():
    assert dna.ref_images("nope") == [] and isinstance(dna.ref_dir("x"), Path)
