"""Structured JSON and text logging formatters preserving approved metadata and redacting secrets."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from datetime import datetime, timezone

from finance_core.security.redaction import redact_secrets

APPROVED_LOG_EXTRAS = (
    "command",
    "update_id",
    "chat_type",
    "duration_ms",
    "cache_status",
    "error_type",
)


class JsonLogFormatter(logging.Formatter):
    """Emit structured JSON log lines preserving approved extras and redacting secrets."""

    def __init__(self, secrets: Iterable[str | None] = ()) -> None:
        super().__init__()
        self._secrets = tuple(s for s in secrets if s)

    def format(self, record: logging.LogRecord) -> str:
        message = redact_secrets(record.getMessage(), self._secrets)
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        for key in APPROVED_LOG_EXTRAS:
            val = getattr(record, key, None)
            if val is not None:
                payload[key] = redact_secrets(str(val), self._secrets) if isinstance(val, str) else val
        if record.exc_info:
            payload["exc_info"] = redact_secrets(self.formatException(record.exc_info), self._secrets)
        return json.dumps(payload, ensure_ascii=False)


class RedactingTextFormatter(logging.Formatter):
    """Standard text formatter that redacts secrets from messages and tracebacks."""

    def __init__(self, secrets: Iterable[str | None] = ()) -> None:
        super().__init__("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        self._secrets = tuple(s for s in secrets if s)

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return redact_secrets(formatted, self._secrets)


def configure_logging(
    *,
    level: str = "INFO",
    log_format: str = "text",
    secrets: Iterable[str | None] = (),
    logger_name: str = "bot",
) -> logging.Logger:
    """Configure root logging cleanly with JSON or text formatting and secret redaction."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(numeric_level)
    handler = logging.StreamHandler()
    if log_format == "json":
        handler.setFormatter(JsonLogFormatter(secrets=secrets))
    else:
        handler.setFormatter(RedactingTextFormatter(secrets=secrets))
    root.addHandler(handler)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return logging.getLogger(logger_name)
