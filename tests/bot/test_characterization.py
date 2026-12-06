"""Characterization tests locking down all supported & retired commands across PTB and Cloudflare."""

from __future__ import annotations

import pytest

from bot import config
from bot.commands import (
    admin,
    chart,
    compare,
    crypto,
    indices,
    marketcap,
    retired_command,
    search,
    start,
    stock,
    stockinfo,
    stocknews,
)
from bot.services import QUOTE_CACHE, SEARCH_CACHE
from bot.utils import USER_COOLDOWNS
from cloudflare import webhook as cf_webhook
from tests.conftest import make_cf_env, make_telegram_update


@pytest.fixture(autouse=True)
def reset_all_runtime_state(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_MODE", "public")
    monkeypatch.setattr(config, "ACCESS_CONFIG_ERROR", None)
    config.ALLOWED_CHAT_IDS.clear()
    config.ADMIN_USER_IDS.clear()
    USER_COOLDOWNS.clear()
    QUOTE_CACHE.clear()
    SEARCH_CACHE.clear()
    cf_webhook.UPDATE_DEDUPLICATOR.clear()
    cf_webhook.RATE_LIMITER.clear()
    cf_webhook.CACHE.clear()
    cf_webhook.PROVIDER.clear_caches()
    yield
    USER_COOLDOWNS.clear()
    QUOTE_CACHE.clear()
    SEARCH_CACHE.clear()
    cf_webhook.UPDATE_DEDUPLICATOR.clear()
    cf_webhook.RATE_LIMITER.clear()
    cf_webhook.CACHE.clear()
    cf_webhook.PROVIDER.clear_caches()


@pytest.mark.asyncio
async def test_ptb_all_supported_and_retired_commands_characterization():
    from finance_core.domain import CompanyProfile, InstrumentType, MarketSession, NewsArticle, SearchResult
    from tests.conftest import FakeMarketDataProvider, make_sample_history, make_sample_quote

    provider = FakeMarketDataProvider(
        quotes={
            "AAPL": make_sample_quote("AAPL"),
            "MSFT": make_sample_quote("MSFT", name="Microsoft Corp.", price=410.0, previous_close=405.0),
            "BTC-USD": make_sample_quote(
                "BTC-USD",
                display_symbol="BTC/USD",
                name="Bitcoin USD",
                price=89500.0,
                previous_close=88000.0,
                instrument_type=InstrumentType.CRYPTO,
                session=MarketSession.CONTINUOUS,
            ),
            "^GSPC": make_sample_quote("^GSPC", name="S&P 500", price=5920.25, instrument_type=InstrumentType.INDEX),
            "^DJI": make_sample_quote("^DJI", name="Dow Jones", price=43000.0, instrument_type=InstrumentType.INDEX),
            "^IXIC": make_sample_quote("^IXIC", name="Nasdaq", price=18500.0, instrument_type=InstrumentType.INDEX),
            "ES=F": make_sample_quote("ES=F", name="S&P Futures", price=5940.0, instrument_type=InstrumentType.FUTURE),
        },
        histories={"AAPL": make_sample_history("AAPL")},
        profiles={
            "AAPL": CompanyProfile(
                symbol="AAPL",
                name="Apple Inc.",
                currency="USD",
                sector="Technology",
                industry="Consumer Electronics",
                market_cap=3_000_000_000_000,
                pe_ratio=31.25,
                dividend_yield=0.0052,
                website="https://www.apple.com",
                summary="Apple designs hardware and software.",
            )
        },
        news={"AAPL": [NewsArticle(title="Apple News", url="https://example.com/news")]},
        search_results=[SearchResult(symbol="AAPL", name="Apple Inc.", exchange="NASDAQ", quote_type="EQUITY")],
    )

    config.ADMIN_USER_IDS.add(67890)

    for cmd_fn, text, expect_substr in [
        (start, "/start", "Financial Market Bot"),
        (start, "/help stock", "/stock"),
        (stock, "/stock AAPL", "Apple Inc."),
        (stockinfo, "/stockinfo AAPL", "Technology"),
        (stocknews, "/stocknews AAPL", "Apple News"),
        (marketcap, "/marketcap AAPL", "Market Cap:"),
        (crypto, "/crypto BTC", "BTC/USD"),
        (indices, "/indices", "Major Market Indices"),
        (search, "/search Apple", "AAPL"),
        (compare, "/compare AAPL MSFT", "Compare"),
        (admin, "/admin stats", "Admin stats"),
        (retired_command, "/alert", "retired"),
        (retired_command, "/watchlist", "retired"),
    ]:
        USER_COOLDOWNS.clear()
        update, ctx = make_telegram_update(text)
        ctx.bot_data = {"provider": provider}
        await cmd_fn(update, ctx)
        update.effective_message.reply_text.assert_awaited_once()
        assert expect_substr in update.effective_message.reply_text.await_args.args[0]

    USER_COOLDOWNS.clear()
    update, ctx = make_telegram_update("/chart AAPL")
    ctx.bot_data = {"provider": provider}
    await chart(update, ctx)
    update.effective_message.reply_photo.assert_awaited_once()


@pytest.mark.asyncio
async def test_cloudflare_all_commands_characterization(monkeypatch):
    env = make_cf_env(ADMIN_USER_IDS="777")
    msg = {"chat": {"id": 123, "type": "private"}, "from": {"id": 777}}

    import json

    class _MockCFResp:
        def __init__(self, status, payload, headers=None):
            self.status = status
            self._payload = payload
            self.headers = headers or {}

        async def text(self):
            return self._payload if isinstance(self._payload, str) else json.dumps(self._payload)

    async def fake_cf_fetch(url, **_opts):
        if "fc.yahoo.com" in url:
            return _MockCFResp(200, "", {"set-cookie": "B=abc; Path=/"})
        if "getcrumb" in url:
            return _MockCFResp(200, "crumb123")
        if "quoteSummary" in url:
            return _MockCFResp(
                200,
                {
                    "quoteSummary": {
                        "result": [
                            {
                                "price": {
                                    "shortName": "Apple Inc.",
                                    "currency": "USD",
                                    "marketCap": {"raw": 3000000000000},
                                },
                                "assetProfile": {"sector": "Technology", "industry": "Hardware"},
                                "summaryDetail": {"trailingPE": {"raw": 30.0}},
                            }
                        ]
                    }
                },
            )
        if "v1/finance/search" in url:
            return _MockCFResp(
                200,
                {
                    "quotes": [{"symbol": "AAPL", "shortname": "Apple Inc.", "quoteType": "EQUITY"}],
                    "news": [{"title": "Apple News", "link": "https://example.com/n"}],
                },
            )
        return _MockCFResp(
            200,
            {
                "chart": {
                    "result": [
                        {
                            "meta": {
                                "currency": "USD",
                                "shortName": "Apple Inc.",
                                "regularMarketPrice": 195.5,
                                "previousClose": 192.0,
                            },
                            "timestamp": [1730903400, 1730907000],
                            "indicators": {"quote": [{"open": [193.0, 194.0], "close": [194.0, 195.5]}]},
                        }
                    ]
                }
            },
        )

    monkeypatch.setattr("cloudflare.webhook.cf_fetch", fake_cf_fetch)

    for cmd, args, expected in [
        ("start", [], "Financial Market Bot"),
        ("help", ["stock"], "/stock"),
        ("stock", ["AAPL"], "Apple Inc."),
        ("stockinfo", ["AAPL"], "Technology"),
        ("stocknews", ["AAPL"], "Apple News"),
        ("marketcap", ["AAPL"], "Market Cap:"),
        ("crypto", ["BTC"], "BTC/USD"),
        ("indices", [], "Major Market Indices"),
        ("indicies", [], "Major Market Indices"),
        ("search", ["Apple"], "AAPL"),
        ("compare", ["AAPL", "MSFT"], "Compare"),
        ("admin", ["stats"], "Admin stats"),
        ("alert", [], "retired"),
        ("watchlist", [], "retired"),
    ]:
        out = await cf_webhook.reply_for(cmd, args, msg, env)
        assert expected in out

    chart_out = await cf_webhook.reply_for("chart", ["AAPL"], msg, env)
    assert isinstance(chart_out, dict)
    assert chart_out["image"].startswith(b"\x89PNG")
