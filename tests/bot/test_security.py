"""Phase 1 security regression tests across finance_core, PTB, and Cloudflare."""

from __future__ import annotations

import json
import subprocess
import sys
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from telegram import Chat, Message, Update, User
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from bot import config
from bot.commands.admin import admin
from bot.commands.basics import start
from bot.manage_webhook import run as run_manage_webhook
from bot.utils import USER_COOLDOWNS, command_guard
from cloudflare.webhook import handle_request, reply_for, timed_fetch, validate_webhook_config
from finance_core.security import (
    AccessConfigError,
    AccessPolicy,
    redact_secrets,
    truncate_telegram_caption,
    truncate_telegram_text,
    validate_http_url,
)


class _DummyRequest:
    def __init__(self, method="POST", url="https://example.com/webhook", headers=None, body=""):
        self.method = method
        self.url = url
        self.headers = headers or {}
        self.body = body

    async def text(self):
        return self.body


@pytest.fixture(autouse=True)
def reset_bot_security_state(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_MODE", "")
    monkeypatch.setattr(config, "ACCESS_CONFIG_ERROR", None)
    config.ALLOWED_CHAT_IDS.clear()
    config.ADMIN_USER_IDS.clear()
    USER_COOLDOWNS.clear()
    yield
    config.ALLOWED_CHAT_IDS.clear()
    config.ADMIN_USER_IDS.clear()
    USER_COOLDOWNS.clear()


def _make_update(
    chat_id: int | None = 123, user_id: int | None = 456, chat_type: str = ChatType.PRIVATE, text="/start"
):
    update = MagicMock(spec=Update)
    msg = AsyncMock(spec=Message)
    msg.text = text
    msg.chat_id = chat_id
    msg.reply_text = AsyncMock()
    update.message = msg
    update.effective_message = msg

    if chat_id is None:
        update.effective_chat = None
    else:
        update.effective_chat = MagicMock(spec=Chat)
        update.effective_chat.id = chat_id
        update.effective_chat.type = chat_type

    if user_id is None:
        update.effective_user = None
    else:
        update.effective_user = MagicMock(spec=User)
        update.effective_user.id = user_id
        update.effective_user.first_name = "Alice"

    return update


def _make_context(args=None):
    ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    ctx.args = args or []
    ctx.bot = MagicMock()
    ctx.bot.send_chat_action = AsyncMock()
    return ctx


# --- AccessPolicy unit tests ---


def test_access_policy_private_rejects_empty_and_malformed():
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("private", "", None)
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("private", "   ", None)
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("private", "123,not_an_int", None)
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("private", "0", None)


def test_access_policy_legacy_unset_fails_closed_on_malformed():
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("", "abc", None)
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("", "123,abc", None)
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("", ",", None)


def test_access_policy_legacy_migration_warnings():
    empty_policy = AccessPolicy.from_values(None, "")
    assert empty_policy.mode == "public"
    assert empty_policy.warnings

    zero_policy = AccessPolicy.from_values(None, "0")
    assert zero_policy.mode == "public"
    assert zero_policy.warnings

    priv_policy = AccessPolicy.from_values(None, "123,-100456", "999")
    assert priv_policy.mode == "private"
    assert priv_policy.allowed_chat_ids == frozenset({123, -100456})
    assert priv_policy.admin_user_ids == frozenset({999})
    assert not priv_policy.warnings


def test_access_policy_rejects_invalid_mode_and_admin_ids():
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("hybrid", "123")
    with pytest.raises(AccessConfigError):
        AccessPolicy.from_values("public", "", "bad_admin")


# --- PTB authorization & /start /help /admin tests ---


@pytest.mark.asyncio
async def test_ptb_command_guard_fails_closed_on_missing_user_or_chat():
    called = False

    @command_guard
    async def handler(_update, _context):
        nonlocal called
        called = True

    ctx = _make_context()
    await handler(_make_update(chat_id=123, user_id=None), ctx)
    await handler(_make_update(chat_id=None, user_id=456), ctx)
    assert called is False


@pytest.mark.asyncio
async def test_ptb_command_guard_fails_closed_on_invalid_config(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_CONFIG_ERROR", "Invalid integer ID in ALLOWED_CHAT_IDS")
    called = False

    @command_guard
    async def handler(_update, _context):
        nonlocal called
        called = True

    update = _make_update()
    await handler(update, _make_context())
    assert called is False
    assert "invalid" in update.effective_message.reply_text.await_args.args[0].lower()


@pytest.mark.asyncio
async def test_ptb_start_and_help_enforce_private_allowlist(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_MODE", "private")
    config.ALLOWED_CHAT_IDS.add(100)

    unauth_update = _make_update(chat_id=999, user_id=456, text="/start")
    await start(unauth_update, _make_context())
    unauth_update.effective_message.reply_text.assert_awaited_once_with("Access denied. This bot is private.")

    auth_update = _make_update(chat_id=100, user_id=456, text="/help")
    await start(auth_update, _make_context())
    assert "Financial Market Bot" in auth_update.effective_message.reply_text.await_args.args[0]


@pytest.mark.asyncio
async def test_ptb_admin_denies_before_typing_and_blocks_group_chats():
    config.ADMIN_USER_IDS.add(111)

    non_admin = _make_update(chat_id=123, user_id=222, chat_type=ChatType.PRIVATE, text="/admin stats")
    ctx = _make_context(["stats"])
    await admin(non_admin, ctx)
    assert non_admin.effective_message.reply_text.await_args.args[0] == "Access denied."
    ctx.bot.send_chat_action.assert_not_awaited()

    admin_in_group = _make_update(chat_id=-10055, user_id=111, chat_type=ChatType.GROUP, text="/admin stats")
    ctx_group = _make_context(["stats"])
    await admin(admin_in_group, ctx_group)
    assert "private chats" in admin_in_group.effective_message.reply_text.await_args.args[0].lower()
    ctx_group.bot.send_chat_action.assert_not_awaited()


def test_bot_config_import_with_malformed_allowed_chat_ids_fails_validation():
    code = (
        "from bot import config\n"
        "try:\n"
        "    config.validate_config()\n"
        "except Exception as exc:\n"
        "    print(type(exc).__name__)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env={"ALLOWED_CHAT_IDS": "not_an_id", "BOT_MODE": "webhook", "PATH": ""},
        capture_output=True,
        text=True,
        check=True,
    )
    assert "AccessConfigError" in proc.stdout


# --- Cloudflare security tests ---


def test_cf_validate_webhook_config_rejects_invalid_private_allowlist():
    base_env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:SECRET_TOKEN_ABC",
        "TELEGRAM_WEBHOOK_SECRET": "webhook_secret_123",
    }
    with pytest.raises(AccessConfigError):
        validate_webhook_config({**base_env, "ACCESS_MODE": "private", "ALLOWED_CHAT_IDS": ""})
    with pytest.raises(AccessConfigError):
        validate_webhook_config({**base_env, "ACCESS_MODE": "", "ALLOWED_CHAT_IDS": "bad_id"})


@pytest.mark.asyncio
async def test_cf_unauthorized_mention_does_not_call_getme(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:SECRET_TOKEN_ABC",
        "TELEGRAM_WEBHOOK_SECRET": "webhook_secret_123",
        "ACCESS_MODE": "private",
        "ALLOWED_CHAT_IDS": "999",
    }
    tg_calls = []

    async def fake_tg(_env, method, body=None):
        tg_calls.append((method, body))
        return {"ok": True}

    monkeypatch.setattr("cloudflare.webhook.telegram", fake_tg)
    req = _DummyRequest(
        headers={"X-Telegram-Bot-Api-Secret-Token": "webhook_secret_123"},
        body=json.dumps({"update_id": 5001, "message": {"text": "/stock@mybot AAPL", "chat": {"id": 111}}}),
    )
    resp = await handle_request(req, env)
    assert resp.status == 200
    assert [m for m, _b in tg_calls] == ["sendMessage"]
    assert tg_calls[0][1]["text"] == "Access denied. This bot is private."


@pytest.mark.asyncio
async def test_cf_malformed_content_length_returns_400():
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:SECRET_TOKEN_ABC",
        "TELEGRAM_WEBHOOK_SECRET": "webhook_secret_123",
    }
    req = _DummyRequest(
        headers={"X-Telegram-Bot-Api-Secret-Token": "webhook_secret_123", "content-length": "not-a-number"},
        body="{}",
    )
    resp = await handle_request(req, env)
    assert resp.status == 400


@pytest.mark.asyncio
async def test_cf_admin_denies_non_admin_and_group_chats():
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:SECRET_TOKEN_ABC",
        "TELEGRAM_WEBHOOK_SECRET": "webhook_secret_123",
        "ADMIN_USER_IDS": "777",
    }
    non_admin_msg = {"chat": {"id": 123, "type": "private"}, "from": {"id": 888}}
    assert await reply_for("admin", ["badarg"], non_admin_msg, env) == "Access denied."

    group_admin_msg = {"chat": {"id": -1001, "type": "group"}, "from": {"id": 777}}
    res = await reply_for("admin", ["stats"], group_admin_msg, env)
    assert "private chats" in res.lower()


@pytest.mark.asyncio
async def test_cf_internal_error_not_leaked_and_allowlist_not_logged(monkeypatch, capsys):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:SECRET_TOKEN_ABC",
        "TELEGRAM_WEBHOOK_SECRET": "webhook_secret_123",
        "ACCESS_MODE": "private",
        "ALLOWED_CHAT_IDS": "987654321",
    }

    async def boom(*_args, **_kwargs):
        raise RuntimeError("sensitive internal detail 123:SECRET_TOKEN_ABC")

    monkeypatch.setattr("cloudflare.webhook.telegram", boom)

    # 1. Unauthorized attempt must not print allowlist
    unauth_req = _DummyRequest(
        headers={"X-Telegram-Bot-Api-Secret-Token": "webhook_secret_123"},
        body=json.dumps({"update_id": 5002, "message": {"text": "/stock AAPL", "chat": {"id": 111}}}),
    )
    resp = await handle_request(unauth_req, env)
    assert resp.status == 200
    body = json.loads(await resp.text())
    assert "123:SECRET_TOKEN_ABC" not in json.dumps(body)
    assert "sensitive internal detail" not in json.dumps(body)
    captured = capsys.readouterr().out
    assert "987654321" not in captured
    assert "123:SECRET_TOKEN_ABC" not in captured


# --- Redaction & input validation tests ---


@pytest.mark.asyncio
async def test_cf_timed_fetch_redacts_secrets_on_non_timeout_errors(monkeypatch):
    def failing_fetch(_url, **_opts):
        raise RuntimeError("connect failed for https://api.telegram.org/bot123:MYSECRET/sendMessage")

    monkeypatch.setattr("cloudflare.webhook.cf_fetch", failing_fetch)
    with pytest.raises(RuntimeError) as exc_info:
        await timed_fetch("https://api.telegram.org/bot123:MYSECRET/sendMessage", secrets=("123:MYSECRET",))
    msg = str(exc_info.value)
    assert "123:MYSECRET" not in msg
    assert "/bot<redacted>/" in msg


def test_manage_webhook_does_not_chain_secret_in_http_error():
    client = MagicMock()
    req = httpx.Request("POST", "https://api.telegram.org/bot123:MYSECRET/setWebhook")
    client.post.side_effect = httpx.ConnectError("boom", request=req)

    with pytest.raises(RuntimeError) as exc_info:
        run_manage_webhook(
            "register",
            {
                "TELEGRAM_BOT_TOKEN": "123:MYSECRET",
                "TELEGRAM_WEBHOOK_SECRET": "sec",
                "WEBHOOK_URL": "https://example.com/webhook",
            },
            client,
        )
    assert exc_info.value.__cause__ is None
    assert "123:MYSECRET" not in str(exc_info.value)


def test_redaction_and_url_and_length_validation():
    assert "SECRET_TOKEN" not in redact_secrets("err with SECRET_TOKEN and ?crumb=ABC", ["SECRET_TOKEN"])
    assert "<redacted>" in redact_secrets("https://example.com/?crumb=ABC")
    assert validate_http_url("https://example.com/news") is True
    assert validate_http_url("http://example.com:8080/path") is True
    assert validate_http_url("https://") is False
    assert validate_http_url("http://bad url") is False
    assert validate_http_url("javascript:alert(1)") is False
    assert validate_http_url("https://example.com\n") is False
    assert len(truncate_telegram_text("a" * 5000)) == 4096
    cap = truncate_telegram_caption("line1\nline2 " + "x" * 1100)
    assert len(cap) == 1024
    assert "\n" not in cap
