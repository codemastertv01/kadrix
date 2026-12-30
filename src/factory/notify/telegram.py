"""Minimal Telegram Bot API client (stdlib only, safe to call from cron ticks)."""

import json
import logging
import mimetypes
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from factory.settings import get_settings

log = logging.getLogger("factory")


class TelegramError(RuntimeError):
    pass


class TelegramClient:
    def __init__(self, token: str | None = None, chat_id: str | None = None):
        s = get_settings()
        self.token = token if token is not None else s.telegram_bot_token
        self.chat_id = chat_id if chat_id is not None else s.telegram_chat_id

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    def _url(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self.token}/{method}"

    def _call(self, method: str, params: dict[str, Any], files: dict[str, Path] | None = None):
        if files:
            boundary = uuid.uuid4().hex
            body = bytearray()
            for k, v in params.items():
                val = json.dumps(v) if isinstance(v, (dict, list)) else str(v)
                body += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode()
                body += val.encode() + b"\r\n"
            for k, path in files.items():
                ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                body += (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; '
                    f'filename="{path.name}"\r\nContent-Type: {ctype}\r\n\r\n'
                ).encode()
                body += path.read_bytes() + b"\r\n"
            body += f"--{boundary}--\r\n".encode()
            req = urllib.request.Request(
                self._url(method),
                data=bytes(body),
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            )
        else:
            data = {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in params.items()}
            req = urllib.request.Request(self._url(method), data=urllib.parse.urlencode(data).encode())
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                out = json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            raise TelegramError(f"Telegram {method} xato: {type(e).__name__}") from None
        if not out.get("ok"):
            raise TelegramError(f"Telegram {method}: {out.get('description')}")
        return out["result"]

    def send(self, text: str, buttons: list[list[tuple[str, str]]] | None = None) -> dict | None:
        if not self.enabled:
            log.info("telegram o'chirilgan, xabar: %s", text[:200])
            return None
        params: dict[str, Any] = {"chat_id": self.chat_id, "text": text[:4096], "parse_mode": "HTML"}
        if buttons:
            params["reply_markup"] = _kb(buttons)
        return self._call("sendMessage", params)

    def send_file(
        self, path: Path, caption: str = "", buttons: list[list[tuple[str, str]]] | None = None
    ) -> dict | None:
        if not self.enabled:
            log.info("telegram o'chirilgan, fayl: %s", path)
            return None
        kind = (
            "video" if path.suffix == ".mp4" else "photo" if path.suffix in (".jpg", ".png") else "document"
        )
        method = {"video": "sendVideo", "photo": "sendPhoto", "document": "sendDocument"}[kind]
        params: dict[str, Any] = {"chat_id": self.chat_id, "caption": caption[:1024], "parse_mode": "HTML"}
        if buttons:
            params["reply_markup"] = _kb(buttons)
        if path.stat().st_size > 49 * 1024 * 1024:  # bot upload limit
            return self.send(caption + f"\n(fayl katta: {path})", buttons)
        return self._call(method, params, files={kind: path})

    def get_updates(
        self, offset: int, kinds: tuple[str, ...] = ("callback_query",), timeout: int = 0
    ) -> list[dict]:
        if not self.token:
            return []
        return self._call(
            "getUpdates", {"offset": offset, "timeout": timeout, "allowed_updates": list(kinds)}
        )

    def set_menu_button(self, url: str, text: str = "📱 Panel") -> None:
        """Bot chat menu button that opens the Mini App."""
        self._call(
            "setChatMenuButton", {"menu_button": {"type": "web_app", "text": text, "web_app": {"url": url}}}
        )

    def get_me(self) -> dict:
        return self._call("getMe", {})

    def download_file(self, file_id: str, out: Path) -> Path:
        """Bot API download (Telegram limit: 20 MB per file)."""
        info = self._call("getFile", {"file_id": file_id})
        url = f"https://api.telegram.org/file/bot{self.token}/{info['file_path']}"
        try:
            with urllib.request.urlopen(url, timeout=300) as r:
                out.write_bytes(r.read())
        except Exception as e:  # noqa: BLE001
            raise TelegramError(f"Telegram fayl yuklanmadi: {type(e).__name__}") from None
        return out

    def edit_text(
        self, message_id: int, text: str, buttons: list[list[tuple[str, str]]] | None = None
    ) -> dict | None:
        if not self.enabled:
            return None
        params: dict[str, Any] = {
            "chat_id": self.chat_id, "message_id": message_id, "text": text[:4096], "parse_mode": "HTML",
        }  # fmt: skip
        if buttons:
            params["reply_markup"] = _kb(buttons)
        return self._call("editMessageText", params)

    def answer_callback(self, callback_id: str, text: str) -> None:
        if self.enabled:
            self._call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})


def _kb(buttons: list[list[tuple[str, str]]]) -> dict:
    """(text, data) -> callback button; data starting with https:// -> Mini App button;
    "url:https://…" -> an ordinary link button (opens YouTube etc. outside the Mini App)."""

    def btn(t: str, d: str) -> dict:
        if d.startswith("url:"):
            return {"text": t, "url": d[4:]}
        return (
            {"text": t, "web_app": {"url": d}}
            if d.startswith("https://")
            else {"text": t, "callback_data": d}
        )

    return {"inline_keyboard": [[btn(t, d) for t, d in row] for row in buttons]}


def notify_channel(channel_id: str, text: str) -> None:
    """Send to the channel owner's Telegram (falls back to the platform owner). Never raises."""
    try:
        from factory.users import owner_chat

        TelegramClient(chat_id=owner_chat(channel_id)).send(text)
    except Exception as e:  # noqa: BLE001
        log.warning("telegram xabar yuborilmadi: %s", e)


def notify(text: str) -> None:
    """Best-effort alert; never raises."""
    try:
        TelegramClient().send(text)
    except TelegramError as e:
        log.warning("telegram xabar yuborilmadi: %s", e)


def set_env_value(key: str, value: str, path: Path = Path(".env")) -> None:
    """Replace or append KEY=value in .env (never logs the value)."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, done = [], False
    for line in lines:
        if line.startswith(f"{key}="):
            out.append(f"{key}={value}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{key}={value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def discover_chat_id(tg: "TelegramClient", wait_s: int = 180) -> tuple[str, str] | None:
    """Wait for the owner to send /start to the bot; return (chat_id, name)."""
    import time

    deadline = time.time() + wait_s
    offset = 0
    while time.time() < deadline:
        for u in tg.get_updates(offset, kinds=("message",), timeout=20):
            offset = u["update_id"] + 1
            msg = u.get("message") or {}
            chat = msg.get("chat", {})
            if chat.get("type") == "private":
                tg.get_updates(offset, kinds=("message",))  # acknowledge
                return str(chat["id"]), chat.get("first_name", "")
    return None
