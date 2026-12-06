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

from finance_core.domain import (
    CompanyProfile,
    HistoricalPrices,
    HistoryPoint,
    Instrument,
    InstrumentType,
    MarketSession,
    NewsArticle,
    Quote,
    SearchResult,
)
from finance_core.exceptions import SymbolNotFound

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class FakeMarketDataProvider:
    """In-memory deterministic fake MarketDataProvider for unit & integration tests."""

    def __init__(
        self,
        *,
        quotes: dict[str, Quote] | None = None,
        histories: dict[str, HistoricalPrices] | None = None,
        profiles: dict[str, CompanyProfile] | None = None,
        news: dict[str, list[NewsArticle]] | None = None,
        search_results: list[SearchResult] | None = None,
    ) -> None:
        self.quotes = quotes or {}
        self.histories = histories or {}
        self.profiles = profiles or {}
        self.news = news or {}
        self.search_results = search_results or []
        self.calls: list[tuple[str, Any]] = []

    async def get_quote(self, symbol: str, *, display_symbol: str | None = None, is_crypto: bool = False) -> Quote:
        self.calls.append(("get_quote", symbol))
        if symbol not in self.quotes:
            raise SymbolNotFound(f"Unknown symbol {symbol}")
        q = self.quotes[symbol]
        if display_symbol and q.instrument.display_symbol != display_symbol:
            inst = Instrument(
                symbol=q.instrument.symbol,
                display_symbol=display_symbol,
                name=q.instrument.name,
                instrument_type=InstrumentType.CRYPTO if is_crypto else q.instrument.instrument_type,
                exchange=q.instrument.exchange,
                exchange_timezone=q.instrument.exchange_timezone,
                currency=q.instrument.currency,
            )
            return Quote(
                instrument=inst,
                price=q.price,
                previous_close=q.previous_close,
                open_price=q.open_price,
                day_low=q.day_low,
                day_high=q.day_high,
                week52_low=q.week52_low,
                week52_high=q.week52_high,
                volume=q.volume,
                avg_volume=q.avg_volume,
                market_cap=q.market_cap,
                market_time=q.market_time,
                session=q.session,
                pre_price=q.pre_price,
                pre_change=q.pre_change,
                pre_change_pct=q.pre_change_pct,
                pre_time=q.pre_time,
                post_price=q.post_price,
                post_change=q.post_change,
                post_change_pct=q.post_change_pct,
                post_time=q.post_time,
            )
        return q

    async def get_history(self, symbol: str, *, period: str = "1mo") -> HistoricalPrices:
        self.calls.append(("get_history", (symbol, period)))
        if symbol not in self.histories:
            raise SymbolNotFound(f"Unknown history {symbol}")
        return self.histories[symbol]

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        self.calls.append(("search", query))
        return self.search_results[:max_results]

    async def get_company_profile(self, symbol: str) -> CompanyProfile:
        self.calls.append(("get_company_profile", symbol))
        if symbol not in self.profiles:
            raise SymbolNotFound(f"Unknown profile {symbol}")
        return self.profiles[symbol]

    async def get_news(self, symbol: str, *, count: int = 5) -> list[NewsArticle]:
        self.calls.append(("get_news", symbol))
        return self.news.get(symbol, [])[:count]


def make_sample_quote(
    symbol: str = "AAPL",
    *,
    display_symbol: str | None = None,
    name: str = "Apple Inc.",
    price: float = 195.5,
    previous_close: float | None = 192.0,
    currency: str | None = "USD",
    instrument_type: InstrumentType = InstrumentType.EQUITY,
    session: MarketSession = MarketSession.REGULAR,
) -> Quote:
    return Quote(
        instrument=Instrument(
            symbol=symbol,
            display_symbol=display_symbol or symbol,
            name=name,
            instrument_type=instrument_type,
            exchange="NMS",
            currency=currency,
        ),
        price=price,
        previous_close=previous_close,
        day_low=price - 2.0,
        day_high=price + 2.0,
        week52_low=price - 30.0,
        week52_high=price + 30.0,
        volume=45_200_000.0,
        market_cap=3_000_000_000_000.0 if instrument_type == InstrumentType.EQUITY else None,
        market_time=1730926800,
        session=session,
    )


def make_sample_history(symbol: str = "AAPL", period: str = "1mo") -> HistoricalPrices:
    return HistoricalPrices(
        symbol=symbol,
        period=period,
        points=(
            HistoryPoint(timestamp=1730851200, close=190.0),
            HistoryPoint(timestamp=1730937600, close=192.5),
            HistoryPoint(timestamp=1731024000, close=195.5),
        ),
    )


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
