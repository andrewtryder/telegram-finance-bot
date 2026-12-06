"""Characterization tests locking down all supported & retired commands across PTB and Cloudflare."""

from __future__ import annotations

import importlib
from unittest.mock import AsyncMock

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
    cf_webhook.QUOTE_CACHE.clear()
    cf_webhook.DATA_CACHE.clear()
    yield
    USER_COOLDOWNS.clear()
    QUOTE_CACHE.clear()
    SEARCH_CACHE.clear()
    cf_webhook.UPDATE_DEDUPLICATOR.clear()
    cf_webhook.RATE_LIMITER.clear()
    cf_webhook.QUOTE_CACHE.clear()
    cf_webhook.DATA_CACHE.clear()


@pytest.mark.asyncio
async def test_ptb_all_supported_and_retired_commands_characterization(monkeypatch):
    sample_info = {
        "shortName": "Apple Inc.",
        "regularMarketPrice": 195.5,
        "previousClose": 192.0,
        "dayHigh": 196.8,
        "dayLow": 193.1,
        "fiftyTwoWeekHigh": 210.0,
        "fiftyTwoWeekLow": 155.0,
        "regularMarketVolume": 45200000,
        "marketCap": 3000000000000,
        "currency": "USD",
        "exchange": "NMS",
        "sector": "Technology",
        "industry": "Consumer Electronics",
        "trailingPE": 31.25,
        "dividendYield": 0.0052,
        "longBusinessSummary": "Apple designs hardware and software.",
        "website": "https://www.apple.com",
    }

    stocks_mod = importlib.import_module("bot.commands.stocks")
    compare_mod = importlib.import_module("bot.commands.compare")
    indices_mod = importlib.import_module("bot.commands.indices")
    search_mod = importlib.import_module("bot.commands.search")
    chart_mod = importlib.import_module("bot.commands.chart")

    monkeypatch.setattr("bot.services._get_yfinance_info", AsyncMock(return_value=sample_info))
    monkeypatch.setattr(stocks_mod, "_get_yfinance_info", AsyncMock(return_value=sample_info))
    monkeypatch.setattr(compare_mod, "_get_yfinance_info", AsyncMock(return_value=sample_info))
    monkeypatch.setattr(indices_mod, "_get_yfinance_info", AsyncMock(return_value=sample_info))
    monkeypatch.setattr(
        stocks_mod,
        "_get_yfinance_news",
        AsyncMock(return_value=[{"title": "Apple News", "link": "https://example.com/news"}]),
    )
    monkeypatch.setattr(
        search_mod,
        "search_symbols",
        AsyncMock(return_value=[{"symbol": "AAPL", "shortname": "Apple Inc.", "quoteType": "EQUITY"}]),
    )
    monkeypatch.setattr(chart_mod, "get_history_chart_png", AsyncMock(return_value=b"\x89PNG\r\n\x1a\nfake"))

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
        await cmd_fn(update, ctx)
        update.effective_message.reply_text.assert_awaited_once()
        assert expect_substr in update.effective_message.reply_text.await_args.args[0]

    USER_COOLDOWNS.clear()
    update, ctx = make_telegram_update("/chart AAPL")
    await chart(update, ctx)
    update.effective_message.reply_photo.assert_awaited_once()


@pytest.mark.asyncio
async def test_cloudflare_all_commands_characterization(monkeypatch):
    env = make_cf_env(ADMIN_USER_IDS="777")
    msg = {"chat": {"id": 123, "type": "private"}, "from": {"id": 777}}

    async def fake_data_request(path, _params, ttl=45):
        if "search" in path:
            return {
                "quotes": [{"symbol": "AAPL", "shortname": "Apple Inc.", "quoteType": "EQUITY"}],
                "news": [{"title": "Apple News", "link": "https://example.com/n"}],
            }
        return {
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
        }

    monkeypatch.setattr("cloudflare.webhook.data_request", fake_data_request)
    monkeypatch.setattr(
        "cloudflare.webhook.company_summary",
        AsyncMock(
            return_value={
                "price": {"shortName": "Apple Inc.", "currency": "USD", "marketCap": {"raw": 3000000000000}},
                "assetProfile": {"sector": "Technology", "industry": "Hardware"},
                "summaryDetail": {"trailingPE": {"raw": 30.0}},
            }
        ),
    )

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
        ("admin", ["stats"], "Admin Stats"),
        ("alert", [], "retired"),
        ("watchlist", [], "retired"),
    ]:
        out = await cf_webhook.reply_for(cmd, args, msg, env)
        assert expected in out

    chart_out = await cf_webhook.reply_for("chart", ["AAPL"], msg, env)
    assert isinstance(chart_out, dict)
    assert chart_out["image"].startswith(b"\x89PNG")
