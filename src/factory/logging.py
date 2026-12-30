import logging
from collections.abc import Iterable
from logging.handlers import RotatingFileHandler
from pathlib import Path

REDACTED = "***"


class RedactingFilter(logging.Filter):
    def __init__(self, secrets: Iterable[str]):
        super().__init__()
        self.secrets = [s for s in secrets if s]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for s in self.secrets:
            msg = msg.replace(s, REDACTED)
        record.msg, record.args = msg, None
        return True


class RedactingFormatter(logging.Formatter):
    """Also cleans tracebacks (an HTTP error can quote a URL with the bot token)."""

    def __init__(self, fmt: str, secrets: Iterable[str]):
        super().__init__(fmt)
        self.secrets = [s for s in secrets if s]

    def format(self, record: logging.LogRecord) -> str:
        out = super().format(record)
        for s in self.secrets:
            out = out.replace(s, REDACTED)
        return out


def setup_logging(log_file: str, secrets: Iterable[str]) -> logging.Logger:
    logger = logging.getLogger("factory")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    secrets = list(secrets)
    handler = RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)s %(message)s", secrets))
    handler.addFilter(RedactingFilter(secrets))
    logger.addHandler(handler)
    return logger
