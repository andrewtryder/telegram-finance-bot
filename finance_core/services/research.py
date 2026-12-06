"""Search, company profile, market cap, and news application services."""

from __future__ import annotations

import html

from finance_core.exceptions import SymbolNotFound
from finance_core.infrastructure.cache import AsyncTTLCache
from finance_core.presentation.templates import (
    render_company_info,
    render_market_cap,
    render_news,
    render_search,
)
from finance_core.providers.base import MarketDataProvider

_RELEVANT_SEARCH_TYPES = frozenset(
    {"EQUITY", "ETF", "CRYPTOCURRENCY", "INDEX", "MUTUALFUND", "MUTUAL FUND", "CURRENCY"}
)


class ResearchService:
    def __init__(self, provider: MarketDataProvider, *, cache: AsyncTTLCache | None = None) -> None:
        self._provider = provider
        self._cache = cache or AsyncTTLCache(maxsize=200, default_ttl=300.0)

    async def search_text(self, query: str) -> str:
        key = f"search:{query.strip().lower()}"
        raw = await self._cache.get_or_load(key, lambda: self._provider.search(query, max_results=8), ttl=300.0)
        filtered = [r for r in raw if (r.quote_type or "").upper() in _RELEVANT_SEARCH_TYPES or r.quote_type is None][
            :5
        ]
        return render_search(query, filtered)

    async def company_info_text(self, symbol: str) -> str:
        try:
            key = f"company:{symbol.strip().upper()}"
            profile = await self._cache.get_or_load(key, lambda: self._provider.get_company_profile(symbol), ttl=300.0)
        except SymbolNotFound:
            return f"Could not find company info for {html.escape(symbol)}."
        return render_company_info(profile)

    async def market_cap_text(self, symbol: str) -> str:
        try:
            key = f"company:{symbol.strip().upper()}"
            profile = await self._cache.get_or_load(key, lambda: self._provider.get_company_profile(symbol), ttl=300.0)
        except SymbolNotFound:
            return f"Could not find company info for {html.escape(symbol)}."
        return render_market_cap(profile)

    async def news_text(self, symbol: str) -> str:
        try:
            key = f"news:{symbol.strip().upper()}"
            articles = await self._cache.get_or_load(key, lambda: self._provider.get_news(symbol, count=5), ttl=300.0)
        except SymbolNotFound:
            articles = []
        return render_news(symbol, articles)
