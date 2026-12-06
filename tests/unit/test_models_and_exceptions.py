"""Unit tests for typed domain models, provider protocols, and exception hierarchy."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from finance_core.domain import (
    CommandRequest,
    CommandResponse,
    CompanyProfile,
    HistoricalPrices,
    HistoryPoint,
    Instrument,
    InstrumentType,
    MarketSession,
    NewsArticle,
    Quote,
    SearchResult,
)
from finance_core.exceptions import (
    InvalidProviderResponse,
    ProviderError,
    ProviderRateLimited,
    ProviderUnavailable,
    SymbolNotFound,
)
from finance_core.providers import MarketDataProvider


def test_domain_models_are_immutable_and_explicit():
    inst = Instrument(symbol="AAPL", display_symbol="AAPL", name="Apple Inc.", instrument_type=InstrumentType.EQUITY)
    quote = Quote(instrument=inst, price=195.5, session=MarketSession.REGULAR)
    assert quote.previous_close is None
    assert quote.stale_on_error is False
    with pytest.raises(FrozenInstanceError):
        quote.price = 200.0  # type: ignore[misc]

    prof = CompanyProfile(symbol="AAPL", name="Apple Inc.")
    assert prof.market_cap is None
    hist = HistoricalPrices(symbol="AAPL", period="1mo", points=(HistoryPoint(timestamp=1, close=195.5),))
    assert len(hist.points) == 1
    assert NewsArticle(title="Headline").url is None
    assert SearchResult(symbol="AAPL", name="Apple").exchange is None
    req = CommandRequest(command="stock", args=("AAPL",))
    resp = CommandResponse(text="ok")
    assert req.command == "stock"
    assert resp.parse_mode == "HTML"


def test_provider_exception_classification():
    assert ProviderUnavailable.retryable is True
    rl = ProviderRateLimited(retry_after=5.0)
    assert rl.retryable is True
    assert rl.retry_after == 5.0
    assert isinstance(rl, ProviderError)
    assert SymbolNotFound.retryable is False
    assert InvalidProviderResponse.retryable is False


def test_provider_protocol_runtime_checkable():
    class FakeProvider:
        async def get_quote(self, symbol: str, *, display_symbol: str | None = None, is_crypto: bool = False):
            raise NotImplementedError

        async def get_history(self, symbol: str, *, period: str = "1mo"):
            raise NotImplementedError

        async def search(self, query: str, *, max_results: int = 5):
            raise NotImplementedError

        async def get_company_profile(self, symbol: str):
            raise NotImplementedError

        async def get_news(self, symbol: str, *, count: int = 5):
            raise NotImplementedError

    assert isinstance(FakeProvider(), MarketDataProvider)
