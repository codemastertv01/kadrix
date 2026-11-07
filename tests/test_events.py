from factory.db import kv_set
from factory.notify import events


def test_event_in_owner_language_with_panel_link(monkeypatch):
    sent = []
    monkeypatch.setattr(events, "owner_lang", lambda cid: "ru")
    monkeypatch.setattr(
        events.TelegramClient,
        "send",
        lambda self, text, buttons=None: sent.append((self.chat_id, text, buttons)),
    )
    kv_set("panel_url", "https://x.example/?k=1")
    events.notify_event("moribitefood", "late", "slot/abc", when="2026-11-08 18:00")
    _, text, buttons = sent[0]
    assert "не успело" in text and "2026-11-08 18:00" in text
    assert buttons[0][0][1] == "https://x.example/?k=1#slot/abc"


def test_event_never_raises(monkeypatch):
    monkeypatch.setattr(events, "render", lambda *a, **k: 1 / 0)
    events.notify_event("moribitefood", "late")  # logs, does not raise
