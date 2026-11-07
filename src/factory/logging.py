import logging
from collections.abc import Iterable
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


def setup_logging(log_file: str, secrets: Iterable[str]) -> logging.Logger:
    logger = logging.getLogger("factory")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    handler.addFilter(RedactingFilter(secrets))
    logger.addHandler(handler)
    return logger
