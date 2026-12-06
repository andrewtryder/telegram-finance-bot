"""Quote, compare, and indices application services."""

from __future__ import annotations

import asyncio
import html
from dataclasses import replace

from finance_core.domain.models import Quote
from finance_core.domain.symbols import FUTURES_MAPPING, INDEX_MAPPING
from finance_core.exceptions import SymbolNotFound
from finance_core.infrastructure.cache import AsyncTTLCache
from finance_core.presentation.templates import render_compare, render_indices, render_quote
from finance_core.providers.base import QuoteProvider


def _mark_stale_quote(quote: Quote, exc: BaseException) -> Quote:
    return replace(quote, stale_on_error=True, stale_reason=type(exc).__name__)


class QuoteService:
    def __init__(
        self, provider: QuoteProvider, *, cache: AsyncTTLCache | None = None, quote_ttl: float | None = None
    ) -> None:
        self._provider = provider
        self._cache = cache or AsyncTTLCache(maxsize=200, default_ttl=quote_ttl if quote_ttl is not None else 45.0)
        self._quote_ttl = quote_ttl

    async def _get_quote_cached(self, symbol: str, *, display_symbol: str, is_crypto: bool) -> Quote:
        key = f"quote:{symbol.upper()}:{display_symbol.upper()}:{int(is_crypto)}"
        return await self._cache.get_or_load(
            key,
            lambda: self._provider.get_quote(symbol, display_symbol=display_symbol, is_crypto=is_crypto),
            ttl=self._quote_ttl,
            stale_transform=_mark_stale_quote,
        )

    async def get_quote_text(
        self,
        symbol: str,
        *,
        display_symbol: str | None = None,
        is_crypto: bool = False,
    ) -> str:
        disp = (display_symbol or symbol).upper()
        try:
            quote = await self._get_quote_cached(symbol, display_symbol=disp, is_crypto=is_crypto)
        except SymbolNotFound:
            return f"Could not find data for <b>{html.escape(disp)}</b>."
        return render_quote(quote)

    async def get_indices_text(self) -> str:
        async def _safe_quote(sym: str) -> Quote | None:
            try:
                return await self._get_quote_cached(sym, display_symbol=sym, is_crypto=False)
            except Exception:
                return None

        cash_syms = list(INDEX_MAPPING.keys())
        fut_syms = list(FUTURES_MAPPING.keys())
        all_results = await asyncio.gather(*[_safe_quote(s) for s in cash_syms + fut_syms])
        cash_pairs = [(INDEX_MAPPING[s], q) for s, q in zip(cash_syms, all_results[: len(cash_syms)], strict=True)]
        fut_pairs = [(FUTURES_MAPPING[s], q) for s, q in zip(fut_syms, all_results[len(cash_syms) :], strict=True)]
        return render_indices(cash_pairs, fut_pairs)

    async def get_compare_text(self, resolved: list[tuple[str, str, bool]]) -> str:
        async def _safe_quote(yf_sym: str, disp: str, is_crypto: bool) -> Quote | None:
            try:
                return await self._get_quote_cached(yf_sym, display_symbol=disp, is_crypto=is_crypto)
            except Exception:
                return None

        results = await asyncio.gather(*[_safe_quote(yf, disp, cr) for yf, disp, cr in resolved])
        return render_compare([(disp, q) for (_yf, disp, _cr), q in zip(resolved, results, strict=True)])
