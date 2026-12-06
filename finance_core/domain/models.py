"""Typed, immutable domain models replacing raw provider dictionaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class InstrumentType(str, Enum):
    EQUITY = "EQUITY"
    ETF = "ETF"
    CRYPTO = "CRYPTO"
    INDEX = "INDEX"
    FUTURE = "FUTURE"
    MUTUALFUND = "MUTUALFUND"
    CURRENCY = "CURRENCY"
    UNKNOWN = "UNKNOWN"


class MarketSession(str, Enum):
    PRE = "PRE"
    REGULAR = "REGULAR"
    POST = "POST"
    CLOSED = "CLOSED"
    CONTINUOUS = "CONTINUOUS"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Instrument:
    """Normalized market instrument identity."""

    symbol: str
    display_symbol: str
    name: str
    instrument_type: InstrumentType = InstrumentType.UNKNOWN
    exchange: str | None = None
    exchange_timezone: str | None = None
    currency: str | None = None


@dataclass(frozen=True)
class Quote:
    """Normalized market quote snapshot with explicit optional fields."""

    instrument: Instrument
    price: float
    previous_close: float | None = None
    open_price: float | None = None
    day_low: float | None = None
    day_high: float | None = None
    week52_low: float | None = None
    week52_high: float | None = None
    volume: float | None = None
    avg_volume: float | None = None
    market_cap: float | None = None
    market_time: int | None = None
    session: MarketSession = MarketSession.UNKNOWN
    pre_price: float | None = None
    pre_change: float | None = None
    pre_change_pct: float | None = None
    pre_time: int | None = None
    post_price: float | None = None
    post_change: float | None = None
    post_change_pct: float | None = None
    post_time: int | None = None
    stale_on_error: bool = False
    stale_reason: str | None = None


@dataclass(frozen=True)
class CompanyProfile:
    """Normalized company metadata and valuation snapshot."""

    symbol: str
    name: str
    currency: str | None = None
    sector: str | None = None
    industry: str | None = None
    market_cap: float | None = None
    pe_ratio: float | None = None
    dividend_yield: float | None = None
    week52_low: float | None = None
    week52_high: float | None = None
    website: str | None = None
    summary: str | None = None


@dataclass(frozen=True)
class NewsArticle:
    """Normalized news headline for a symbol."""

    title: str
    url: str | None = None


@dataclass(frozen=True)
class SearchResult:
    """Normalized symbol search match."""

    symbol: str
    name: str
    exchange: str | None = None
    quote_type: str | None = None


@dataclass(frozen=True)
class HistoryPoint:
    """Single aligned historical price observation."""

    timestamp: int
    close: float | None


@dataclass(frozen=True)
class HistoricalPrices:
    """Aligned historical closing-price series."""

    symbol: str
    period: str
    points: tuple[HistoryPoint, ...] = ()


@dataclass(frozen=True)
class CommandRequest:
    """Transport-agnostic normalized command request."""

    command: str
    args: tuple[str, ...] = ()
    chat_id: int | None = None
    user_id: int | None = None
    chat_type: str | None = None
    user_first_name: str = "there"
    raw_mention: str | None = None


@dataclass(frozen=True)
class CommandResponse:
    """Transport-agnostic structured response (HTML text or PNG image + caption)."""

    text: str | None = None
    image_png: bytes | None = None
    caption: str | None = None
    parse_mode: str = "HTML"
    disable_web_page_preview: bool = False
    remove_reply_keyboard: bool = False
    metadata: dict[str, str] = field(default_factory=dict)
