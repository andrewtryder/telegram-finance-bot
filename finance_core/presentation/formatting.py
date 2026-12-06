"""Unified currency, number, timestamp, and HTML text formatting helpers."""

from __future__ import annotations

import decimal
import html
from datetime import datetime, timezone
from typing import Any

from finance_core.domain.calculations import normalize_minor_unit, to_finite_float

DIVIDER = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"


def trend_arrow(change: float | None) -> str:
    """Return a directional indicator for a finite price/level change."""
    if change is None:
        return "▪️"
    if change > 0:
        return "🔺"
    if change < 0:
        return "🔻"
    return "▪️"


def format_decimal_number(value: float, *, sub_dollar_precision: bool = False) -> str:
    """Format a finite float with 2 decimals, or 4 decimals for sub-dollar instruments."""
    decimals = 4 if sub_dollar_precision and abs(value) < 1 else 2
    val = round(decimal.Decimal(str(value)), decimals)
    parts = f"{val:,.{decimals}f}".split(".")
    return parts[0] + "." + parts[1]


def format_currency_price(
    value: Any,
    currency: str | None = "USD",
    *,
    is_crypto: bool = False,
    is_index: bool = False,
    sub_dollar_precision: bool | None = None,
) -> str | None:
    """Format a price with currency awareness (USD -> $, GBp -> GBP, indices -> points)."""
    num = to_finite_float(value)
    if num is None:
        return None

    if is_index:
        return format_decimal_number(num, sub_dollar_precision=False)

    norm_val, norm_curr = normalize_minor_unit(num, currency)
    if norm_val is None:
        return None

    sub_dollar = (is_crypto or abs(norm_val) < 1) if sub_dollar_precision is None else sub_dollar_precision
    formatted = format_decimal_number(norm_val, sub_dollar_precision=sub_dollar)
    if norm_curr == "USD":
        return f"${formatted}"
    if norm_curr:
        return f"{html.escape(norm_curr)} {formatted}"
    return formatted


def format_compact_number(value: Any) -> str | None:
    """Format large numbers compactly (T, B, M, K) or return None if invalid."""
    n = to_finite_float(value)
    if n is None:
        return None
    for threshold, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= threshold:
            return f"{(n / threshold):.2f}{suffix}"
    return f"{n:,.2f}"


def format_market_cap(value: Any, currency: str | None = "USD") -> str:
    """Format market capitalization with appropriate currency prefix."""
    n = to_finite_float(value)
    if n is None:
        return "N/A"
    _unused, norm_curr = normalize_minor_unit(None, currency)
    compact = format_compact_number(n)
    if compact is None:
        return "N/A"
    if norm_curr == "USD":
        return f"${compact}"
    if norm_curr:
        return f"{html.escape(norm_curr)} {compact}"
    return compact


def format_volume(value: Any) -> str:
    """Format trading volume without currency prefix."""
    compact = format_compact_number(value)
    return compact if compact is not None else "N/A"


def format_market_time_utc(epoch: Any) -> str:
    """Format Unix epoch seconds as UTC timestamp string."""
    ts = to_finite_float(epoch)
    if ts is None or ts <= 0:
        return ""
    try:
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except (OSError, OverflowError, ValueError):
        return ""


def truncate_text(text: str | None, max_length: int = 400) -> str:
    """Truncate descriptive text on a word boundary."""
    if not text:
        return "N/A"
    if len(text) <= max_length:
        return text
    return text[:max_length].rsplit(" ", 1)[0] + "..."
