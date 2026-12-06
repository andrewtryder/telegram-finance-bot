"""Unit tests for unified formatting and CPU-optimized PNG chart rendering."""

from __future__ import annotations

import io
import math

from PIL import Image

from finance_core.presentation import (
    format_compact_number,
    format_currency_price,
    format_market_cap,
    format_market_time_utc,
    format_volume,
    render_chart,
    trend_arrow,
    truncate_text,
)


def test_format_currency_price_currencies_and_edge_cases():
    assert format_currency_price(195.5, "USD") == "$195.50"
    assert format_currency_price(0.005, "USD", is_crypto=True) == "$0.0050"
    assert format_currency_price(0.25, "USD") == "$0.2500"
    assert format_currency_price(100.0, "EUR") == "EUR 100.00"
    assert format_currency_price(11250.0, "GBp") == "GBP 112.50"
    assert format_currency_price(2650.0, "JPY") == "JPY 2,650.00"
    assert format_currency_price(5920.25, "USD", is_index=True) == "5,920.25"
    assert format_currency_price(float("nan"), "USD") is None
    assert format_currency_price(float("inf"), "USD") is None
    assert format_currency_price(None, "USD") is None


def test_format_market_cap_and_volume_and_time():
    assert format_market_cap(3_000_000_000_000, "USD") == "$3.00T"
    assert format_market_cap(3_000_000_000_000, "EUR") == "EUR 3.00T"
    assert format_market_cap(1_500_000_000, "GBp") == "GBP 1.50B"
    assert format_market_cap(None, "USD") == "N/A"
    assert format_volume(45_200_000) == "45.20M"
    assert format_volume(float("nan")) == "N/A"
    assert format_compact_number(4500) == "4.50K"
    assert format_market_time_utc(1730926800) == "2024-11-06 21:00:00 UTC"
    assert format_market_time_utc(None) == ""
    assert trend_arrow(0.0) == "▪️"
    assert trend_arrow(1.0) == "🔺"
    assert trend_arrow(-1.0) == "🔻"
    assert trend_arrow(None) == "▪️"
    assert truncate_text("word " * 100, max_length=20).endswith("...")


def test_render_chart_decodes_cleanly_with_pillow_and_handles_edge_cases():
    # Insufficient points -> None
    assert render_chart([100.0]) is None
    assert render_chart([math.nan, 100.0, None]) is None

    # Flat series
    flat_png = render_chart([50.0, 50.0, 50.0], symbol="FLAT", period="1MO")
    assert flat_png is not None
    img = Image.open(io.BytesIO(flat_png))
    assert img.size == (640, 360)
    assert img.mode == "RGBA"

    # Sub-dollar + gaps + aligned timestamps (NaN in middle must not shift final date)
    gapped_png = render_chart(
        [0.12, math.nan, 0.15, 0.18],
        symbol="DOGE-USD",
        period="3MO",
        timestamps=[1730851200, 1730937600, 1731024000, 1731110400],
    )
    assert gapped_png is not None
    img2 = Image.open(io.BytesIO(gapped_png))
    assert img2.size == (640, 360)
