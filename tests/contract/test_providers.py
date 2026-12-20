"""Cross-provider contract tests verifying YFinanceProvider & YahooHTTPProvider parity."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import pytest

from bot.providers import YFinanceProvider
from cloudflare.providers import YahooHTTPProvider
from finance_core.domain import InstrumentType, MarketSession
from finance_core.exceptions import (
    InvalidProviderResponse,
    ProviderRateLimited,
    ProviderUnavailable,
    SymbolNotFound,
)
from finance_core.providers import MarketDataProvider
from tests.conftest import FakeClock, load_json_fixture


@dataclass
class _MockHTTPResponse:
    status: int
    payload: Any
    headers: dict[str, str] | None = None

    async def text(self) -> str:
        if isinstance(self.payload, str):
            return self.payload
        return json.dumps(self.payload)


class _FakeTicker:
    def __init__(self, info: dict[str, Any], news: list[dict[str, Any]] | None = None, hist=None):
        self.info = info
        self.fast_info: dict[str, Any] = {}
        self._news = news or []
        self._hist = hist

    def get_news(self, count: int = 10):
        return self._news[:count]

    def history(self, period: str = "1mo", interval: str = "1d"):
        return self._hist


def _make_yf_from_chart_fixture(
    fixture: dict[str, Any], summary_fixture: dict[str, Any] | None = None
) -> YFinanceProvider:
    res = fixture["chart"]["result"][0]
    meta = res["meta"]
    info = dict(meta)
    if summary_fixture:
        qs = summary_fixture["quoteSummary"]["result"][0]
        info["marketCap"] = qs["price"]["marketCap"]["raw"]
        info["sector"] = qs["assetProfile"]["sector"]
        info["industry"] = qs["assetProfile"]["industry"]
        info["website"] = qs["assetProfile"]["website"]
        info["longBusinessSummary"] = qs["assetProfile"]["longBusinessSummary"]
        info["trailingPE"] = qs["summaryDetail"]["trailingPE"]["raw"]
        info["dividendYield"] = qs["summaryDetail"]["dividendYield"]["raw"]

    def ticker_factory(_sym: str):
        return _FakeTicker(info=info)

    return YFinanceProvider(ticker_factory=ticker_factory, clock=lambda: datetime(2024, 11, 6, 18, 0, tzinfo=UTC))


def _make_cf_from_chart_fixture(
    fixture: dict[str, Any], summary_fixture: dict[str, Any] | None = None
) -> YahooHTTPProvider:
    async def fake_fetch(url: str, _opts=None, **_kwargs):
        if urlsplit(str(url)).hostname == "fc.yahoo.com":
            return _MockHTTPResponse(200, "", headers={"set-cookie": "B=abc123; Path=/"})
        if "getcrumb" in url:
            return _MockHTTPResponse(200, "crumb123")
        if "quoteSummary" in url:
            return _MockHTTPResponse(200, summary_fixture or {"quoteSummary": {"result": []}})
        if "v8/finance/chart" in url:
            return _MockHTTPResponse(200, fixture)
        return _MockHTTPResponse(404, {})

    return YahooHTTPProvider(fetcher=fake_fetch, wall_clock=lambda: datetime(2024, 11, 6, 18, 0, tzinfo=UTC))


def test_both_adapters_satisfy_protocol():
    assert isinstance(YFinanceProvider(), MarketDataProvider)
    assert isinstance(YahooHTTPProvider(), MarketDataProvider)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fixture_name", "symbol", "expected_currency", "expected_price", "expected_type"),
    [
        ("equity_us_aapl.json", "AAPL", "USD", 195.5, InstrumentType.EQUITY),
        ("equity_lse_gbp.json", "AZN.L", "GBP", 112.5, InstrumentType.EQUITY),
        ("equity_tyo_jpy.json", "7203.T", "JPY", 2650.0, InstrumentType.EQUITY),
    ],
)
async def test_equities_and_minor_units_parity(
    fixture_name: str,
    symbol: str,
    expected_currency: str,
    expected_price: float,
    expected_type: InstrumentType,
):
    fixture = load_json_fixture("yahoo", fixture_name)
    yf_prov = _make_yf_from_chart_fixture(fixture)
    cf_prov = _make_cf_from_chart_fixture(fixture)

    q_yf = await yf_prov.get_quote(symbol)
    q_cf = await cf_prov.get_quote(symbol)

    assert q_yf.instrument.currency == expected_currency == q_cf.instrument.currency
    assert q_yf.instrument.instrument_type == expected_type == q_cf.instrument.instrument_type
    assert q_yf.price == pytest.approx(expected_price)
    assert q_cf.price == pytest.approx(expected_price)
    assert q_yf.previous_close == pytest.approx(q_cf.previous_close)


@pytest.mark.asyncio
async def test_crypto_and_index_parity():
    crypto_fix = load_json_fixture("yahoo", "crypto.json")
    for key, sym, curr in (("btc_usd", "BTC-USD", "USD"), ("eth_eur", "ETH-EUR", "EUR")):
        yf_q = await _make_yf_from_chart_fixture(crypto_fix[key]).get_quote(sym, is_crypto=True)
        cf_q = await _make_cf_from_chart_fixture(crypto_fix[key]).get_quote(sym, is_crypto=True)
        assert yf_q.instrument.instrument_type == InstrumentType.CRYPTO == cf_q.instrument.instrument_type
        assert yf_q.session == MarketSession.CONTINUOUS == cf_q.session
        assert yf_q.instrument.currency == curr == cf_q.instrument.currency

    mkt_fix = load_json_fixture("yahoo", "markets_and_search.json")
    yf_idx = await _make_yf_from_chart_fixture(mkt_fix["sp500"]).get_quote("^GSPC")
    cf_idx = await _make_cf_from_chart_fixture(mkt_fix["sp500"]).get_quote("^GSPC")
    assert yf_idx.instrument.instrument_type == InstrumentType.INDEX == cf_idx.instrument.instrument_type
    assert yf_idx.price == pytest.approx(5920.25) == pytest.approx(cf_idx.price)


@pytest.mark.asyncio
async def test_company_profile_and_crumb_caching():
    aapl = load_json_fixture("yahoo", "equity_us_aapl.json")
    yf_prof = await _make_yf_from_chart_fixture(aapl, aapl).get_company_profile("AAPL")

    calls: list[str] = []
    clock = FakeClock()

    async def counting_fetch(url: str, _opts=None, **_kwargs):
        calls.append(url)
        if urlsplit(str(url)).hostname == "fc.yahoo.com":
            return _MockHTTPResponse(200, "", headers={"set-cookie": "B=xyz; Path=/"})
        if "getcrumb" in url:
            return _MockHTTPResponse(200, "crumb_xyz")
        return _MockHTTPResponse(200, aapl)

    cf_prov = YahooHTTPProvider(fetcher=counting_fetch, monotonic_clock=clock.monotonic)
    cf_prof1 = await cf_prov.get_company_profile("AAPL")
    cf_prof2 = await cf_prov.get_company_profile("AAPL")

    assert yf_prof.sector == cf_prof1.sector == "Technology"
    assert yf_prof.market_cap == cf_prof1.market_cap == 3_000_000_000_000
    assert yf_prof.website == cf_prof1.website == "https://www.apple.com"
    assert cf_prof1 == cf_prof2
    # Second call served entirely from cache (3 calls total for first, 0 for second)
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_search_and_news_filtering_parity():
    mkt_fix = load_json_fixture("yahoo", "markets_and_search.json")["search"]

    class _FakeSearch:
        def __init__(self, *_a, **_kw):
            self.quotes = mkt_fix["quotes"]

    yf_prov = YFinanceProvider(
        ticker_factory=lambda _s: _FakeTicker(info={}, news=mkt_fix["news"]),
        search_factory=_FakeSearch,
    )

    async def cf_fetch(url: str, _opts=None, **_kwargs):
        return _MockHTTPResponse(200, mkt_fix)

    cf_prov = YahooHTTPProvider(fetcher=cf_fetch)

    yf_search = await yf_prov.search("Apple")
    cf_search = await cf_prov.search("Apple")
    assert [r.symbol for r in yf_search] == [r.symbol for r in cf_search] == ["AAPL", "APLE"]

    yf_news = await yf_prov.get_news("AAPL")
    cf_news = await cf_prov.get_news("AAPL")
    assert yf_news[0].url == cf_news[0].url == "https://finance.yahoo.com/news/apple-123.html"
    # Unsafe javascript: URL sanitized to None on both runtimes
    assert yf_news[1].url is None and cf_news[1].url is None


@pytest.mark.asyncio
async def test_provider_error_classification_and_nan_handling():
    nan_info = {"regularMarketPrice": math.nan, "shortName": "Broken"}
    yf_nan = YFinanceProvider(ticker_factory=lambda _s: _FakeTicker(info=nan_info))
    with pytest.raises(SymbolNotFound):
        await yf_nan.get_quote("BROKEN")

    async def fetch_429(_url, _opts=None, **_kwargs):
        return _MockHTTPResponse(429, {}, headers={"retry-after": "12"})

    async def fetch_503(_url, _opts=None, **_kwargs):
        return _MockHTTPResponse(503, {})

    async def fetch_bad_json(_url, _opts=None, **_kwargs):
        return _MockHTTPResponse(200, "not-json")

    with pytest.raises(ProviderRateLimited) as rl:
        await YahooHTTPProvider(fetcher=fetch_429).get_quote("AAPL")
    assert rl.value.retry_after == 12.0

    with pytest.raises(ProviderUnavailable):
        await YahooHTTPProvider(fetcher=fetch_503).get_quote("AAPL")

    with pytest.raises(InvalidProviderResponse):
        await YahooHTTPProvider(fetcher=fetch_bad_json).get_quote("AAPL")
