import pytest

from factory.content.llm import LLMError, extract_json, run_skill_json
from factory.settings import get_settings


def test_extract_json_from_fence_and_prose():
    assert extract_json('Mana:\n```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('ok {"a": [1, 2]} tamom') == {"a": [1, 2]}


def test_retry_once_then_fail(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "claude")
    get_settings.cache_clear()
    calls = []
    monkeypatch.setattr("factory.content.llm._claude", lambda p: calls.append(p) or '{"x": 1}')
    with pytest.raises(LLMError):
        run_skill_json("s", "do", {"type": "object", "required": ["y"]}, fake=lambda: {})
    assert len(calls) == 2 and "invalid" in calls[1]


def test_retry_succeeds(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "claude")
    get_settings.cache_clear()
    replies = iter(["no json", '{"y": 2}'])
    monkeypatch.setattr("factory.content.llm._claude", lambda p: next(replies))
    assert run_skill_json("s", "do", {"type": "object", "required": ["y"]}, fake=dict) == {"y": 2}


def test_claude_cannot_read_secrets():
    from factory.content.llm import claude_cmd

    cmd = claude_cmd("claude", "salom")
    assert cmd[cmd.index("--tools") + 1] == "Read"
    denied = cmd[cmd.index("--disallowedTools") + 1 :]
    assert {"Read(./.env)", "Read(./secrets/**)", "Read(./data/**)"} <= set(denied)
