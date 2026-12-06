"""Safe financial numeric helpers and minor-unit currency normalization."""

from __future__ import annotations

import math
from typing import Any

# Minor-unit currencies mapped to (major_iso_code, divisor)
_MINOR_UNIT_CURRENCIES: dict[str, tuple[str, float]] = {
    "GBp": ("GBP", 100.0),
    "ZAc": ("ZAR", 100.0),
    "ILA": ("ILS", 100.0),
}


def to_finite_float(value: Any) -> float | None:
    """Convert value to a finite float, rejecting None, booleans, NaN, and +/-Inf."""
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def normalize_minor_unit(value: float | None, currency: str | None) -> tuple[float | None, str | None]:
    """Normalize minor-unit equity quotes (e.g. GBp pence -> GBP pounds)."""
    if currency in _MINOR_UNIT_CURRENCIES:
        major_code, divisor = _MINOR_UNIT_CURRENCIES[currency]
        if value is None:
            return None, major_code
        return value / divisor, major_code
    return value, currency


def compute_change(price: float | None, previous_close: float | None) -> tuple[float | None, float | None]:
    """Compute (absolute_change, percent_change) safely; never fabricate 0.0 for missing inputs."""
    p = to_finite_float(price)
    prev = to_finite_float(previous_close)
    if p is None or prev is None or prev <= 0:
        return None, None
    change = p - prev
    pct = (change / prev) * 100.0
    if not (math.isfinite(change) and math.isfinite(pct)):
        return None, None
    return change, pct
