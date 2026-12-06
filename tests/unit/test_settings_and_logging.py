"""Unit tests for validated Settings, DI bootstrap, structured logging, and readiness endpoints."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp.test_utils import TestClient, TestServer

from bot.webhook import READY_STATE_KEY, create_server
from cloudflare.bootstrap import build_cloudflare_container
from finance_core.config import Settings
from finance_core.infrastructure import JsonLogFormatter, MetricsRegistry
from finance_core.security import AccessConfigError, RateLimiter


def test_settings_defaults_to_webhook_and_validates_all_fields():
    s = Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok"})
    assert s.bot_mode == "webhook"
    assert s.port == 8080
    assert s.access_policy.mode == "public"
    assert s.log_format == "text"

    # Railway env defaults log_format to json
    s_rail = Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok", "RAILWAY_ENVIRONMENT": "production"})
    assert s_rail.log_format == "json"
    assert s_rail.honeybadger_environment == "production"

    with pytest.raises(ValueError, match="TELEGRAM_BOT_TOKEN"):
        Settings.from_mapping({}, require_token=True)
    with pytest.raises(ValueError, match="TELEGRAM_WEBHOOK_SECRET"):
        Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok"}, require_webhook_secret=True)
    with pytest.raises(ValueError, match="BOT_MODE"):
        Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok", "BOT_MODE": "grpc"})
    with pytest.raises(ValueError, match="PORT"):
        Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok", "PORT": "99999"})
    with pytest.raises(ValueError, match="PROVIDER_TIMEOUT"):
        Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok", "PROVIDER_TIMEOUT": "0"})
    with pytest.raises(ValueError, match="LOG_LEVEL"):
        Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok", "LOG_LEVEL": "TRACE"})
    with pytest.raises(ValueError, match="LOG_FORMAT"):
        Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok", "LOG_FORMAT": "xml"})
    with pytest.raises(AccessConfigError):
        Settings.from_mapping({"TELEGRAM_BOT_TOKEN": "123:tok", "ACCESS_MODE": "private", "ALLOWED_CHAT_IDS": ""})


def test_json_log_formatter_preserves_extras_and_redacts_secrets():
    fmt = JsonLogFormatter(secrets=("SUPER_SECRET_TOKEN",))
    record = logging.LogRecord(
        name="bot",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Handled command with https://api.telegram.org/botSUPER_SECRET_TOKEN/sendMessage",
        args=(),
        exc_info=None,
    )
    record.command = "/stock"
    record.update_id = 42
    record.chat_type = "private"
    record.duration_ms = 12.5
    record.cache_status = "hit"

    parsed = json.loads(fmt.format(record))
    assert parsed["command"] == "/stock"
    assert parsed["update_id"] == 42
    assert parsed["chat_type"] == "private"
    assert parsed["duration_ms"] == 12.5
    assert parsed["cache_status"] == "hit"
    assert "SUPER_SECRET_TOKEN" not in parsed["message"]
    assert "/bot<redacted>/" in parsed["message"]


def test_cloudflare_bootstrap_builds_container():
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:tok",
        "TELEGRAM_WEBHOOK_SECRET": "sec_123",
        "ACCESS_MODE": "private",
        "ALLOWED_CHAT_IDS": "100",
    }
    container = build_cloudflare_container(
        env,
        fetcher=AsyncMock(),
        rate_limiter=RateLimiter(),
        metrics=MetricsRegistry(scope="isolate-local"),
    )
    assert container.settings.access_policy.mode == "private"
    assert container.provider.timeout == 10.0


@pytest.mark.asyncio
async def test_webhook_health_and_ready_endpoints():
    application = MagicMock()
    application.bot_data = {}
    server = create_server(application, "valid_secret")
    async with TestClient(TestServer(server)) as client:
        h = await client.get("/health")
        assert h.status == 200
        assert await h.json() == {"ok": True}

        r = await client.get("/ready")
        assert r.status == 200
        assert await r.json() == {"ok": True, "ready": True}
        server[READY_STATE_KEY]["ready"] = False
        r_down = await client.get("/ready")
        assert r_down.status == 503


def test_bot_main_and_webhook_exit_nonzero_on_missing_token(tmp_path):
    from pathlib import Path

    repo_root = str(Path(__file__).resolve().parents[2])
    for module in ("bot.main", "bot.webhook"):
        proc = subprocess.run(
            [sys.executable, "-m", module],
            cwd=str(tmp_path),
            env={
                "BOT_MODE": "polling" if module == "bot.main" else "webhook",
                "PYTHONPATH": repo_root,
                "PATH": "",
            },
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert proc.returncode != 0


@pytest.mark.asyncio
async def test_ptb_di_container_cache_ttl_rate_limiter_and_admin_policy():
    from bot.commands import admin, stock
    from finance_core.infrastructure import AsyncTTLCache
    from tests.conftest import FakeClock, FakeMarketDataProvider, make_sample_quote, make_telegram_update

    clock = FakeClock()
    settings = Settings.from_mapping(
        {
            "TELEGRAM_BOT_TOKEN": "123:tok",
            "ACCESS_MODE": "private",
            "ALLOWED_CHAT_IDS": "12345",
            "ADMIN_USER_IDS": "67890",
            "CACHE_TTL_SECONDS": "120",
            "RATE_LIMIT_COOLDOWN": "5.0",
        }
    )
    provider = FakeMarketDataProvider(quotes={"AAPL": make_sample_quote("AAPL")})
    metrics = MetricsRegistry(scope="process-local")
    cache = AsyncTTLCache(
        maxsize=settings.cache_maxsize,
        default_ttl=settings.cache_ttl_seconds,
        clock=clock.monotonic,
        metrics=metrics,
    )
    limiter = RateLimiter(user_cooldown=settings.rate_limit_cooldown, clock=clock.monotonic)
    bot_data = {
        "provider": provider,
        "settings": settings,
        "cache": cache,
        "rate_limiter": limiter,
        "metrics": metrics,
    }

    # 1. First /stock call misses cache and hits provider once
    u1, c1 = make_telegram_update("/stock AAPL")
    c1.bot_data = bot_data
    await stock(u1, c1)
    assert len(provider.calls) == 1
    assert "Apple Inc." in u1.effective_message.reply_text.await_args.args[0]

    # 2. Second /stock within 5s cooldown is rate-limited using container RateLimiter + MetricsRegistry
    u2, c2 = make_telegram_update("/stock AAPL")
    c2.bot_data = bot_data
    await stock(u2, c2)
    assert "Too many requests" in u2.effective_message.reply_text.await_args.args[0]
    assert metrics.snapshot()["rate_limited_total"] == 1

    # 3. Advance past cooldown (6s) but well before 120s CACHE_TTL_SECONDS -> cache hit!
    clock.advance(6.0)
    u3, c3 = make_telegram_update("/stock AAPL")
    c3.bot_data = bot_data
    await stock(u3, c3)
    assert len(provider.calls) == 1
    snap = metrics.snapshot()
    assert snap["cache_hits"] == 1
    assert snap["cache_misses"] == 1

    # 4. /admin stats uses bot_data["settings"].access_policy & bot_data["metrics"]
    clock.advance(6.0)
    ua, ca = make_telegram_update("/admin stats")
    ca.bot_data = bot_data
    await admin(ua, ca)
    admin_reply = ua.effective_message.reply_text.await_args.args[0]
    assert "stock: 2" in admin_reply


@pytest.mark.asyncio
async def test_webhook_secret_redacted_in_error_handler_and_honeybadger(monkeypatch):
    from unittest.mock import patch

    from telegram.ext import ContextTypes

    from bot import config
    from bot.error_handler import error_handler

    monkeypatch.setattr(config, "HONEYBADGER_API_KEY", "hb_secret_key")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "wh_super_secret_123")
    ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    ctx.error = RuntimeError("leak wh_super_secret_123")
    ctx.bot_data = {}

    with (
        patch("bot.error_handler.notify_honeybadger") as notify,
        patch("bot.error_handler.logger") as err_logger,
    ):
        await error_handler(None, ctx)
        logged_msg = err_logger.error.call_args.args[1]
        assert "wh_super_secret_123" not in logged_msg
        notify.assert_called_once()

    mock_hb = MagicMock()
    with patch("honeybadger.honeybadger", mock_hb):
        config.notify_honeybadger(RuntimeError("boom"), detail="token wh_super_secret_123")
        sent_ctx = mock_hb.notify.call_args.kwargs["context"]
        assert "wh_super_secret_123" not in sent_ctx["detail"]
        assert "<redacted>" in sent_ctx["detail"]
