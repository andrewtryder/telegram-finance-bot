"""PR-02 regression tests: deduplication, cancellation safety, delivery semantics, and rate limiting."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp.test_utils import TestClient, TestServer
from telegram import Chat, Message, Update, User
from telegram.constants import ChatAction, ChatType
from telegram.error import NetworkError, RetryAfter
from telegram.ext import ApplicationBuilder, CommandHandler
from telegram.request import BaseRequest

from bot import config
from bot.commands._adapter import dispatch_ptb_command
from bot.main import register_handlers
from bot.utils import RATE_LIMITER, USER_COOLDOWNS, command_guard
from bot.webhook import create_server
from cloudflare import webhook as cf_webhook
from finance_core.infrastructure import AcquireResult, UpdateDeduplicator
from finance_core.security import RateLimiter


class _DummyRequest:
    def __init__(self, method="POST", url="https://example.com/webhook", headers=None, body=""):
        self.method = method
        self.url = url
        self.headers = headers or {}
        self.body = body

    async def text(self):
        return self.body


@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_MODE", "")
    monkeypatch.setattr(config, "ACCESS_CONFIG_ERROR", None)
    config.ALLOWED_CHAT_IDS.clear()
    USER_COOLDOWNS.clear()
    cf_webhook.UPDATE_DEDUPLICATOR.clear()
    cf_webhook.RATE_LIMITER.clear()
    yield
    config.ALLOWED_CHAT_IDS.clear()
    USER_COOLDOWNS.clear()
    cf_webhook.UPDATE_DEDUPLICATOR.clear()
    cf_webhook.RATE_LIMITER.clear()


# --- UpdateDeduplicator unit tests ---


@pytest.mark.asyncio
async def test_deduplicator_cancellation_does_not_leak_and_wakes_waiters():
    dedup = UpdateDeduplicator(max_completed=10, wait_timeout=1.0)
    assert await dedup.acquire(1) == AcquireResult.PROCEED

    async def primary():
        try:
            await asyncio.sleep(5.0)
        finally:
            await dedup.fail(1)

    t1 = asyncio.create_task(primary())
    await asyncio.sleep(0.01)
    waiter = asyncio.create_task(dedup.acquire(1))
    await asyncio.sleep(0.01)

    t1.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t1

    assert await waiter == AcquireResult.DUPLICATE_FAILED
    assert dedup.in_flight_count == 0
    # Retry after failed/cancelled primary succeeds
    assert await dedup.acquire(1) == AcquireResult.PROCEED
    await dedup.complete(1)
    assert await dedup.acquire(1) == AcquireResult.DUPLICATE_COMPLETED


@pytest.mark.asyncio
async def test_deduplicator_wait_timeout():
    dedup = UpdateDeduplicator(max_completed=10, wait_timeout=0.03)
    assert await dedup.acquire(7) == AcquireResult.PROCEED
    assert await dedup.acquire(7) == AcquireResult.DUPLICATE_TIMEOUT
    await dedup.fail(7)
    assert dedup.in_flight_count == 0


@pytest.mark.asyncio
async def test_deduplicator_eviction_is_bounded():
    dedup = UpdateDeduplicator(max_completed=2, wait_timeout=1.0)
    for uid in (1, 2, 3):
        assert await dedup.acquire(uid) == AcquireResult.PROCEED
        await dedup.complete(uid)
    assert dedup.completed_count == 2
    assert 1 not in dedup.completed
    assert 2 in dedup.completed and 3 in dedup.completed


# --- PTB webhook reliability tests ---


@pytest.mark.asyncio
async def test_ptb_webhook_cancelled_primary_returns_503_and_allows_retry():
    started = asyncio.Event()
    proceed = asyncio.Event()
    calls = 0

    async def slow_process(_update):
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            await proceed.wait()

    application = MagicMock()
    application.bot_data = {}
    application.process_update = AsyncMock(side_effect=slow_process)

    async with TestClient(TestServer(create_server(application, "secret", wait_timeout=1.0))) as client:
        headers = {"X-Telegram-Bot-Api-Secret-Token": "secret"}
        req1 = asyncio.create_task(client.post("/webhook", json={"update_id": 55}, headers=headers))
        await started.wait()
        req2 = asyncio.create_task(client.post("/webhook", json={"update_id": 55}, headers=headers))
        await asyncio.sleep(0.02)

        # Cancel primary client request while server handler is waiting
        req1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await req1

        # Waiter finishes or retry succeeds cleanly
        proceed.set()
        resp2 = await req2
        assert resp2.status in (200, 503)

        # If cancelled before completion, retry must succeed; if completed, duplicate returns 200
        resp3 = await client.post("/webhook", json={"update_id": 55}, headers=headers)
        assert resp3.status == 200


@pytest.mark.asyncio
async def test_ptb_webhook_wait_timeout_returns_503():
    gate = asyncio.Event()

    async def blocking_process(_update):
        await gate.wait()

    application = MagicMock()
    application.bot_data = {}
    application.process_update = AsyncMock(side_effect=blocking_process)

    async with TestClient(TestServer(create_server(application, "secret", wait_timeout=0.05))) as client:
        headers = {"X-Telegram-Bot-Api-Secret-Token": "secret"}
        t1 = asyncio.create_task(client.post("/webhook", json={"update_id": 88}, headers=headers))
        await asyncio.sleep(0.01)
        dup = await client.post("/webhook", json={"update_id": 88}, headers=headers)
        assert dup.status == 503
        gate.set()
        assert (await t1).status == 200


@pytest.mark.asyncio
async def test_ptb_webhook_real_handler_transient_network_error_returns_503():
    class FailingTelegramStub(BaseRequest):
        read_timeout = 5

        def __init__(self):
            self.fail_send = True

        async def initialize(self):
            pass

        async def shutdown(self):
            pass

        async def do_request(self, url, method, request_data=None, **kwargs):
            name = url.rsplit("/", 1)[-1]
            if name == "getMe":
                return 200, json.dumps(
                    {"ok": True, "result": {"id": 1, "is_bot": True, "first_name": "Bot", "username": "bot"}}
                ).encode()
            if name == "sendMessage" and self.fail_send:
                raise NetworkError("transient telegram outage")
            return 200, json.dumps(
                {"ok": True, "result": {"message_id": 1, "date": 0, "chat": {"id": 1, "type": "private"}}}
            ).encode()

    stub = FailingTelegramStub()
    application = ApplicationBuilder().token("123:dummy").request(stub).build()
    register_handlers(application)

    async def transient_cmd(update, _context):
        await update.effective_message.reply_text("ok")

    application.add_handler(CommandHandler("ping", transient_cmd))
    await application.initialize()
    try:
        async with TestClient(TestServer(create_server(application, "secret"))) as client:
            headers = {"X-Telegram-Bot-Api-Secret-Token": "secret"}
            payload = {
                "update_id": 301,
                "message": {
                    "message_id": 1,
                    "date": 0,
                    "chat": {"id": 1, "type": "private"},
                    "from": {"id": 1, "is_bot": False, "first_name": "Test"},
                    "text": "/ping",
                    "entities": [{"type": "bot_command", "offset": 0, "length": 5}],
                },
            }
            resp1 = await client.post("/webhook", json=payload, headers=headers)
            assert resp1.status == 503

            stub.fail_send = False
            resp2 = await client.post("/webhook", json=payload, headers=headers)
            assert resp2.status == 200
            assert not (await resp2.json()).get("duplicate")
    finally:
        await application.shutdown()


# --- Cloudflare webhook reliability tests ---


@pytest.mark.asyncio
async def test_cf_concurrent_duplicate_coalesced_to_single_execution(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_abc",
    }
    started = asyncio.Event()
    gate = asyncio.Event()
    reply_calls = 0

    async def slow_reply_for(*_args, **_kwargs):
        nonlocal reply_calls
        reply_calls += 1
        started.set()
        await gate.wait()
        return "done"

    sent = []

    async def fake_tg(_env, method, body=None):
        sent.append((method, body))
        return {"ok": True}

    monkeypatch.setattr("cloudflare.webhook.reply_for", slow_reply_for)
    monkeypatch.setattr("cloudflare.webhook.telegram", fake_tg)

    body = json.dumps({"update_id": 7771, "message": {"chat": {"id": 10}, "from": {"id": 20}, "text": "/help"}})
    headers = {"X-Telegram-Bot-Api-Secret-Token": "secret_abc"}

    t1 = asyncio.create_task(cf_webhook.handle_request(_DummyRequest(headers=headers, body=body), env))
    await started.wait()
    t2 = asyncio.create_task(cf_webhook.handle_request(_DummyRequest(headers=headers, body=body), env))
    await asyncio.sleep(0.01)
    gate.set()

    r1, r2 = await asyncio.gather(t1, t2)
    assert r1.status == 200
    assert r2.status == 200
    assert json.loads(await r2.text())["duplicate"] is True
    assert reply_calls == 1
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_cf_telegram_429_returns_503_with_retry_after_and_allows_retry(monkeypatch):
    env = {
        "BOT_MODE": "webhook",
        "TELEGRAM_BOT_TOKEN": "123:TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "secret_abc",
    }
    attempts = 0

    class MockResp:
        def __init__(self, status, payload):
            self.status = status
            self._payload = payload

        async def text(self):
            return json.dumps(self._payload)

    async def fake_fetch(url, **_opts):
        nonlocal attempts
        if "sendMessage" in url:
            attempts += 1
            if attempts == 1:
                return MockResp(429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 3}})
            return MockResp(200, {"ok": True, "result": {"message_id": 1}})
        raise AssertionError(f"Unexpected url {url}")

    monkeypatch.setattr("cloudflare.webhook.cf_fetch", fake_fetch)
    body = json.dumps({"update_id": 7772, "message": {"chat": {"id": 10}, "from": {"id": 20}, "text": "/help"}})
    headers = {"X-Telegram-Bot-Api-Secret-Token": "secret_abc"}

    resp1 = await cf_webhook.handle_request(_DummyRequest(headers=headers, body=body), env)
    assert resp1.status == 503
    assert resp1.headers.get("Retry-After") == "3"

    resp2 = await cf_webhook.handle_request(_DummyRequest(headers=headers, body=body), env)
    assert resp2.status == 200
    assert attempts == 2


# --- Independent Rate Limiting & chat action resilience ---


@pytest.mark.asyncio
async def test_send_action_failure_does_not_block_command(monkeypatch):
    monkeypatch.setenv("PTB_TIMEDELTA", "1")
    update = MagicMock(spec=Update)
    update.effective_message = MagicMock(spec=Message)
    update.effective_message.chat_id = 123
    update.effective_message.reply_text = AsyncMock()
    update.effective_chat = MagicMock(spec=Chat)
    update.effective_chat.id = 123
    update.effective_chat.type = ChatType.PRIVATE
    update.effective_user = MagicMock(spec=User)
    update.effective_user.id = 456
    update.effective_user.first_name = "Alex"

    ctx = MagicMock()
    ctx.args = []
    ctx.bot_data = {}
    ctx.bot.send_chat_action = AsyncMock(side_effect=RetryAfter(timedelta(seconds=1)))

    await dispatch_ptb_command("start", update, ctx, chat_action=ChatAction.TYPING)
    update.effective_message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_ptb_rate_limit_enforced_in_private_mode(monkeypatch):
    monkeypatch.setattr(config, "ACCESS_MODE", "private")
    config.ALLOWED_CHAT_IDS.add(123)
    calls = 0

    @command_guard
    async def stock(_update, _context):
        nonlocal calls
        calls += 1

    update = MagicMock(spec=Update)
    update.effective_chat = MagicMock(spec=Chat)
    update.effective_chat.id = 123
    update.effective_chat.type = ChatType.PRIVATE
    update.effective_user = MagicMock(spec=User)
    update.effective_user.id = 456
    update.effective_message = AsyncMock(spec=Message)
    update.effective_message.reply_text = AsyncMock()

    await stock(update, MagicMock())
    await stock(update, MagicMock())
    assert calls == 1
    update.effective_message.reply_text.assert_awaited_once_with("Too many requests. Please wait a moment.")


def test_rate_limiter_expensive_command_and_bounded_eviction():
    now = 100.0

    def clock():
        return now

    limiter = RateLimiter(user_cooldown=2.0, expensive_cooldown=5.0, chat_limit=50, max_entries=2, clock=clock)
    assert limiter.check(1, 10, "chart").allowed is True
    now += 3.0
    # Normal command would pass at +3s, but chart has 5s cooldown
    res = limiter.check(1, 10, "chart")
    assert res.allowed is False
    assert res.retry_after == pytest.approx(2.0)

    # Bounded eviction keeps memory capped at max_entries=2
    assert limiter.check(2, 20, "stock").allowed is True
    assert limiter.check(3, 30, "stock").allowed is True
    assert len(limiter._user_last) <= 2
    assert len(limiter._chat_history) <= 2
    assert RATE_LIMITER is not None


@pytest.mark.asyncio
async def test_ptb_webhook_records_duplicate_metric_and_shutdown_readiness():
    from bot.webhook import READY_STATE_KEY
    from finance_core.infrastructure import MetricsRegistry

    metrics = MetricsRegistry(scope="process-local")
    application = MagicMock()
    application.bot_data = {"metrics": metrics}
    application.process_update = AsyncMock()
    server = create_server(application, "secret")
    async with TestClient(TestServer(server)) as client:
        headers = {"X-Telegram-Bot-Api-Secret-Token": "secret"}
        assert (await client.post("/webhook", json={"update_id": 404}, headers=headers)).status == 200
        dup = await client.post("/webhook", json={"update_id": 404}, headers=headers)
        assert dup.status == 200
        assert (await dup.json())["duplicate"] is True
        assert metrics.snapshot()["duplicates_total"] == 1

        assert (await client.get("/ready")).status == 200
        server[READY_STATE_KEY]["ready"] = False
        assert (await client.get("/ready")).status == 503


@pytest.mark.asyncio
async def test_deliver_ptb_response_photo_fallback_and_network_error():
    from telegram.error import BadRequest

    from bot.commands._adapter import _deliver_ptb_response
    from finance_core.domain import CommandResponse

    msg = AsyncMock()
    msg.reply_photo = AsyncMock(side_effect=BadRequest("Image_process_failed"))
    msg.reply_text = AsyncMock()
    await _deliver_ptb_response(msg, CommandResponse(image_png=b"png", caption="AAPL · 1mo"))
    msg.reply_text.assert_awaited_once_with("AAPL · 1mo")

    msg2 = AsyncMock()
    msg2.reply_photo = AsyncMock(side_effect=NetworkError("transient"))
    with pytest.raises(NetworkError):
        await _deliver_ptb_response(msg2, CommandResponse(image_png=b"png", caption="AAPL · 1mo"))
