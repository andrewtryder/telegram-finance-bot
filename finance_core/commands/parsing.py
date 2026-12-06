"""Transport-agnostic Telegram command text and argument parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass

ALLOWED_CHART_PERIODS = frozenset({"1mo", "3mo", "6mo", "1y"})
MAX_SEARCH_LEN = 64

_COMMAND_RE = re.compile(r"^/([a-zA-Z0-9_]+)(?:@([a-zA-Z0-9_]+))?(?:\s|$)")


@dataclass(frozen=True)
class ParsedCommand:
    command: str
    mention: str | None
    args: tuple[str, ...]


def parse_command_text(text: str | None) -> ParsedCommand | None:
    """Parse '/cmd@bot arg1 arg2' into ParsedCommand, or None if not a command."""
    if not isinstance(text, str):
        return None
    match = _COMMAND_RE.match(text)
    if not match:
        return None
    cmd = match.group(1).lower()
    mention = match.group(2)
    rest = text[match.end() :].strip()
    args = tuple(a for a in rest.split() if a)
    return ParsedCommand(command=cmd, mention=mention, args=args)
