"""Unit tests for finance_core services, command parser, registry, templates, and dispatcher."""

from __future__ import annotations

import pytest

from finance_core.commands import COMMAND_SPECS, CommandDispatcher, parse_command_text, resolve_command_name
from finance_core.domain import (
    CommandRequest,
    Instrument,
    InstrumentType,
    MarketSession,
    Quote,
)
from finance_core.exceptions import ProviderUnavailable
from finance_core.infrastructure import MetricsRegistry
from finance_core.presentation.templates import render_quote
from finance_core.security import AccessPolicy, RateLimiter
from tests.conftest import FakeClock, FakeMarketDataProvider, make_sample_history, make_sample_quote


def test_parse_command_text_and_registry():
    p1 = parse_command_text("/stock@mybot AAPL")
    assert p1 is not None
    assert p1.command == "stock"
    assert p1.mention == "mybot"
    assert p1.args == ("AAPL",)

    assert parse_command_text("hello world") is None
    assert resolve_command_name("indicies") == "indices"
    assert resolve_command_name("help") == "start"
    assert "weekHigh" not in COMMAND_SPECS["stock"].help_html


def test_render_quote_handles_gbp_index_missing_change_and_stale():
    # GBp already normalized to GBP in provider; no hardcoded $
    gbp_q = make_sample_quote("AZN.L", name="AstraZeneca", price=112.50, previous_close=110.0, currency="GBP")
    txt = render_quote(gbp_q)
    assert "GBP 112.50" in txt
    assert "$" not in txt

    # Index rendered in points without $
    idx_q = make_sample_quote(
        "^GSPC", name="S&P 500", price=5920.25, previous_close=None, instrument_type=InstrumentType.INDEX
    )
    idx_txt = render_quote(idx_q)
    assert "5,920.25" in idx_txt
    assert "$" not in idx_txt
    assert "Today:" not in idx_txt  # missing previous close does not fabricate 0.00%

    # Stale-on-error banner + extended-hours pre-market
    stale_q = Quote(
        instrument=Instrument(symbol="AAPL", display_symbol="AAPL", name="Apple Inc.", currency="USD"),
        price=195.0,
        previous_close=192.0,
        session=MarketSession.PRE,
        pre_price=196.5,
        pre_change=4.5,
        pre_change_pct=2.34,
        pre_time=1730900000,
        stale_on_error=True,
        stale_reason="provider timeout",
    )
    stale_txt = render_quote(stale_q)
    assert "Showing cached quote" in stale_txt
    assert "Pre-Market:" in stale_txt


@pytest.mark.asyncio
async def test_dispatcher_enforces_access_rate_limit_and_provider_errors():
    clock = FakeClock()
    provider = FakeMarketDataProvider(
        quotes={"AAPL": make_sample_quote("AAPL")},
        histories={"AAPL": make_sample_history("AAPL")},
    )
    policy = AccessPolicy.from_values("private", "100", "999")
    limiter = RateLimiter(user_cooldown=2.0, clock=clock.monotonic)
    metrics = MetricsRegistry(scope="process-local")
    dispatcher = CommandDispatcher(
        provider=provider,
        access_policy=policy,
        rate_limiter=limiter,
        metrics=metrics,
        runtime_label="Test",
    )

    # Unauthorized chat
    unauth = await dispatcher.dispatch(CommandRequest(command="stock", args=("AAPL",), chat_id=999, user_id=1))
    assert unauth.text == "Access denied. This bot is private."

    # Authorized stock
    ok = await dispatcher.dispatch(CommandRequest(command="stock", args=("AAPL",), chat_id=100, user_id=1))
    assert "Apple Inc." in (ok.text or "")

    # Rate limited immediately after
    throttled = await dispatcher.dispatch(CommandRequest(command="stock", args=("AAPL",), chat_id=100, user_id=1))
    assert throttled.text == "Too many requests. Please wait a moment."
    assert metrics.snapshot()["rate_limited_total"] == 1

    # Chart returns PNG after cooldown
    clock.advance(10.0)
    chart_resp = await dispatcher.dispatch(CommandRequest(command="chart", args=("AAPL",), chat_id=100, user_id=1))
    assert chart_resp.image_png is not None and chart_resp.image_png.startswith(b"\x89PNG")

    # Provider error classified cleanly
    clock.advance(10.0)

    async def boom(*_a, **_kw):
        raise ProviderUnavailable("down")

    provider.get_quote = boom  # type: ignore[method-assign]
    err_resp = await dispatcher.dispatch(CommandRequest(command="stock", args=("MSFT",), chat_id=100, user_id=1))
    assert "unavailable" in (err_resp.text or "").lower()
    assert metrics.snapshot()["provider_errors"]["yahoo"] == 1
