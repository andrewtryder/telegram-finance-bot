"""Shared HTML formatting helpers and dependency-free PNG chart rendering."""

from .chart import FONT, _chunk, render_chart
from .formatting import (
    DIVIDER,
    format_compact_number,
    format_currency_price,
    format_market_cap,
    format_market_time_utc,
    format_volume,
    trend_arrow,
    truncate_text,
)

__all__ = [
    "DIVIDER",
    "FONT",
    "_chunk",
    "format_compact_number",
    "format_currency_price",
    "format_market_cap",
    "format_market_time_utc",
    "format_volume",
    "render_chart",
    "trend_arrow",
    "truncate_text",
]
