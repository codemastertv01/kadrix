"""Fast Studio intake: notebook files are linked in, no upload; the Wi-Fi link logs the same user in."""

from __future__ import annotations

from pathlib import Path

import pytest

from factory.panel import auth
from factory.studio import fast, store


def test_login_token_roundtrip_and_tamper():
    tok = auth.make_user_token(7, ttl_s=60)
    assert auth.user_from_token(tok) == 7
    uid, exp, sig = tok.split(".")
    assert auth.user_from_token(f"8.{exp}.{sig}") is None
    assert auth.user_from_token(auth.make_user_token(7, ttl_s=-5)) is None
    assert auth.user_from_token("junk") is None


def test_listing_stays_inside_allowed_folders(tmp_path: Path):
    home = tmp_path / "home"
    (home / "Downloads" / "flow").mkdir(parents=True)
    (home / "Downloads" / "a.mp4").write_bytes(b"x")
    (home / "Downloads" / "notes.txt").write_text("x")
    (home / ".ssh").mkdir()
    out = fast.listing("", home=home)
    assert [f["name"] for f in out["files"]] == ["a.mp4"]
    assert [d["name"] for d in out["dirs"]] == ["flow"]
    with pytest.raises(store.StudioError):
        fast.listing(str(home / ".ssh"), home=home)
    with pytest.raises(store.StudioError):
        fast.listing(str(home / "Downloads" / ".." / ".ssh"), home=home)


def test_import_links_files_without_upload(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    (home / "Videos").mkdir(parents=True)
    from PIL import Image

    Image.new("RGB", (64, 36), "red").save(home / "Videos" / "02.png")
    Image.new("RGB", (64, 36), "blue").save(home / "Videos" / "01.png")
    secret = tmp_path / "secret.png"
    Image.new("RGB", (8, 8)).save(secret)
    monkeypatch.setattr(store, "root", lambda: tmp_path / "studio")
    p = store.create(1, "t")
    assets, errors = fast.import_files(
        p["id"], [str(home / "Videos" / "01.png"), str(home / "Videos" / "02.png"), str(secret)], home=home
    )
    assert [a["name"] for a in assets] == ["01.png", "02.png"]
    assert errors == [{"path": str(secret), "error": "not_allowed"}]
    saved = store.load(p["id"])["assets"]
    assert {a["id"] for a in assets} <= set(saved)
    assert (home / "Videos" / "01.png").exists()  # the original stays where it was

