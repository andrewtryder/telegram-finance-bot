"""Tests for quote formatting, extended hours (pre/post-market), and session labeling."""

from __future__ import annotations

from datetime import datetime

import pytest

from bot.metrics import record_provider_error, reset, snapshot
from bot.providers import YFinanceProvider
from finance_core.domain import EASTERN_TZ, Instrument, InstrumentType, MarketSession, Quote, format_et_time
from finance_core.presentation import format_currency_price
from finance_core.presentation.templates import render_compact_quote, render_quote


@pytest.fixture(autouse=True)
def _reset_metrics():
    reset()
    yield
    reset()


class _FakeTicker:
    def __init__(self, info_data: dict) -> None:
        self.info = info_data
        self.fast_info: dict = {}


async def _render_from_raw(
    raw_info: dict,
    symbol: str = "AAPL",
    *,
    display_symbol: str | None = None,
    is_crypto: bool = False,
    now_dt: datetime | None = None,
) -> str:
    provider = YFinanceProvider(
        ticker_factory=lambda _s: _FakeTicker(raw_info),
        clock=(lambda: now_dt) if now_dt is not None else None,
    )
    quote = await provider.get_quote(symbol, display_symbol=display_symbol, is_crypto=is_crypto)
    return render_quote(quote)


def test_format_price_crypto_sub_dollar():
    assert format_currency_price(0.1234, "USD", is_crypto=True, sub_dollar_precision=True) == "$0.1234"
    assert format_currency_price(1.5, "USD", is_crypto=True, sub_dollar_precision=True) == "$1.50"
    assert format_currency_price(0.1234, "USD", is_crypto=False, sub_dollar_precision=False) == "$0.12"
    assert format_currency_price(None, "USD") is None
    assert format_currency_price("invalid", "USD") is None


def test_format_et_time():
    # 1700000000 is 2023-11-14 22:13:20 UTC -> 17:13:20 EST -> 5:13 PM ET
    formatted = format_et_time(1700000000)
    assert formatted.endswith("ET")
    assert ":" in formatted
    assert "AM" in formatted or "PM" in formatted
    assert format_et_time(None) == ""


def test_format_compact_quote_up():
    quote = Quote(
        instrument=Instrument(symbol="AAPL", display_symbol="AAPL", name="Apple Inc.", currency="USD"),
        price=110.0,
        previous_close=100.0,
    )
    line = render_compact_quote(quote)
    assert "AAPL" in line
    assert "$110.00" in line
    assert "+10.00" in line
    assert "(+10.00%)" in line


def test_format_compact_quote_crypto_sub_dollar():
    quote = Quote(
        instrument=Instrument(
            symbol="DOGE-USD",
            display_symbol="DOGE/USD",
            name="Dogecoin USD",
            instrument_type=InstrumentType.CRYPTO,
            currency="USD",
        ),
        price=0.0842,
        previous_close=0.0800,
        session=MarketSession.CONTINUOUS,
    )
    line = render_compact_quote(quote)
    assert "DOGE/USD" in line
    assert "$0.0842" in line
    assert "+0.0042" in line


def test_format_compact_quote_missing_prev_close():
    quote = Quote(
        instrument=Instrument(symbol="XYZ", display_symbol="XYZ", name="XYZ Corp", currency="USD"),
        price=50.0,
        previous_close=None,
    )
    line = render_compact_quote(quote)
    assert "XYZ" in line
    assert "$50.00" in line
    assert "(" not in line


@pytest.mark.asyncio
async def test_get_quote_formatted_pre_market():
    ref_now = datetime(2026, 11, 10, 8, 30, tzinfo=EASTERN_TZ)
    pre_time = int(datetime(2026, 11, 10, 8, 15, tzinfo=EASTERN_TZ).timestamp())
    reg_time = int(datetime(2026, 11, 9, 16, 0, tzinfo=EASTERN_TZ).timestamp())
    mock_data = {
        "shortName": "Apple Inc.",
        "currency": "USD",
        "regularMarketPrice": 250.0,
        "previousClose": 248.5,
        "marketState": "PRE",
        "preMarketPrice": 252.15,
        "preMarketChange": 3.65,
        "preMarketChangePercent": 1.47,
        "regularMarketTime": reg_time,
        "preMarketTime": pre_time,
    }
    result = await _render_from_raw(mock_data, "AAPL", now_dt=ref_now)

    assert "Apple Inc. (AAPL)" in result
    assert "Regular Price:</b> $250.00" in result
    assert "Previous Close:</b> $248.50" in result
    assert "🌅 <b>Pre-Market:</b> $252.15" in result
    assert "+$3.65" in result
    assert "(+1.47%)" in result
    assert "Session:</b> Pre-market" in result
    assert "Nov 10, 8:15 AM ET" in result


@pytest.mark.asyncio
async def test_get_quote_formatted_after_hours():
    ref_now = datetime(2026, 11, 10, 17, 30, tzinfo=EASTERN_TZ)
    reg_time = int(datetime(2026, 11, 10, 16, 0, tzinfo=EASTERN_TZ).timestamp())
    post_time = int(datetime(2026, 11, 10, 17, 15, tzinfo=EASTERN_TZ).timestamp())
    mock_data = {
        "shortName": "Apple Inc.",
        "currency": "USD",
        "regularMarketPrice": 250.0,
        "previousClose": 248.5,
        "marketState": "POST",
        "postMarketPrice": 251.25,
        "postMarketChange": 1.25,
        "postMarketChangePercent": 0.50,
        "regularMarketTime": reg_time,
        "postMarketTime": post_time,
    }
    result = await _render_from_raw(mock_data, "AAPL", now_dt=ref_now)

    assert "Apple Inc. (AAPL)" in result
    assert "Regular Close:</b> $250.00" in result
    assert "🌙 <b>After-Hours:</b> $251.25" in result
    assert "+$1.25" in result
    assert "(+0.50%)" in result
    assert "Session:</b> After-hours" in result
    assert "Nov 10, 5:15 PM ET" in result


@pytest.mark.asyncio
async def test_get_quote_formatted_regular_session():
    mock_data = {
        "shortName": "Apple Inc.",
        "currency": "USD",
        "regularMarketPrice": 250.0,
        "previousClose": 248.5,
        "open": 249.0,
        "marketState": "REGULAR",
        "dayHigh": 251.0,
        "dayLow": 248.0,
    }
    result = await _render_from_raw(mock_data, "AAPL")

    assert "Apple Inc. (AAPL)" in result
    assert "Price:</b> $250.00" in result
    assert "Prev Close $248.50" in result
    assert "Open $249.00" in result
    assert "Session:</b> Regular market" in result
    assert "Pre-Market" not in result
    assert "After-Hours" not in result


@pytest.mark.asyncio
async def test_get_quote_formatted_crypto():
    mock_data = {
        "shortName": "Bitcoin USD",
        "currency": "USD",
        "regularMarketPrice": 65432.10,
        "previousClose": 64000.0,
        "marketState": "REGULAR",
    }
    result = await _render_from_raw(mock_data, "BTC-USD", display_symbol="BTC", is_crypto=True)

    assert "🪙 <b>Bitcoin USD (BTC)</b>" in result
    assert "$65,432.10" in result
    assert "24/7 continuous trading" in result
    assert "Pre-Market" not in result
    assert "After-Hours" not in result


@pytest.mark.asyncio
async def test_get_quote_formatted_cash_index():
    mock_data = {
        "shortName": "S&P 500",
        "currency": "USD",
        "regularMarketPrice": 5000.0,
        "previousClose": 4950.0,
        "marketState": "POST",
        "postMarketPrice": 5010.0,  # Cash indices do not have extended hours trades
    }
    result = await _render_from_raw(mock_data, "^GSPC", display_symbol="S&P 500", is_crypto=False)

    assert "S&amp;P 500" in result
    assert "Regular cash index" in result
    assert "Pre-Market" not in result
    assert "After-Hours" not in result


@pytest.mark.asyncio
async def test_get_quote_formatted_stale_pre_market_not_displayed():
    # If regular session traded after pre-market, pre-market quote is stale and must not be shown as active
    mock_data = {
        "shortName": "Apple Inc.",
        "currency": "USD",
        "regularMarketPrice": 250.0,
        "previousClose": 248.5,
        "marketState": "REGULAR",
        "preMarketPrice": 247.0,
        "preMarketTime": 1700000000,
        "regularMarketTime": 1700005000,
    }
    result = await _render_from_raw(mock_data, "AAPL")

    assert "Session:</b> Regular market" in result
    assert "Pre-Market:" not in result


@pytest.mark.asyncio
async def test_get_quote_formatted_missing_or_zero_prev_close():
    mock_data = {
        "shortName": "IPO Corp",
        "currency": "USD",
        "regularMarketPrice": 15.0,
        "previousClose": 0.0,
        "marketState": "REGULAR",
    }
    result = await _render_from_raw(mock_data, "IPOC")

    assert "IPO Corp" in result
    assert "$15.00" in result
    assert "Session:</b> Regular market" in result
    assert "Today:" not in result


@pytest.mark.asyncio
async def test_get_quote_formatted_closed_market_with_post_trade():
    mock_data = {
        "shortName": "Tesla Inc.",
        "currency": "USD",
        "regularMarketPrice": 200.0,
        "previousClose": 195.0,
        "marketState": "CLOSED",
        "postMarketPrice": 205.0,
        "postMarketChange": 5.0,
        "postMarketChangePercent": 2.5,
        "regularMarketTime": 1700000000,
        "postMarketTime": 1700005000,
    }
    result = await _render_from_raw(mock_data, "TSLA")

    assert "Session:</b> Closed" in result
    assert "🌙 <b>After-Hours Close:</b> $205.00 (+2.50%)" in result


def test_format_et_time_daylight_saving():
    # Summer (July 1, 2024 16:00 UTC -> 12:00 PM EDT)
    summer_epoch = 1719849600
    assert format_et_time(summer_epoch) == "Jul 1, 12:00 PM ET"

    # Winter (Jan 1, 2024 17:00 UTC -> 12:00 PM EST)
    winter_epoch = 1704128400
    assert format_et_time(winter_epoch) == "Jan 1, 12:00 PM ET"


def test_metrics_provider_error():
    record_provider_error("yahoo")
    snap = snapshot()
    assert snap["provider_errors"]["yahoo"] == 1


@pytest.mark.asyncio
async def test_pre_market_missing_timestamp_rejected():
    # If preMarketTime is missing/None, pre-market quote must be rejected as stale/unverified
    ref_now = datetime(2026, 11, 10, 8, 30, tzinfo=EASTERN_TZ)
    mock_data = {
        "shortName": "Apple Inc.",
        "currency": "USD",
        "regularMarketPrice": 250.0,
        "previousClose": 248.5,
        "marketState": "PRE",
        "preMarketPrice": 252.15,
        "preMarketChange": 3.65,
        "preMarketChangePercent": 1.47,
        "regularMarketTime": int(datetime(2026, 11, 9, 16, 0, tzinfo=EASTERN_TZ).timestamp()),
        "preMarketTime": None,  # Missing timestamp
    }
    result = await _render_from_raw(mock_data, "AAPL", now_dt=ref_now)

    assert "Session:</b> Closed" in result
    assert "🌅 <b>Pre-Market:</b>" not in result


@pytest.mark.asyncio
async def test_pre_market_friday_timestamp_on_monday_rejected():
    # On Monday morning, a Friday pre-market trade timestamp must be rejected
    monday_morning = datetime(2026, 11, 9, 8, 30, tzinfo=EASTERN_TZ)  # Monday Nov 9
    friday_pre_time = int(datetime(2026, 11, 6, 8, 15, tzinfo=EASTERN_TZ).timestamp())  # Friday Nov 6
    friday_reg_time = int(datetime(2026, 11, 6, 16, 0, tzinfo=EASTERN_TZ).timestamp())

    mock_data = {
        "shortName": "Apple Inc.",
        "currency": "USD",
        "regularMarketPrice": 250.0,
        "previousClose": 248.5,
        "marketState": "PRE",  # Provider still reports PRE
        "preMarketPrice": 252.15,
        "preMarketChange": 3.65,
        "preMarketChangePercent": 1.47,
        "regularMarketTime": friday_reg_time,
        "preMarketTime": friday_pre_time,  # Old Friday pre-market trade
    }
    result = await _render_from_raw(mock_data, "AAPL", now_dt=monday_morning)

    assert "Session:</b> Closed" in result
    assert "🌅 <b>Pre-Market:</b>" not in result


@pytest.mark.asyncio
async def test_pre_market_weekend_rejected():
    # On Saturday, active pre-market must not be shown even if marketState says PRE
    saturday = datetime(2026, 11, 7, 8, 30, tzinfo=EASTERN_TZ)
    pre_time = int(datetime(2026, 11, 7, 8, 15, tzinfo=EASTERN_TZ).timestamp())
    mock_data = {
        "shortName": "Apple Inc.",
        "currency": "USD",
        "regularMarketPrice": 250.0,
        "previousClose": 248.5,
        "marketState": "PRE",
        "preMarketPrice": 252.15,
        "preMarketTime": pre_time,
    }
    result = await _render_from_raw(mock_data, "AAPL", now_dt=saturday)

    assert "Session:</b> Closed" in result
    assert "🌅 <b>Pre-Market:</b>" not in result


@pytest.mark.asyncio
async def test_post_market_missing_timestamp_rejected():
    # If postMarketTime is missing/None, after-hours quote must not be shown as active
    ref_now = datetime(2026, 11, 10, 17, 30, tzinfo=EASTERN_TZ)
    mock_data = {
        "shortName": "Apple Inc.",
        "currency": "USD",
        "regularMarketPrice": 250.0,
        "previousClose": 248.5,
        "marketState": "POST",
        "postMarketPrice": 251.25,
        "regularMarketTime": int(datetime(2026, 11, 10, 16, 0, tzinfo=EASTERN_TZ).timestamp()),
        "postMarketTime": None,
    }
    result = await _render_from_raw(mock_data, "AAPL", now_dt=ref_now)

    assert "Session:</b> Closed" in result
    assert "🌙 <b>After-Hours:</b>" not in result
