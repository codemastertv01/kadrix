from datetime import timedelta
from unittest.mock import MagicMock

from factory.analysis.competitors import find_outliers
from factory.timeutil import utcnow
from factory.youtube.analytics import best_upload_hours
from factory.youtube.data import parse_duration, split_formats
from factory.youtube.upload import YouTubeUploader, build_body


def test_parse_duration():
    assert parse_duration("PT35S") == 35
    assert parse_duration("PT1H2M3S") == 3723
    assert parse_duration("P1DT1S") == 86401


def test_body_always_private_with_future_publish_at():
    at = utcnow() + timedelta(days=1)
    b = build_body({"title": "x" * 150, "tags": ["a"]}, at, synthetic=True)
    assert b["status"]["privacyStatus"] == "private"
    assert b["status"]["publishAt"].endswith("Z")
    assert b["status"]["containsSyntheticMedia"] is True
    assert len(b["snippet"]["title"]) == 100


def test_past_publish_at_dropped():
    b = build_body({"title": "t"}, utcnow() - timedelta(hours=1), synthetic=False)
    assert "publishAt" not in b["status"] and b["status"]["privacyStatus"] == "private"


def test_uploader_calls_insert_private(tmp_path):
    svc = MagicMock()
    req = svc.videos.return_value.insert.return_value
    req.next_chunk.return_value = (None, {"id": "VID1"})
    f = tmp_path / "v.mp4"
    f.write_bytes(b"0" * 10)
    vid = YouTubeUploader(service=svc).upload(f, {"title": "t"}, None, False)
    assert vid == "VID1"
    body = svc.videos.return_value.insert.call_args.kwargs["body"]
    assert body["status"]["privacyStatus"] == "private"


def test_outliers_and_split():
    vids = [
        {
            "id": str(i),
            "views": v,
            "format": "short" if i % 2 else "long",
            "title": "",
            "published_at": "2026-01-01T13:00:00Z",
        }
        for i, v in enumerate([10, 100, 30, 400, 20])
    ]
    out = find_outliers(vids, 30)
    assert [v["views"] for v in out] == [400, 100]
    sf = split_formats(vids)
    assert sf["short"]["count"] == 2 and sf["long"]["count"] == 3
    assert best_upload_hours(vids)[0]["hour_tashkent"] == 18
