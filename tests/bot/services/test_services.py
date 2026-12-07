"""Migrated tests for YFinanceProvider, QuoteService, ResearchService, and CommandDispatcher."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from bot.providers import YFinanceProvider
from finance_core.commands import CommandDispatcher
from finance_core.domain import CommandRequest
from finance_core.exceptions import ProviderUnavailable, SymbolNotFound
from finance_core.infrastructure import AsyncTTLCache, MetricsRegistry
from finance_core.security import AccessPolicy, RateLimiter
from finance_core.services import QuoteService, ResearchService


class _FakeTicker:
    def __init__(self, info_data=None, fast_info_data=None):
        self._info = info_data or {}
        self.fast_info = fast_info_data or {}

    @property
    def info(self):
        return self._info() if callable(self._info) else self._info


def _make_dispatcher(provider: YFinanceProvider, *, cache: AsyncTTLCache | None = None) -> CommandDispatcher:
    return CommandDispatcher(
        provider=provider,
        access_policy=AccessPolicy.from_values("public", ""),
        rate_limiter=RateLimiter(user_cooldown=0.0),
        metrics=MetricsRegistry(scope="test"),
        enforce_guards=False,
        cache=cache,
    )


@pytest.mark.asyncio
async def test_get_quote_formatted_success():
    provider = YFinanceProvider(
        ticker_factory=lambda _s: _FakeTicker(
            {
                "shortName": "Apple Inc.",
                "regularMarketPrice": 150.50,
                "previousClose": 149.00,
                "regularMarketTime": 1672531200,
                "currency": "USD",
            }
        )
    )
    svc = QuoteService(provider)
    result = await svc.get_quote_text("AAPL")
    assert "<b>Price:</b> $150.50" in result or "<b>Regular Close:</b> $150.50" in result
    assert "📈 <b>Apple Inc. (AAPL)</b>" in result
    assert "<b>Today:</b>" in result


@pytest.mark.asyncio
async def test_get_quote_formatted_missing_price():
    provider = YFinanceProvider(ticker_factory=lambda _s: _FakeTicker({"shortName": "Invalid"}))
    svc = QuoteService(provider)
    result = await svc.get_quote_text("INVALID")
    assert "Could not find data for <b>INVALID</b>." in result


@pytest.mark.asyncio
async def test_get_quote_formatted_exception():
    class _FailingProvider(YFinanceProvider):
        async def get_quote(self, symbol: str, *, display_symbol: str | None = None, is_crypto: bool = False):
            raise ProviderUnavailable("Network error")

    dispatcher = _make_dispatcher(_FailingProvider())
    resp = await dispatcher.dispatch(CommandRequest(command="stock", args=("AAPL",), chat_id=1, user_id=1))
    assert resp.text == "Market data is unavailable right now. Please try again later."


@pytest.mark.asyncio
async def test_search_symbols_returns_quotes():
    calls = 0

    def fake_search(query, **_kwargs):
        nonlocal calls
        calls += 1
        return SimpleNamespace(
            quotes=[{"symbol": "AAPL", "shortname": "Apple Inc.", "exchDisp": "NASDAQ", "typeDisp": "EQUITY"}]
        )

    provider = YFinanceProvider(search_factory=fake_search)
    cache = AsyncTTLCache(maxsize=10, default_ttl=300.0)
    svc = ResearchService(provider, cache=cache)

    result1 = await svc.search_text("Apple")
    assert "AAPL" in result1
    assert "Apple Inc." in result1
    assert calls == 1

    # Second call within TTL should hit the cache, not call yfinance again.
    result2 = await svc.search_text("Apple")
    assert result2 == result1
    assert calls == 1


@pytest.mark.asyncio
async def test_search_symbols_handles_failure():
    class _FailingProvider(YFinanceProvider):
        async def search(self, query: str, *, max_results: int = 5):
            raise ProviderUnavailable("Yahoo unavailable")

    dispatcher = _make_dispatcher(_FailingProvider())
    resp = await dispatcher.dispatch(CommandRequest(command="search", args=("Apple",), chat_id=1, user_id=1))
    assert resp.text == "Market data is unavailable right now. Please try again later."


@pytest.mark.asyncio
async def test_yfinance_timeout():
    def slow_info():
        time.sleep(0.15)
        return {"regularMarketPrice": 100.0, "currency": "USD"}

    provider = YFinanceProvider(
        timeout=0.05,
        total_deadline=0.1,
        max_attempts=1,
        initial_backoff=0.001,
        ticker_factory=lambda _s: _FakeTicker(slow_info),
    )

    with pytest.raises(ProviderUnavailable):
        await provider.get_quote("AAPL")

    dispatcher = _make_dispatcher(provider)
    resp = await dispatcher.dispatch(CommandRequest(command="stock", args=("AAPL",), chat_id=1, user_id=1))
    assert resp.text == "Market data is unavailable right now. Please try again later."


@pytest.mark.asyncio
async def test_transient_failure_retry():
    calls = 0

    def flaky_info():
        nonlocal calls
        calls += 1
        if calls == 1:
            time.sleep(0.12)
        return {"regularMarketPrice": 150.5, "previousClose": 149.0, "shortName": "Apple Inc.", "currency": "USD"}

    provider = YFinanceProvider(
        timeout=0.05,
        total_deadline=1.0,
        max_attempts=2,
        initial_backoff=0.001,
        ticker_factory=lambda _s: _FakeTicker(flaky_info),
    )

    svc = QuoteService(provider)
    result = await svc.get_quote_text("AAPL")
    assert "$150.50" in result
    assert "Apple Inc. (AAPL)" in result
    assert calls == 2

    # Non-retryable SymbolNotFound must still propagate cleanly as user-friendly message
    empty_provider = YFinanceProvider(ticker_factory=lambda _s: _FakeTicker({}))
    with pytest.raises(SymbolNotFound):
        await empty_provider.get_quote("MISSING")
