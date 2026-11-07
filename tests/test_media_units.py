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
    sb = {"scenes": [{"n": 0, "duration_s": 8, "kind": "veo", "visual_prompt": "x" * 6,
                      "voiceover": "", "on_screen_text": ""} for _ in range(15)]}
    out = normalize(sb, "long", economy=False)
    assert sum(s["duration_s"] for s in out["scenes"] if s["kind"] == "veo") <= 80
    out = normalize(sb, "short", economy=True)
    assert all(s["kind"] == "image" for s in out["scenes"])


def test_chapters_start_at_zero():
    t = chapters_text([{"start_s": 0.4, "title": "Kirish"}, {"start_s": 75, "title": "Asosiy"}])
    assert t.splitlines() == ["0:00 Kirish", "1:15 Asosiy"]
