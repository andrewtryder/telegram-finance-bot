"""Cross-runtime parity contract tests (PTB vs Cloudflare) with identical provider data."""

from __future__ import annotations

import pytest

from bot import config
from bot.commands import (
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
from bot.utils import USER_COOLDOWNS
from cloudflare import webhook as cf_webhook
from finance_core.domain import CompanyProfile, InstrumentType, MarketSession, NewsArticle, SearchResult
from tests.conftest import (
    FakeMarketDataProvider,
    make_cf_env,
    make_sample_history,
    make_sample_quote,
    make_telegram_update,
)


@pytest.mark.asyncio
async def test_ptb_and_cloudflare_produce_identical_outputs(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_MODE", "public")
    monkeypatch.setattr(config, "ACCESS_CONFIG_ERROR", None)
    config.ALLOWED_CHAT_IDS.clear()
    USER_COOLDOWNS.clear()
    cf_webhook.UPDATE_DEDUPLICATOR.clear()
    cf_webhook.RATE_LIMITER.clear()
    cf_webhook.CACHE.clear()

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

    monkeypatch.setattr("cloudflare.webhook.PROVIDER", provider)
    env = make_cf_env()
    cf_msg = {"chat": {"id": 12345, "type": "private"}, "from": {"id": 67890, "first_name": "Alex"}}

    cases = [
        (start, "start", [], "/start"),
        (start, "help", ["stock"], "/help stock"),
        (stock, "stock", ["AAPL"], "/stock AAPL"),
        (crypto, "crypto", ["BTC"], "/crypto BTC"),
        (indices, "indices", [], "/indices"),
        (indices, "indicies", [], "/indicies"),
        (compare, "compare", ["AAPL", "MSFT"], "/compare AAPL MSFT"),
        (search, "search", ["Apple"], "/search Apple"),
        (stockinfo, "stockinfo", ["AAPL"], "/stockinfo AAPL"),
        (marketcap, "marketcap", ["AAPL"], "/marketcap AAPL"),
        (stocknews, "stocknews", ["AAPL"], "/stocknews AAPL"),
        (retired_command, "alert", [], "/alert"),
        (retired_command, "watchlist", [], "/watchlist"),
    ]

    for ptb_fn, cf_cmd, cf_args, text in cases:
        USER_COOLDOWNS.clear()
        update, ctx = make_telegram_update(text)
        ctx.bot_data = {"provider": provider}
        await ptb_fn(update, ctx)
        ptb_out = update.effective_message.reply_text.await_args.args[0]
        cf_out = await cf_webhook.reply_for(cf_cmd, cf_args, cf_msg, env)
        assert ptb_out == cf_out, f"Mismatch on {text}"

    USER_COOLDOWNS.clear()
    update, ctx = make_telegram_update("/chart AAPL")
    ctx.bot_data = {"provider": provider}
    await chart(update, ctx)
    ptb_img = update.effective_message.reply_photo.await_args.kwargs["photo"]
    ptb_cap = update.effective_message.reply_photo.await_args.kwargs["caption"]
    cf_chart = await cf_webhook.reply_for("chart", ["AAPL"], cf_msg, env)
    assert ptb_img == cf_chart["image"]
    assert ptb_cap == cf_chart["caption"]
