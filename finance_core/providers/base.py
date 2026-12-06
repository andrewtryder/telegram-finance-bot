"""Focused provider Protocols enabling runtime-specific adapters without coupling core services."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from finance_core.domain.models import (
    CompanyProfile,
    HistoricalPrices,
    NewsArticle,
    Quote,
    SearchResult,
)


@runtime_checkable
class QuoteProvider(Protocol):
    async def get_quote(self, symbol: str, *, display_symbol: str | None = None, is_crypto: bool = False) -> Quote: ...


@runtime_checkable
class HistoryProvider(Protocol):
    async def get_history(self, symbol: str, *, period: str = "1mo") -> HistoricalPrices: ...


@runtime_checkable
class SearchProvider(Protocol):
    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]: ...


@runtime_checkable
class CompanyProvider(Protocol):
    async def get_company_profile(self, symbol: str) -> CompanyProfile: ...


@runtime_checkable
class NewsProvider(Protocol):
    async def get_news(self, symbol: str, *, count: int = 5) -> list[NewsArticle]: ...


@runtime_checkable
class MarketDataProvider(
    QuoteProvider,
    HistoryProvider,
    SearchProvider,
    CompanyProvider,
    NewsProvider,
    Protocol,
):
    """Composite protocol implemented by YFinanceProvider and YahooHTTPProvider."""
