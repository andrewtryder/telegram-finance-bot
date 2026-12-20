"""Unit tests for the stateless Python Cloudflare Worker."""

import datetime
import json
import zoneinfo
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import pytest

from cloudflare.providers import YahooHTTPProvider
from cloudflare.webhook import (
    CACHE,
    PROVIDER,
    RATE_LIMITER,
    UPDATE_DEDUPLICATOR,
    handle_request,
    reply_for,
    same_secret,
    sanitize_url,
    timed_fetch,
    validate_webhook_config,
)
from finance_core.domain import MarketSession, resolve_market_symbol
from finance_core.presentation import format_compact_number, format_currency_price
from finance_core.presentation.formatting import format_decimal_number
from finance_core.presentation.templates import render_quote


class MockRequest:
    def __init__(self, method="POST", url="https://example.com/webhook", headers=None, body=None):
        self.method = method
        self.url = url
        self.headers = headers or {}
        self.body = body or ""

    async def text(self):
        return self.body


@pytest.fixture(autouse=True)
def clean_recent_updates():
    UPDATE_DEDUPLICATOR.clear()
    RATE_LIMITER.clear()
    CACHE.clear()
    PROVIDER.clear_caches()
    yield
    UPDATE_DEDUPLICATOR.clear()
    RATE_LIMITER.clear()
    CACHE.clear()
    PROVIDER.clear_caches()


def test_market_symbol():
    assert resolve_market_symbol("aapl")[0] == "AAPL"
    assert resolve_market_symbol("btc")[0] == "BTC-USD"
    assert resolve_market_symbol("eth/usd")[0] == "ETH-USD"
    assert resolve_market_symbol("BTC/USD")[0] == "BTC-USD"
    assert resolve_market_symbol("invalid$$$") is None


def test_format_number():
    assert format_decimal_number(123.456) == "123.46"
    assert format_decimal_number(0.123456, sub_dollar_precision=True) == "0.1235"
    assert format_decimal_number(10.5, sub_dollar_precision=True) == "10.50"


def test_format_price():
    assert format_currency_price(150.25, "USD", sub_dollar_precision=False) == "$150.25"
    assert format_currency_price(0.005, "USD", is_crypto=True) == "$0.0050"
    assert format_currency_price(100.0, "EUR", sub_dollar_precision=False) == "EUR 100.00"
    assert format_currency_price(None, "USD") is None


def test_compact_number():
    assert format_compact_number(1500000000000) == "1.50T"
    assert format_compact_number(2500000000) == "2.50B"
    assert format_compact_number(3500000) == "3.50M"
    assert format_compact_number(4500) == "4.50K"
    assert format_compact_number(42) == "42.00"
    assert format_compact_number(None) is None


def test_same_secret():
    assert same_secret("correct_secret", "correct_secret") is True
    assert same_secret("wrong_secret", "correct_secret") is False


def test_validate_webhook_config():
    valid_env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11",
        "TELEGRAM_WEBHOOK_SECRET": "my_super_secret_token_123",
    }
    validate_webhook_config(valid_env)

    # Invalid BOT_MODE
    with pytest.raises(ValueError, match="BOT_MODE must be webhook"):
        validate_webhook_config({**valid_env, "BOT_MODE": "polling"})

    # Missing token
    with pytest.raises(ValueError, match="Telegram token and valid webhook secret are required"):
        validate_webhook_config({**valid_env, "TELEGRAM_BOT_TOKEN": ""})

    # Invalid secret
    with pytest.raises(ValueError, match="Telegram token and valid webhook secret are required"):
        validate_webhook_config({**valid_env, "TELEGRAM_WEBHOOK_SECRET": "invalid secret with spaces!"})


@pytest.mark.asyncio
async def test_format_quote_pre_market():
    tz = zoneinfo.ZoneInfo("America/New_York")
    ref_now = datetime.datetime(2026, 11, 10, 8, 30, tzinfo=tz)
    pre_time = int(datetime.datetime(2026, 11, 10, 8, 15, tzinfo=tz).timestamp())
    reg_time = int(datetime.datetime(2026, 11, 9, 16, 0, tzinfo=tz).timestamp())
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "currency": "USD",
                        "shortName": "Apple Inc.",
                        "marketState": "PRE",
                        "regularMarketPrice": 250.0,
                        "previousClose": 248.5,
                        "preMarketPrice": 252.15,
                        "regularMarketTime": reg_time,
                        "preMarketTime": pre_time,
                    }
                }
            ]
        }
    }

    class _Resp:
        status = 200

        async def text(self):
            return json.dumps(payload)

    async def _fetch(*_a, **_kw):
        return _Resp()

    q = await YahooHTTPProvider(fetcher=_fetch, wall_clock=lambda: ref_now).get_quote("AAPL")
    text = render_quote(q)
    assert "Apple Inc. (AAPL)" in text
    assert "Regular Price:</b> $250.00" in text
    assert "Previous Close:</b> $248.50" in text
    assert "🌅 <b>Pre-Market:</b> $252.15" in text
    assert "+$3.65" in text
    assert "(+1.47%)" in text
    assert "Session:</b> Pre-market" in text
    assert "Nov 10, 8:15 AM ET" in text


@pytest.mark.asyncio
async def test_format_quote_after_hours():
    tz = zoneinfo.ZoneInfo("America/New_York")
    ref_now = datetime.datetime(2026, 11, 10, 17, 30, tzinfo=tz)
    reg_time = int(datetime.datetime(2026, 11, 10, 16, 0, tzinfo=tz).timestamp())
    post_time = int(datetime.datetime(2026, 11, 10, 17, 15, tzinfo=tz).timestamp())
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "currency": "USD",
                        "shortName": "Apple Inc.",
                        "marketState": "POST",
                        "regularMarketPrice": 250.0,
                        "previousClose": 248.5,
                        "postMarketPrice": 251.25,
                        "regularMarketTime": reg_time,
                        "postMarketTime": post_time,
                    }
                }
            ]
        }
    }

    class _Resp:
        status = 200

        async def text(self):
            return json.dumps(payload)

    async def _fetch(*_a, **_kw):
        return _Resp()

    q = await YahooHTTPProvider(fetcher=_fetch, wall_clock=lambda: ref_now).get_quote("AAPL")
    text = render_quote(q)
    assert "Apple Inc. (AAPL)" in text
    assert "Regular Close:</b> $250.00" in text
    assert "🌙 <b>After-Hours:</b> $251.25" in text
    assert "+$1.25" in text
    assert "(+0.50%)" in text
    assert "Session:</b> After-hours" in text
    assert "Nov 10, 5:15 PM ET" in text


@pytest.mark.asyncio
async def test_format_quote_crypto():
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "currency": "USD",
                        "shortName": "Bitcoin USD",
                        "marketState": "REGULAR",
                        "regularMarketPrice": 60000.0,
                        "previousClose": 58000.0,
                    }
                }
            ]
        }
    }

    class _Resp:
        status = 200

        async def text(self):
            return json.dumps(payload)

    async def _fetch(*_a, **_kw):
        return _Resp()

    q = await YahooHTTPProvider(fetcher=_fetch).get_quote("BTC-USD", display_symbol="BTC/USD", is_crypto=True)
    text = render_quote(q)
    assert "🪙 <b>Bitcoin USD (BTC/USD)</b>" in text
    assert "$60,000.00" in text
    assert "24/7 continuous trading" in text
    assert "Pre-Market" not in text
    assert "After-Hours" not in text


@pytest.mark.asyncio
async def test_retired_commands_notice():
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_token",
    }
    dummy_msg = {"chat": {"id": 123}, "from": {"id": 456}}

    reply_alert = await reply_for("alert", ["add", "AAPL", "above", "150"], dummy_msg, env)
    assert "retired" in reply_alert.lower()
    assert "stateless" in reply_alert.lower()

    reply_watchlist = await reply_for("watchlist", ["add", "AAPL"], dummy_msg, env)
    assert "retired" in reply_watchlist.lower()
    assert "stateless" in reply_watchlist.lower()


@pytest.mark.asyncio
async def test_handle_request_health():
    req = MockRequest(method="GET", url="https://example.com/health")
    resp = await handle_request(req, {})
    assert resp.status == 200
    assert json.loads(resp.body) == {"ok": True}


@pytest.mark.asyncio
async def test_handle_request_secret_verification(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_token_123",
    }
    monkeypatch.setattr("cloudflare.webhook.telegram", AsyncMock(return_value={"username": "testbot"}))

    # Missing secret token -> 403
    req_missing = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={},
        body=json.dumps({"update_id": 1, "message": {"text": "/stock AAPL", "chat": {"id": 123}}}),
    )
    resp = await handle_request(req_missing, env)
    assert resp.status == 403

    # Valid secret token -> 200
    req_ok = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret_token_123"},
        body=json.dumps({"update_id": 1, "message": {"text": "/help", "chat": {"id": 123}}}),
    )
    resp_ok = await handle_request(req_ok, env)
    assert resp_ok.status == 200


@pytest.mark.asyncio
async def test_handle_request_in_memory_deduplication(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_token_123",
    }
    monkeypatch.setattr("cloudflare.webhook.telegram", AsyncMock(return_value={"username": "testbot"}))

    payload = json.dumps({"update_id": 9999, "message": {"text": "/help", "chat": {"id": 123}}})
    req1 = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret_token_123"},
        body=payload,
    )
    resp1 = await handle_request(req1, env)
    assert resp1.status == 200

    # Second delivery with the same update_id -> suppressed as duplicate
    req2 = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret_token_123"},
        body=payload,
    )
    resp2 = await handle_request(req2, env)
    assert resp2.status == 200
    data = json.loads(resp2.body)
    assert data.get("duplicate") is True


@pytest.mark.asyncio
async def test_handle_request_edited_message(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_token_123",
    }
    monkeypatch.setattr("cloudflare.webhook.telegram", AsyncMock(return_value={"username": "testbot"}))
    payload = json.dumps({"update_id": 8888, "edited_message": {"text": "/help", "chat": {"id": 123}}})
    req = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret_token_123"},
        body=payload,
    )
    resp = await handle_request(req, env)
    assert resp.status == 200


@pytest.mark.asyncio
async def test_handle_request_group_bot_mention(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_token_123",
    }
    monkeypatch.setattr("cloudflare.webhook.telegram", AsyncMock(return_value={"username": "financebot"}))

    # Mention matching our bot -> processed
    req_match = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret_token_123"},
        body=json.dumps({"update_id": 101, "message": {"text": "/help@financebot", "chat": {"id": 123}}}),
    )
    resp_match = await handle_request(req_match, env)
    assert resp_match.status == 200

    # Mention targeting a different bot -> ignored
    req_other = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret_token_123"},
        body=json.dumps({"update_id": 102, "message": {"text": "/help@otherbot", "chat": {"id": 123}}}),
    )
    resp_other = await handle_request(req_other, env)
    assert resp_other.status == 200


@pytest.mark.asyncio
async def test_handle_request_payload_too_large():
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_token_123",
    }
    big_body = "x" * (1048576 + 50)
    req = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret_token_123", "content-length": str(len(big_body))},
        body=big_body,
    )
    resp = await handle_request(req, env)
    assert resp.status == 413


@pytest.mark.asyncio
async def test_cloudflare_all_core_commands(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_token_123",
        "ADMIN_USER_IDS": "777",
    }
    dummy_msg = {"chat": {"id": 123, "type": "private"}, "from": {"id": 777}}

    class _MockYahooResp:
        def __init__(self, status, payload, headers=None):
            self.status = status
            self._payload = payload
            self.headers = headers or {}

        async def text(self):
            return self._payload if isinstance(self._payload, str) else json.dumps(self._payload)

    async def mock_cf_fetch(url, **_opts):
        if urlsplit(str(url)).hostname == "fc.yahoo.com":
            return _MockYahooResp(200, "", {"set-cookie": "B=abc; Path=/"})
        if "getcrumb" in url:
            return _MockYahooResp(200, "crumb123")
        if "quoteSummary" in url:
            return _MockYahooResp(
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
                                "assetProfile": {
                                    "sector": "Technology",
                                    "industry": "Consumer Electronics",
                                    "website": "https://apple.com",
                                },
                                "summaryDetail": {"trailingPE": {"raw": 30.5}},
                            }
                        ]
                    }
                },
            )
        if "v1/finance/search" in url:
            return _MockYahooResp(
                200,
                {
                    "quotes": [
                        {"symbol": "AAPL", "shortname": "Apple Inc.", "exchDisp": "NASDAQ", "quoteType": "EQUITY"}
                    ],
                    "news": [{"title": "Apple Announcement", "link": "https://example.com/news"}],
                },
            )
        return _MockYahooResp(
            200,
            {
                "chart": {
                    "result": [
                        {
                            "meta": {
                                "regularMarketPrice": 150.0,
                                "previousClose": 148.0,
                                "currency": "USD",
                                "shortName": "Apple Inc.",
                                "marketState": "REGULAR",
                            },
                            "indicators": {"quote": [{"close": [148.0, 150.0]}]},
                            "timestamp": [1700000000, 1700086400],
                        }
                    ]
                }
            },
        )

    monkeypatch.setattr("cloudflare.webhook.cf_fetch", mock_cf_fetch)

    # /stock
    res_stock = await reply_for("stock", ["AAPL"], dummy_msg, env)
    assert "Apple Inc." in res_stock
    assert "$150.00" in res_stock

    # /indices (cash + futures)
    res_indices = await reply_for("indices", [], dummy_msg, env)
    assert "Major Market Indices (Cash)" in res_indices
    assert "S&amp;P 500" in res_indices
    assert "Market Futures" in res_indices

    # /compare
    res_compare = await reply_for("compare", ["AAPL", "MSFT"], dummy_msg, env)
    assert "AAPL" in res_compare
    assert "MSFT" in res_compare

    # /chart
    res_chart = await reply_for("chart", ["AAPL"], dummy_msg, env)
    assert isinstance(res_chart, dict)
    assert res_chart["image"].startswith(b"\x89PNG")

    # /search
    res_search = await reply_for("search", ["Apple"], dummy_msg, env)
    assert "AAPL" in res_search

    # /stocknews
    res_news = await reply_for("stocknews", ["AAPL"], dummy_msg, env)
    assert "Apple Announcement" in res_news

    # /marketcap
    res_mcap = await reply_for("marketcap", ["AAPL"], dummy_msg, env)
    assert "Market Cap:" in res_mcap
    assert "3.00T" in res_mcap

    # /stockinfo
    res_info = await reply_for("stockinfo", ["AAPL"], dummy_msg, env)
    assert "Technology" in res_info
    assert "Website" in res_info

    # /admin stats
    res_admin = await reply_for("admin", ["stats"], dummy_msg, env)
    assert "Admin stats" in res_admin
    assert "Cloudflare Python Worker" in res_admin


@pytest.mark.asyncio
async def test_worker_pre_market_missing_timestamp_rejected():
    tz = zoneinfo.ZoneInfo("America/New_York")
    ref_now = datetime.datetime(2026, 11, 10, 8, 30, tzinfo=tz)
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "currency": "USD",
                        "shortName": "Apple Inc.",
                        "marketState": "PRE",
                        "regularMarketPrice": 250.0,
                        "previousClose": 248.5,
                        "preMarketPrice": 252.15,
                        "preMarketTime": None,
                    }
                }
            ]
        }
    }

    class _Resp:
        status = 200

        async def text(self):
            return json.dumps(payload)

    async def _fetch(*_a, **_kw):
        return _Resp()

    q = await YahooHTTPProvider(fetcher=_fetch, wall_clock=lambda: ref_now).get_quote("AAPL")
    assert q.pre_price is None
    text = render_quote(q)
    assert "🌅 <b>Pre-Market:</b>" not in text


@pytest.mark.asyncio
async def test_worker_pre_market_friday_timestamp_on_monday_rejected():
    tz = zoneinfo.ZoneInfo("America/New_York")
    monday = datetime.datetime(2026, 11, 9, 8, 30, tzinfo=tz)
    friday_pre_time = int(datetime.datetime(2026, 11, 6, 8, 15, tzinfo=tz).timestamp())
    friday_reg_time = int(datetime.datetime(2026, 11, 6, 16, 0, tzinfo=tz).timestamp())

    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "currency": "USD",
                        "shortName": "Apple Inc.",
                        "marketState": "PRE",
                        "regularMarketPrice": 250.0,
                        "previousClose": 248.5,
                        "preMarketPrice": 252.15,
                        "regularMarketTime": friday_reg_time,
                        "preMarketTime": friday_pre_time,
                    }
                }
            ]
        }
    }

    class _Resp:
        status = 200

        async def text(self):
            return json.dumps(payload)

    async def _fetch(*_a, **_kw):
        return _Resp()

    q = await YahooHTTPProvider(fetcher=_fetch, wall_clock=lambda: monday).get_quote("AAPL")
    assert q.pre_price is None
    assert q.session == MarketSession.PRE
    text = render_quote(q)
    assert "🌅 <b>Pre-Market:</b>" not in text


@pytest.mark.asyncio
async def test_worker_quote_parses_intraday_bars():
    import asyncio

    tz = zoneinfo.ZoneInfo("America/New_York")
    pre_ts = int(datetime.datetime(2026, 11, 10, 8, 15, tzinfo=tz).timestamp())
    reg_ts = int(datetime.datetime(2026, 11, 10, 9, 35, tzinfo=tz).timestamp())
    post_ts = int(datetime.datetime(2026, 11, 10, 17, 15, tzinfo=tz).timestamp())
    pre_start = int(datetime.datetime(2026, 11, 10, 4, 0, tzinfo=tz).timestamp())
    reg_start = int(datetime.datetime(2026, 11, 10, 9, 30, tzinfo=tz).timestamp())
    post_start = int(datetime.datetime(2026, 11, 10, 16, 0, tzinfo=tz).timestamp())
    post_end = int(datetime.datetime(2026, 11, 10, 20, 0, tzinfo=tz).timestamp())

    def make_payload(state: str):
        return {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "currency": "USD",
                            "symbol": "TEST",
                            "marketState": state,
                            "regularMarketPrice": 105.0,
                            "chartPreviousClose": 100.0,
                            "currentTradingPeriod": {
                                "pre": {"start": pre_start, "end": reg_start},
                                "regular": {"start": reg_start, "end": post_start},
                                "post": {"start": post_start, "end": post_end},
                            },
                        },
                        "timestamp": [pre_ts, reg_ts, post_ts],
                        "indicators": {
                            "quote": [
                                {
                                    "open": [101.0, 103.0, 106.0],
                                    "close": [102.5, 105.0, 107.5],
                                }
                            ]
                        },
                    }
                ]
            }
        }

    class _Resp:
        status = 200

        def __init__(self, payload):
            self._payload = payload

        async def text(self):
            return json.dumps(self._payload)

    pre_q = await YahooHTTPProvider(
        fetcher=lambda *_a, **_kw: asyncio.sleep(0, result=_Resp(make_payload("PRE"))),
        wall_clock=lambda: datetime.datetime(2026, 11, 10, 8, 30, tzinfo=tz),
    ).get_quote("TEST")
    assert pre_q.price == 105.0
    assert pre_q.previous_close == 100.0
    assert pre_q.open_price == 103.0
    assert pre_q.pre_price == 102.5
    assert pre_q.pre_time == pre_ts

    post_q = await YahooHTTPProvider(
        fetcher=lambda *_a, **_kw: asyncio.sleep(0, result=_Resp(make_payload("POST"))),
        wall_clock=lambda: datetime.datetime(2026, 11, 10, 17, 30, tzinfo=tz),
    ).get_quote("TEST")
    assert post_q.post_price == 107.5
    assert post_q.post_time == post_ts


def test_sanitize_url_redacts_telegram_token():
    raw_url = "https://api.telegram.org/bot123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11/sendMessage"
    sanitized = sanitize_url(raw_url)
    assert "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11" not in sanitized
    assert sanitized == "https://api.telegram.org/bot<redacted>/sendMessage"

    yahoo_url = "https://query1.finance.yahoo.com/v8/finance/chart/AAPL"
    assert sanitize_url(yahoo_url) == yahoo_url


@pytest.mark.asyncio
async def test_worker_timed_fetch_redacts_token_on_timeout(monkeypatch):
    import asyncio

    async def hanging_fetch(_url, _opts):
        await asyncio.sleep(1.0)
        return None

    monkeypatch.setattr("cloudflare.webhook.cf_fetch", hanging_fetch)
    secret_url = "https://api.telegram.org/botSECRET_BOT_TOKEN_12345/sendMessage"
    with pytest.raises(RuntimeError) as exc_info:
        await timed_fetch(secret_url, timeout=0.01)

    err_msg = str(exc_info.value)
    assert "SECRET_BOT_TOKEN_12345" not in err_msg
    assert "/bot<redacted>/sendMessage" in err_msg


@pytest.mark.asyncio
async def test_worker_timed_fetch_keyword_args(monkeypatch):
    recorded = {}

    async def kw_only_fetch(url, *, headers=None, method=None, body=None):
        recorded["url"] = url
        recorded["headers"] = headers
        recorded["method"] = method
        recorded["body"] = body
        return "ok"

    monkeypatch.setattr("cloudflare.webhook.cf_fetch", kw_only_fetch)
    res = await timed_fetch("https://example.com/api", {"method": "POST", "headers": {"h": "v"}, "body": "data"})
    assert res == "ok"
    assert recorded["url"] == "https://example.com/api"
    assert recorded["method"] == "POST"
    assert recorded["headers"] == {"h": "v"}
    assert recorded["body"] == "data"


def test_ranges_displays_day_and_52w_without_single_day_week_range():
    from tests.conftest import make_sample_quote

    q = make_sample_quote("AAPL", price=152.0, previous_close=150.0)
    txt = render_quote(q)
    assert "Day $150.00–$154.00" in txt
    assert "52W $122.00–$182.00" in txt
    assert "Week " not in txt


@pytest.mark.asyncio
async def test_worker_send_photo_failure_falls_back_to_message(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "12345:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_abc",
    }
    sent_messages = []

    async def mock_telegram(_env, method, payload=None):
        if method == "sendMessage":
            sent_messages.append(payload)
        return {"ok": True}

    async def mock_send_photo(_env, _chat_id, _photo, _caption):
        raise RuntimeError("Photo upload failed")

    async def mock_reply_for(*_args, **_kwargs):
        return {"image": b"fake-png", "caption": "AAPL Chart"}

    monkeypatch.setattr("cloudflare.webhook.telegram", mock_telegram)
    monkeypatch.setattr("cloudflare.webhook.send_photo", mock_send_photo)
    monkeypatch.setattr("cloudflare.webhook.reply_for", mock_reply_for)

    req = MockRequest(
        method="POST",
        url="https://example.com/webhook",
        headers={"x-telegram-bot-api-secret-token": "secret_abc"},
        body=json.dumps({"update_id": 999123, "message": {"chat": {"id": 123}, "text": "/chart AAPL"}}),
    )
    res = await handle_request(req, env)
    assert res.status == 200
    assert len(sent_messages) == 1
    assert sent_messages[0]["text"] == "AAPL Chart"
