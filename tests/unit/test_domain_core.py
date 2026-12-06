"""Unit tests for extracted finance_core.domain and finance_core.infrastructure.metrics."""

from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from finance_core.domain import (
    EASTERN_TZ,
    compute_change,
    infer_market_session,
    normalize_minor_unit,
    resolve_market_symbol,
    to_finite_float,
)
from finance_core.infrastructure import MetricsRegistry


def test_to_finite_float_rejects_nan_inf_and_bool():
    assert to_finite_float(123.45) == 123.45
    assert to_finite_float("42.5") == 42.5
    assert to_finite_float(0) == 0.0
    assert to_finite_float(float("nan")) is None
    assert to_finite_float(float("inf")) is None
    assert to_finite_float(float("-inf")) is None
    assert to_finite_float(True) is None
    assert to_finite_float("") is None
    assert to_finite_float(None) is None


def test_normalize_minor_unit_gbp():
    val, curr = normalize_minor_unit(11250.0, "GBp")
    assert val == pytest.approx(112.50)
    assert curr == "GBP"
    assert normalize_minor_unit(None, "GBp") == (None, "GBP")
    assert normalize_minor_unit(195.5, "USD") == (195.5, "USD")


def test_compute_change_distinguishes_zero_from_missing():
    assert compute_change(100.0, 100.0) == (0.0, 0.0)
    assert compute_change(105.0, 100.0) == (5.0, pytest.approx(5.0))
    assert compute_change(100.0, None) == (None, None)
    assert compute_change(None, 100.0) == (None, None)
    assert compute_change(100.0, 0.0) == (None, None)
    assert compute_change(math.nan, 100.0) == (None, None)


def test_infer_market_session_avoids_us_hours_for_non_us():
    t = datetime(2026, 11, 10, 15, 0, tzinfo=EASTERN_TZ)
    assert infer_market_session("REGULAR", symbol="AAPL", now_dt=t) == "REGULAR"
    assert infer_market_session("PREPRE", symbol="AAPL", now_dt=t) == "PRE"
    assert infer_market_session("POSTPOST", symbol="AAPL", now_dt=t) == "POST"
    assert infer_market_session(None, symbol="AZN.L", exchange_timezone="Europe/London", now_dt=t) == "UNKNOWN"
    assert (
        infer_market_session(None, symbol="AAPL", now_dt=datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc))
        == "REGULAR"
    )


def test_resolve_market_symbol_unified():
    assert resolve_market_symbol("AAPL") == ("AAPL", "AAPL", False)
    assert resolve_market_symbol("btc") == ("BTC-USD", "BTC/USD", True)
    assert resolve_market_symbol("ETH/EUR") == ("ETH-EUR", "ETH/EUR", True)
    assert resolve_market_symbol("bad$$") is None


def test_metrics_registry_bounded_and_scoped():
    reg = MetricsRegistry(scope="isolate-local")
    reg.record_command("stock")
    reg.record_provider_error("yahoo")
    reg.record_cache_hit()
    reg.record_cache_miss()
    reg.record_rate_limited()
    reg.record_duplicate()
    reg.record_delivery_error()
    snap = reg.snapshot()
    assert snap["scope"] == "isolate-local"
    assert snap["commands_total"] == {"stock": 1}
    assert snap["provider_errors"] == {"yahoo": 1}
    assert snap["cache_hits"] == 1
    assert snap["cache_misses"] == 1
    assert snap["rate_limited_total"] == 1
    assert snap["duplicates_total"] == 1
    assert snap["delivery_errors_total"] == 1
    html_out = reg.format_stats_html(runtime_label="Cloudflare Python Worker", title="Admin Stats")
    assert "isolate-local" in html_out
    assert "yahoo: 1" in html_out
