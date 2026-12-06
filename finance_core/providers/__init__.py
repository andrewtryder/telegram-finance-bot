"""Provider protocol interfaces for market data adapters."""

from .base import (
    CompanyProvider,
    HistoryProvider,
    MarketDataProvider,
    NewsProvider,
    QuoteProvider,
    SearchProvider,
)

__all__ = [
    "CompanyProvider",
    "HistoryProvider",
    "MarketDataProvider",
    "NewsProvider",
    "QuoteProvider",
    "SearchProvider",
]
