"""Centralized secret redaction, URL validation, and Telegram length guards."""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Iterable

_BOT_TOKEN_PATH_RE = re.compile(r"/bot[^/\s]+/")
_SENSITIVE_QUERY_RE = re.compile(r"([?&](?:token|secret|api_key|apikey|crumb)=)[^&\s]+", re.IGNORECASE)

TELEGRAM_MAX_MESSAGE_LEN = 4096
TELEGRAM_MAX_CAPTION_LEN = 1024


def redact_url(url: str) -> str:
    """Strip sensitive bot tokens and sensitive query params from URLs."""
    cleaned = _BOT_TOKEN_PATH_RE.sub("/bot<redacted>/", url)
    return _SENSITIVE_QUERY_RE.sub(r"\1<redacted>", cleaned)


def redact_secrets(text: str, secrets: Iterable[str | None] = ()) -> str:
    """Redact bot URLs and any provided secret values from a text string."""
    if not text:
        return text
    result = redact_url(text)
    for secret in secrets:
        if secret and len(secret) >= 4:
            result = result.replace(secret, "<redacted>")
    return result


def validate_http_url(url: str | None) -> bool:
    """Validate that a string is a well-formed HTTP/HTTPS URL without control chars."""
    if not isinstance(url, str) or not url:
        return False
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        return False
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def _truncate(text: str, max_length: int) -> str:
    if len(text) <= max_length:
        return text
    if max_length <= 3:
        return text[:max_length]
    return text[: max_length - 3].rstrip() + "..."


def truncate_telegram_text(text: str, max_length: int = TELEGRAM_MAX_MESSAGE_LEN) -> str:
    """Enforce Telegram message length limit."""
    return _truncate(text, max_length)


def truncate_telegram_caption(text: str, max_length: int = TELEGRAM_MAX_CAPTION_LEN) -> str:
    """Sanitize control characters and enforce Telegram media caption length limit."""
    cleaned = text.replace("\r", " ").replace("\n", " ").strip()
    return _truncate(cleaned, max_length)
