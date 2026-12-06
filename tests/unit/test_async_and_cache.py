"""Unit tests for bounded concurrency, selective retries, timed-out thread accounting, and single-flight cache."""

from __future__ import annotations

import asyncio
import threading

import pytest

from bot.providers import YFinanceProvider
from finance_core.exceptions import (
    InvalidProviderResponse,
    ProviderRateLimited,
    ProviderUnavailable,
    SymbolNotFound,
)
from finance_core.infrastructure import AsyncTTLCache, MetricsRegistry, retry_transient
from finance_core.services import QuoteService
from tests.conftest import FakeClock, FakeMarketDataProvider, make_sample_quote


@pytest.mark.asyncio
async def test_single_flight_coalescing_and_deterministic_ttl():
    clock = FakeClock()
    metrics = MetricsRegistry()
    cache = AsyncTTLCache(maxsize=10, default_ttl=30.0, clock=clock.monotonic, metrics=metrics)

    calls = 0
    gate = asyncio.Event()

    async def load():
        nonlocal calls
        calls += 1
        await gate.wait()
        return "value-1"

    tasks = [asyncio.create_task(cache.get_or_load("k1", load)) for _ in range(10)]
    await asyncio.sleep(0.01)
    gate.set()
    results = await asyncio.gather(*tasks)
    assert results == ["value-1"] * 10
    assert calls == 1

    # Hit before expiration
    assert await cache.get_or_load("k1", load) == "value-1"
    assert metrics.snapshot()["cache_hits"] == 1

    # Miss after monotonic expiration
    clock.advance(31.0)
    assert await cache.get_or_load("k1", load) == "value-1"
    assert calls == 2


@pytest.mark.asyncio
async def test_negative_caching_and_stale_on_error():
    clock = FakeClock()
    cache = AsyncTTLCache(maxsize=10, default_ttl=10.0, negative_ttl=15.0, stale_ttl=60.0, clock=clock.monotonic)

    neg_calls = 0

    async def not_found():
        nonlocal neg_calls
        neg_calls += 1
        raise SymbolNotFound("MISSING")

    with pytest.raises(SymbolNotFound):
        await cache.get_or_load("neg", not_found)
    with pytest.raises(SymbolNotFound):
        await cache.get_or_load("neg", not_found)
    assert neg_calls == 1

    # Stale-on-error via QuoteService
    provider = FakeMarketDataProvider(quotes={"AAPL": make_sample_quote("AAPL")})
    svc = QuoteService(provider, cache=cache, quote_ttl=10.0)
    fresh = await svc.get_quote_text("AAPL")
    assert "Apple Inc." in fresh
    assert "Showing cached quote" not in fresh

    clock.advance(15.0)

    async def down(*_a, **_kw):
        raise ProviderUnavailable("upstream down")

    provider.get_quote = down  # type: ignore[method-assign]
    stale = await svc.get_quote_text("AAPL")
    assert "Apple Inc." in stale
    assert "Showing cached quote" in stale


@pytest.mark.asyncio
async def test_retry_transient_skips_non_retryable_and_exhausts_transient():
    clock = FakeClock()
    sleeps: list[float] = []

    async def fake_sleep(d: float) -> None:
        sleeps.append(d)
        clock.advance(d)

    # Non-retryable SymbolNotFound -> 1 attempt only
    attempts = 0

    async def sym_err(_budget):
        nonlocal attempts
        attempts += 1
        raise SymbolNotFound("NOPE")

    with pytest.raises(SymbolNotFound):
        await retry_transient(sym_err, max_attempts=3, clock=clock.monotonic, sleeper=fake_sleep)
    assert attempts == 1

    # InvalidProviderResponse -> 1 attempt only
    attempts = 0

    async def bad_resp(_budget):
        nonlocal attempts
        attempts += 1
        raise InvalidProviderResponse("bad")

    with pytest.raises(InvalidProviderResponse):
        await retry_transient(bad_resp, max_attempts=3, clock=clock.monotonic, sleeper=fake_sleep)
    assert attempts == 1

    # Retryable ProviderRateLimited respects retry_after
    attempts = 0

    async def rate_err(_budget):
        nonlocal attempts
        attempts += 1
        raise ProviderRateLimited(retry_after=1.5)

    with pytest.raises(ProviderRateLimited):
        await retry_transient(rate_err, max_attempts=2, total_deadline=10.0, clock=clock.monotonic, sleeper=fake_sleep)
    assert attempts == 2
    assert sleeps == [1.5]


@pytest.mark.asyncio
async def test_yfinance_provider_bounded_concurrency_and_timed_out_thread_accounting():
    release_thread = threading.Event()
    started = threading.Event()

    def slow_fn():
        started.set()
        release_thread.wait(timeout=2.0)
        return {"regularMarketPrice": 100.0, "currency": "USD"}

    class _SlowTicker:
        def __init__(self, _sym: str):
            self.fast_info = {}

        @property
        def info(self):
            return slow_fn()

    provider = YFinanceProvider(
        timeout=0.05,
        total_deadline=0.1,
        max_attempts=1,
        max_concurrency=1,
        ticker_factory=_SlowTicker,
    )

    with pytest.raises(ProviderUnavailable):
        await provider.get_quote("AAPL")

    # Timed-out thread is still running -> semaphore permit must still be held!
    assert started.is_set()
    assert provider._in_flight_threads == 1
    assert provider._semaphore.locked() is True

    # Release the background thread and await completion via Event instead of polling sleep
    drained = asyncio.Event()
    orig_release = provider._semaphore.release

    def _notify_release() -> None:
        orig_release()
        if provider._in_flight_threads == 0:
            drained.set()

    provider._semaphore.release = _notify_release  # type: ignore[method-assign]
    release_thread.set()
    await asyncio.wait_for(drained.wait(), timeout=2.0)

    assert provider._in_flight_threads == 0
    assert provider._semaphore.locked() is False
