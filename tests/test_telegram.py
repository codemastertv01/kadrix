from datetime import timedelta

from factory.db import PublishSlot, session
from factory.pipeline import get_slot
from factory.publish import approval
from factory.timeutil import utcnow


class FakeTG:
    enabled, chat_id = True, "42"

    def __init__(self, updates):
        self.updates, self.answers = updates, []

    def get_updates(self, offset):
        return [u for u in self.updates if u["update_id"] >= offset]

    def answer_callback(self, cid, text):
        self.answers.append(text)


def test_buttons_apply_decisions(monkeypatch):
    s = PublishSlot(channel_id="moribitefood", format="short", publish_at=utcnow() + timedelta(hours=3),
                    status="review", approval="pending")
    with session() as db:
        db.add(s)
        db.commit()
    upd = [
        {"update_id": 5, "callback_query": {"id": "a", "data": f"ap:{s.id}",
                                            "message": {"chat": {"id": 42}}}},
        {"update_id": 6, "callback_query": {"id": "b", "data": f"sk:{s.id}",
                                            "message": {"chat": {"id": 999}}}},  # foreign chat ignored
    ]
    tg = FakeTG(upd)
    monkeypatch.setattr(approval, "TelegramClient", lambda: tg)
    assert approval.poll_telegram() == 1
    assert get_slot(s.id).approval == "approved"
    assert approval.poll_telegram() == 0  # offset advanced
