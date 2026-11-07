from sqlmodel import select

from factory.channels import list_channels, remove_channel, upsert_channel
from factory.crypto import decrypt, encrypt
from factory.db import Channel, session


def test_two_channels_tokens_encrypted(tmp_path):
    secret = '{"refresh_token": "REFRESH-SECRET"}'
    upsert_channel("UC1", "Kanal Bir", encrypt(secret))
    upsert_channel("UC2", "Kanal Ikki", encrypt(secret), local_id="ikki")
    rows = list_channels()
    assert [c.id for c in rows] == ["kanalbir", "ikki"]
    with session() as s:
        for c in s.exec(select(Channel)).all():
            assert "REFRESH-SECRET" not in c.token_enc
            assert decrypt(c.token_enc) == secret
    raw = (tmp_path / "t.db").read_bytes()
    assert b"REFRESH-SECRET" not in raw
    assert (tmp_path / "config/channels/kanalbir.yaml").exists()


def test_upsert_same_channel_updates():
    upsert_channel("UC1", "A", encrypt("{}"))
    upsert_channel("UC1", "A2", encrypt("{}"))
    assert len(list_channels()) == 1 and list_channels()[0].title == "A2"


def test_remove_local_only():
    upsert_channel("UC1", "A", encrypt("{}"))
    assert remove_channel("a") and not list_channels()
