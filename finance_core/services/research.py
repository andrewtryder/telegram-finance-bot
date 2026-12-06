"""Search, company profile, market cap, and news application services."""

from __future__ import annotations

import html

from finance_core.exceptions import SymbolNotFound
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
    def __init__(self, provider: MarketDataProvider) -> None:
        self._provider = provider

    async def search_text(self, query: str) -> str:
        raw = await self._provider.search(query, max_results=8)
        filtered = [r for r in raw if (r.quote_type or "").upper() in _RELEVANT_SEARCH_TYPES or r.quote_type is None][
            :5
        ]
        return render_search(query, filtered)

    async def company_info_text(self, symbol: str) -> str:
        try:
            profile = await self._provider.get_company_profile(symbol)
        except SymbolNotFound:
            return f"Could not find company info for {html.escape(symbol)}."
        return render_company_info(profile)

    async def market_cap_text(self, symbol: str) -> str:
        try:
            profile = await self._provider.get_company_profile(symbol)
        except SymbolNotFound:
            return f"Could not find company info for {html.escape(symbol)}."
        return render_market_cap(profile)

    async def news_text(self, symbol: str) -> str:
        try:
            articles = await self._provider.get_news(symbol, count=5)
        except SymbolNotFound:
            articles = []
        return render_news(symbol, articles)
