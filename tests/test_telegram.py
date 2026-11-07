from datetime import timedelta

import pytest

from factory.db import PublishSlot, session
from factory.pipeline import get_slot
from factory.settings import get_settings
from factory.timeutil import utcnow


class FakeTG:
    token, chat_id = "123:ABC", ""

    def __init__(self, updates):
        self.updates, self.answers = updates, []

    def get_updates(self, offset, kinds=("callback_query",), timeout=0):
        return [u for u in self.updates if u["update_id"] >= offset]

    def answer_callback(self, cid, text):
        self.answers.append(text)


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    get_settings.cache_clear()
    sent = []
    monkeypatch.setattr(
        "factory.bot._send", lambda chat, text, buttons=None: sent.append((chat, text, buttons))
    )
    return sent


def _cq(uid, data, user_id):
    return {
        "update_id": uid,
        "callback_query": {
            "id": str(uid),
            "data": data,
            "from": {"id": user_id, "first_name": "X"},
            "message": {"chat": {"id": user_id}},
        },
    }


def test_owner_approves_stranger_cannot(owner):
    from factory.bot import poll_once

    s = PublishSlot(
        channel_id="moribitefood",
        format="short",
        publish_at=utcnow() + timedelta(hours=3),
        status="review",
        approval="pending",
    )
    with session() as db:
        db.add(s)
        db.commit()
    tg = FakeTG([_cq(6, f"sk:{s.id}", 999), _cq(7, f"ap:{s.id}", 42)])
    poll_once(tg, timeout=0)
    assert get_slot(s.id).approval == "approved"  # stranger's skip ignored, owner's approve applied
    assert poll_once(tg, timeout=0) == 0  # offset advanced


def test_registration_and_admin_activation(owner):
    from factory.bot import poll_once
    from factory.users import find_by_telegram

    start = {
        "update_id": 1,
        "message": {
            "chat": {"type": "private", "id": 500},
            "text": "/start",
            "from": {"id": 500, "first_name": "Ali", "language_code": "ru"},
        },
    }
    poll_once(FakeTG([start]), timeout=0)
    u = find_by_telegram("500")
    assert u.status == "pending" and u.language == "ru"
    assert any(chat == "42" and "Ali" in text for chat, text, _ in owner)  # admin notified
    poll_once(FakeTG([_cq(2, f"ua:{u.id}", 42)]), timeout=0)
    assert find_by_telegram("500").status == "active"
    poll_once(FakeTG([_cq(3, f"ub:{u.id}", 500)]), timeout=0)  # non-admin cannot block
    assert find_by_telegram("500").status == "active"


def test_set_env_value(tmp_path):
    from factory.notify.telegram import set_env_value

    p = tmp_path / ".env"
    p.write_text("A=1\nTELEGRAM_CHAT_ID=\nB=2\n")
    set_env_value("TELEGRAM_CHAT_ID", "42", p)
    set_env_value("NEW", "x", p)
    assert p.read_text() == "A=1\nTELEGRAM_CHAT_ID=42\nB=2\nNEW=x\n"
