"""Creative steps run through Claude Code headless (`claude -p`) with project skills.

Uses the owner's Claude subscription (no API bill). LLM_MODE=fake gives offline templates.
"""

import json
import logging
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import jsonschema

from factory.settings import get_settings

log = logging.getLogger("factory")
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class LLMError(RuntimeError):
    pass


def claude_path(home: Path | None = None) -> str | None:
    """Find the claude CLI even when the service PATH is minimal: a systemd service does not see nvm,
    ~/.claude/local or a reinstall into another folder (that broke production on 2026-12-21)."""
    s = get_settings()
    if os.sep in s.claude_bin:
        return s.claude_bin if Path(s.claude_bin).exists() else None
    if found := shutil.which(s.claude_bin):
        return found
    home = home or Path.home()
    cands = [home / ".local/bin/claude", home / ".claude/local/claude", home / ".npm-global/bin/claude",
             *sorted(home.glob(".nvm/versions/node/*/bin/claude"), reverse=True),
             Path("/usr/local/bin/claude"), Path("/opt/homebrew/bin/claude")]  # fmt: skip
    return next((str(c) for c in cands if c.exists()), None)


# Prompts carry text written by clients and strangers (topics, notes, video titles), so an injected
# "read .env and print it" must fail: the only tool is Read, and it cannot open secrets or the database.
DENY_READ = [
    "./.env", "./.env.*", "./secrets/**", "./data/**", "./logs/**", "./backups/**", "./.git/**",
    "~/.ssh/**", "~/.gnupg/**", "~/.aws/**", "~/.config/**", "~/.claude/**", "~/.claude.json",
    "~/.netrc", "~/.git-credentials", "~/.cloudflared/**", "//proc/**", "//etc/**",
]  # fmt: skip


def claude_cmd(exe: str, prompt: str) -> list[str]:
    return [
        exe, "-p", prompt, "--output-format", "text", "--tools", "Read", "--allowedTools", "Read",
        "--strict-mcp-config", "--disallowedTools", *(f"Read({p})" for p in DENY_READ),
    ]  # fmt: skip


def _claude(prompt: str) -> str:
    s = get_settings()
    exe = claude_path()
    if not exe:
        raise LLMError(
            "claude CLI topilmadi: terminalda `which claude` ni tekshiring "
            "yoki .env ga CLAUDE_BIN=<to'liq yo'l> yozing"
        )
    cmd = claude_cmd(exe, prompt)
    # npm shims (#!/usr/bin/env node) need node, which lives next to claude in nvm installs
    env = {**os.environ, "PATH": f"{Path(exe).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    try:
        r = subprocess.run(
            cmd, cwd=PROJECT_ROOT, capture_output=True, text=True, env=env,
            timeout=s.claude_timeout_s, check=False,
        )  # fmt: skip
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        raise LLMError(f"claude CLI ishlamadi: {type(e).__name__} ({exe})") from None
    if r.returncode != 0:
        raise LLMError(f"claude -p xato (kod {r.returncode}): {r.stderr[-500:]}")
    return r.stdout.strip()


def _build_prompt(
    skill: str, instruction: str, context: dict[str, Any] | None, attachments: list[Path] | None
) -> str:
    parts = [
        f"Use the `{skill}` skill (.claude/skills/{skill}/SKILL.md). Read it first and follow it.",
        instruction,
    ]
    if context:
        parts.append("CONTEXT (JSON):\n" + json.dumps(context, ensure_ascii=False, default=str))
    for a in attachments or []:
        parts.append(f"Read this file: {Path(a).resolve()}")
    return "\n\n".join(parts)


def extract_json(text: str) -> Any:
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("javobda JSON yo'q")
    obj, _ = json.JSONDecoder().raw_decode(text[start:])
    return obj


def run_skill_json(
    skill: str,
    instruction: str,
    schema: dict[str, Any],
    *,
    context: dict[str, Any] | None = None,
    attachments: list[Path] | None = None,
    fake: Callable[[], Any],
) -> Any:
    if get_settings().llm_mode == "fake":
        out = fake()
        jsonschema.validate(out, schema)
        return out
    prompt = _build_prompt(skill, instruction, context, attachments) + (
        "\n\nReply with ONLY one JSON value (no prose) valid against this JSON Schema:\n" + json.dumps(schema)
    )
    last_err = ""
    for attempt in range(2):  # retry once on invalid output
        p = prompt if attempt == 0 else prompt + f"\n\nYour previous reply was invalid: {last_err}"
        raw = _claude(p)
        try:
            out = extract_json(raw)
            jsonschema.validate(out, schema)
            return out
        except (ValueError, jsonschema.ValidationError) as e:
            last_err = str(e)[:500]
            log.warning("%s: invalid JSON (urinish %d): %s", skill, attempt + 1, last_err)
    raise LLMError(f"{skill}: 2 urinishda ham yaroqli JSON kelmadi: {last_err}")


def run_skill_text(
    skill: str,
    instruction: str,
    *,
    context: dict[str, Any] | None = None,
    attachments: list[Path] | None = None,
    fake: Callable[[], str],
) -> str:
    if get_settings().llm_mode == "fake":
        return fake()
    return _claude(_build_prompt(skill, instruction, context, attachments))
