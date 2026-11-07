from factory.content.package import chapters_text
from factory.content.storyboard import normalize
from factory.media.qa import caption_match
from factory.media.subtitles import group, write_ass, write_srt
from factory.media.tts import estimate_timings


def test_timings_cover_duration():
    w = estimate_timings("bir ikki uch to'rt", 4.0, offset=1.0)
    assert w[0]["start"] == 1.0 and abs(w[-1]["end"] - 5.0) < 1e-6


def test_srt_and_caption_match(tmp_path):
    text = "Salom dunyo bu sinov. Yana bir gap"
    words = estimate_timings(text, 5)
    srt = write_srt(words, tmp_path / "c.srt")
    write_ass(words, tmp_path / "c.ass", (1080, 1920))
    assert caption_match(srt, text) == 1.0
    assert caption_match(srt, "boshqa matn umuman") < 0.5
    assert all(len(g) <= 3 for g in group(words))


def test_long_storyboard_caps_veo_and_economy():
    sb = {
        "scenes": [
            {
                "n": 0,
                "duration_s": 8,
                "kind": "veo",
                "visual_prompt": "x" * 6,
                "voiceover": "",
                "on_screen_text": "",
            }
            for _ in range(15)
        ]
    }
    out = normalize(sb, "long", economy=False)
    assert sum(s["duration_s"] for s in out["scenes"] if s["kind"] == "veo") <= 80
    out = normalize(sb, "short", economy=True)
    assert all(s["kind"] == "image" for s in out["scenes"])


def test_chapters_start_at_zero():
    t = chapters_text([{"start_s": 0.4, "title": "Kirish"}, {"start_s": 75, "title": "Asosiy"}])
    assert t.splitlines() == ["0:00 Kirish", "1:15 Asosiy"]


def test_motion_mode_reaches_storyboard(tmp_path):
    from factory.channel_config import load_config, save_config
    from factory.content.context import slot_context
    from factory.content.storyboard import make_storyboard
    from factory.db import PublishSlot
    from factory.timeutil import utcnow

    cfg = load_config("moribitefood")
    cfg.visual_mode = "motion"
    save_config(cfg)
    ctx = slot_context(cfg, PublishSlot(id="x", channel_id=cfg.id, format="short", publish_at=utcnow()))
    assert ctx["channel"]["visual_mode"] == "motion"
    script = {"sections": [{"start_s": 0, "end_s": 5, "title": "a", "text": "b"}], "target_s": 5}
    sb = make_storyboard(ctx, script, tmp_path)
    assert all(s["kind"] == "motion" and s["motion"]["type"] for s in sb["scenes"])


def test_motion_scene_renders(tmp_path):
    from factory.media import ffmpeg
    from factory.media.motion import render_scene

    out = render_scene(
        {"type": "code", "title": "T", "code": "print(1)", "language": "python"},
        (540, 960),
        1.0,
        tmp_path / "m.mp4",
    )
    assert abs(ffmpeg.duration(out) - 1.0) < 0.1
