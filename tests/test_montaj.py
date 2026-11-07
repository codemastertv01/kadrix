import json
from datetime import timedelta
from pathlib import Path

import pytest

from factory.channel_config import ChannelConfig
from factory.db import PublishSlot
from factory.media import montaj_pro
from factory.pipeline import Production, slot_dir
from factory.timeutil import utcnow


def _cmd(**kw):
    base = dict(
        clips=[Path("a.mp4"), Path("b.mp4")],
        voices=[Path("a.wav"), Path("b.wav")],
        texts=[Path("a.txt"), Path("b.txt")],
        out=Path("final.mp4"),
        fmt="short",
        language="ru",
        style={"subs": "hormozi", "cta": "Подпишись!"},
        seed=42,
    )
    base.update(kw)
    return montaj_pro.build_cmd(**base)


def _arg(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def test_build_cmd_maps_slot_to_montaj():
    cmd = _cmd(music=Path("m.mp3"), title="Заголовок")
    assert _arg(cmd, "--formats") == "shorts" and _arg(cmd, "--link") == "match" and _arg(cmd, "--gap") == "0"
    assert _arg(cmd, "--subs") == "hormozi" and _arg(cmd, "--lang") == "other" and _arg(cmd, "--seed") == "42"
    assert _arg(cmd, "--cta") == "Подпишись!" and "--hook" not in cmd
    assert all(Path(c).is_absolute() for c in cmd[cmd.index("--clips") + 1 : cmd.index("--audio")])
    assert _arg(_cmd(fmt="long"), "--formats") == "youtube"


def test_motion_scenes_get_calm_edit():
    cmd = _cmd(motion=True)
    assert _arg(cmd, "--pack") == "minimal" and _arg(cmd, "--transitions") == "few" and "--no-punch" in cmd
    assert _arg(_cmd(motion=True, style={"pack": "dynamic"}), "--pack") == "dynamic"  # explicit choice wins


def test_mismatched_inputs_rejected():
    with pytest.raises(montaj_pro.MontajError):
        _cmd(texts=[Path("a.txt")])


def test_seed_is_stable_per_slot():
    assert montaj_pro.seed_for("abc") == montaj_pro.seed_for("abc") != montaj_pro.seed_for("abd")


def _prod(tmp_path, monkeypatch, editor="montaj_pro"):
    slot = PublishSlot(
        id="mt1", channel_id="moribitefood", format="short", publish_at=utcnow() + timedelta(days=1)
    )
    cfg = ChannelConfig(id="moribitefood", editor=editor)
    p = Production(slot, cfg)
    sb = {"scenes": [{"n": 1, "voiceover": "salom dunyo", "duration_s": 3}]}
    (p.dir / "storyboard.json").write_text(json.dumps(sb))
    (p.dir / "idea.json").write_text(json.dumps({"ideas": [{"title": "T"}], "best": 0}))
    (p.dir / "voice").mkdir(exist_ok=True)
    return p


def test_pipeline_uses_montaj_and_skips_builtin_edit(tmp_path, monkeypatch):
    p = _prod(tmp_path, monkeypatch)
    calls = {}

    def fake_render(cmd, out, timeout_s=1800):
        calls["cmd"] = cmd
        out.write_bytes(b"video")
        out.with_name("final.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nsalom\n")
        return {"style": {"summary": "Minimal"}, "duration": 3.0}

    monkeypatch.setattr(montaj_pro, "render", fake_render)
    p.step_assemble()
    assert p.montaged() and (p.dir / "captions.srt").exists()
    assert (p.dir / "voice" / "text_01.txt").read_text() == "salom dunyo"
    p.step_captions()
    p.step_audio()
    p.step_render()  # all no-ops: Montaj already produced final.mp4
    assert not (p.dir / "video_raw.mp4").exists() and not (p.dir / "audio.wav").exists()
    assert (p.dir / "final.mp4").read_bytes() == b"video"


def test_pipeline_falls_back_to_builtin_when_montaj_fails(tmp_path, monkeypatch):
    p = _prod(tmp_path, monkeypatch)
    monkeypatch.setattr(
        montaj_pro, "render", lambda *a, **k: (_ for _ in ()).throw(montaj_pro.MontajError("x"))
    )
    built = []
    monkeypatch.setattr("factory.media.edit.concat_video", lambda clips, out: built.append(out))
    p.step_assemble()
    assert built == [slot_dir("mt1") / "video_raw.mp4"] and not p.montaged()
