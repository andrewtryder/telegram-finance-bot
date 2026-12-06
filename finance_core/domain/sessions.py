"""Market session resolution and extended-hours freshness rules."""

from __future__ import annotations

import math
import zoneinfo
from datetime import datetime, timedelta, timezone

try:
    EASTERN_TZ: zoneinfo.ZoneInfo | timezone = zoneinfo.ZoneInfo("America/New_York")
except Exception:
    EASTERN_TZ = timezone.utc

_US_TIMEZONES = frozenset({"America/New_York", "America/Chicago", "America/Los_Angeles", "EST", "EDT"})


def _is_finite_positive(value: float | int | None) -> bool:
    if value is None or isinstance(value, bool):
        return False
    try:
        num = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(num) and num > 0


def format_et_time(epoch_seconds: int | float | None) -> str:
    """Format Unix epoch timestamp into US Eastern Time with calendar date (e.g. Nov 6, 8:42 AM ET)."""
    if not _is_finite_positive(epoch_seconds):
        return ""
    try:
        dt = datetime.fromtimestamp(float(epoch_seconds), tz=timezone.utc).astimezone(EASTERN_TZ)  # type: ignore[arg-type]
        hour = dt.hour % 12 or 12
        minute = f"{dt.minute:02d}"
        ampm = "AM" if dt.hour < 12 else "PM"
        return f"{dt.strftime('%b')} {dt.day}, {hour}:{minute} {ampm} ET"
    except Exception:
        return ""


def _to_eastern(now_dt: datetime | None) -> datetime:
    if now_dt is None:
        return datetime.now(timezone.utc).astimezone(EASTERN_TZ)
    if now_dt.tzinfo is None:
        return now_dt.replace(tzinfo=EASTERN_TZ)
    return now_dt.astimezone(EASTERN_TZ)


def is_pre_market_fresh(
    pre_price: float | None,
    pre_time: int | float | None,
    reg_time: int | float | None = None,
    now_dt: datetime | None = None,
) -> bool:
    """Validate that pre-market quote is fresh and belongs to today's active session."""
    if not _is_finite_positive(pre_price) or not _is_finite_positive(pre_time):
        return False
    try:
        now_et = _to_eastern(now_dt)
        if now_et.weekday() >= 5:
            return False

        pre_dt = datetime.fromtimestamp(float(pre_time), tz=timezone.utc).astimezone(EASTERN_TZ)  # type: ignore[arg-type]
        if pre_dt.date() != now_et.date():
            return False

        pre_tod = (pre_dt.hour, pre_dt.minute)
        if not ((4, 0) <= pre_tod < (9, 30)):
            return False

        if pre_dt > now_et + timedelta(minutes=5):
            return False

        if _is_finite_positive(reg_time):
            reg_dt = datetime.fromtimestamp(float(reg_time), tz=timezone.utc).astimezone(EASTERN_TZ)  # type: ignore[arg-type]
            if reg_dt.date() == now_et.date() and (reg_dt.hour, reg_dt.minute) >= (9, 30):
                return False

        return True
    except Exception:
        return False


def is_post_market_fresh(
    post_price: float | None,
    post_time: int | float | None,
    reg_time: int | float | None = None,
    now_dt: datetime | None = None,
) -> bool:
    """Validate that after-hours quote is fresh and belongs to today's active session."""
    if not _is_finite_positive(post_price) or not _is_finite_positive(post_time):
        return False
    try:
        now_et = _to_eastern(now_dt)
        if now_et.weekday() >= 5:
            return False

        post_dt = datetime.fromtimestamp(float(post_time), tz=timezone.utc).astimezone(EASTERN_TZ)  # type: ignore[arg-type]
        if post_dt.date() != now_et.date():
            return False

        post_tod = (post_dt.hour, post_dt.minute)
        if not ((16, 0) <= post_tod <= (20, 5)):
            return False

        if post_dt > now_et + timedelta(minutes=5):
            return False

        if _is_finite_positive(reg_time) and float(post_time) < float(reg_time):  # type: ignore[arg-type]
            return False

        return True
    except Exception:
        return False


def is_post_market_closed_valid(
    post_price: float | None,
    post_time: int | float | None,
    reg_time: int | float | None = None,
) -> bool:
    """Validate that after-hours quote from the latest session is valid during closed session."""
    if not _is_finite_positive(post_price) or not _is_finite_positive(post_time):
        return False
    try:
        post_dt = datetime.fromtimestamp(float(post_time), tz=timezone.utc).astimezone(EASTERN_TZ)  # type: ignore[arg-type]
        post_tod = (post_dt.hour, post_dt.minute)
        if not ((16, 0) <= post_tod <= (20, 15)):
            return False
        if _is_finite_positive(reg_time):
            reg_dt = datetime.fromtimestamp(float(reg_time), tz=timezone.utc).astimezone(EASTERN_TZ)  # type: ignore[arg-type]
            if post_dt.date() != reg_dt.date() or float(post_time) < float(reg_time):  # type: ignore[arg-type]
                return False
        return True
    except Exception:
        return False


def infer_market_session(
    provider_state: str | None,
    *,
    exchange_timezone: str | None = None,
    symbol: str = "",
    now_dt: datetime | None = None,
) -> str:
    """Resolve market session preferring provider state; avoid US-hours assumptions for non-US listings."""
    state = (provider_state or "").strip().upper()
    if state in ("PRE", "PREPRE"):
        return "PRE"
    if state == "REGULAR":
        return "REGULAR"
    if state in ("POST", "POSTPOST"):
        return "POST"
    if state == "CLOSED":
        return "CLOSED"

    # Only infer US Eastern schedule when symbol/exchange looks US-listed and no suffix indicates foreign exchange
    has_foreign_suffix = "." in symbol and not symbol.endswith((".US",))
    if has_foreign_suffix or (exchange_timezone and exchange_timezone not in _US_TIMEZONES):
        return "UNKNOWN"

    now_et = _to_eastern(now_dt)
    if now_et.weekday() >= 5:
        return "CLOSED"
    tod = (now_et.hour, now_et.minute)
    if tod < (4, 0):
        return "CLOSED"
    if tod < (9, 30):
        return "PRE"
    if tod < (16, 0):
        return "REGULAR"
    if tod < (20, 0):
        return "POST"
    return "CLOSED"
