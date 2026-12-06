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
