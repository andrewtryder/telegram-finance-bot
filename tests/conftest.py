"""Shared reusable pytest fixtures, deterministic clocks, and payload factories."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from telegram import Chat, Message, Update, User
from telegram.constants import ChatType
from telegram.ext import ContextTypes

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class FakeClock:
    """Deterministic monotonic + UTC wall clock for cache, rate-limit, and session tests."""

    def __init__(self, monotonic_start: float = 1000.0, wall_dt: datetime | None = None) -> None:
        self.monotonic_now = monotonic_start
        self.wall_dt = wall_dt or datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc)

    def monotonic(self) -> float:
        return self.monotonic_now

    def now_utc(self) -> datetime:
        return self.wall_dt

    def advance(self, seconds: float) -> None:
        from datetime import timedelta

        self.monotonic_now += seconds
        self.wall_dt = self.wall_dt + timedelta(seconds=seconds)


class DummyHTTPRequest:
    """Minimal Cloudflare Worker Request stub."""

    def __init__(
        self,
        method: str = "POST",
        url: str = "https://example.com/webhook",
        headers: dict[str, str] | None = None,
        body: str = "",
    ) -> None:
        self.method = method
        self.url = url
        self.headers = headers or {}
        self.body = body

    async def text(self) -> str:
        return self.body


def load_json_fixture(*parts: str) -> dict[str, Any]:
    """Load a JSON fixture relative to tests/fixtures/."""
    path = FIXTURES_DIR.joinpath(*parts)
    return json.loads(path.read_text(encoding="utf-8"))


def make_cf_env(**overrides: Any) -> dict[str, str]:
    """Build a valid Cloudflare Worker environment binding dict."""
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123456:TEST_TOKEN_SECRET",
        "TELEGRAM_WEBHOOK_SECRET": "test_webhook_secret",
        "ACCESS_MODE": "public",
        "ADMIN_USER_IDS": "777",
    }
    env.update(overrides)
    return env


def make_telegram_update(
    text: str = "/stock AAPL",
    *,
    chat_id: int = 12345,
    user_id: int = 67890,
    chat_type: str = ChatType.PRIVATE,
    first_name: str = "Alex",
    update_id: int = 100,
) -> tuple[MagicMock, MagicMock]:
    """Build a lightweight PTB (Update, Context) pair for command handler tests."""
    update = MagicMock(spec=Update)
    update.update_id = update_id

    message = AsyncMock(spec=Message)
    message.text = text
    message.chat_id = chat_id
    message.reply_text = AsyncMock()
    message.reply_photo = AsyncMock()
    update.message = message
    update.effective_message = message

    chat = MagicMock(spec=Chat)
    chat.id = chat_id
    chat.type = chat_type
    update.effective_chat = chat

    user = MagicMock(spec=User)
    user.id = user_id
    user.first_name = first_name
    update.effective_user = user

    context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    parts = text.split()
    context.args = parts[1:] if len(parts) > 1 else []
    context.bot = MagicMock()
    context.bot.send_chat_action = AsyncMock()
    context.bot_data = {}
    return update, context


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()
