"""Python HTTP webhook transport for local and Railway deployments."""

import hmac
import os
import re

from aiohttp import web
from telegram import Update
from telegram.ext import ApplicationBuilder

from bot.config import BOT_MODE, TELEGRAM_BOT_TOKEN, init_honeybadger, validate_config
from bot.main import register_handlers
from finance_core.infrastructure import AcquireResult, UpdateDeduplicator

UPDATE_FAILURES_KEY = "_update_failures"


def create_server(application, secret: str, *, wait_timeout: float = 15.0) -> web.Application:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret):
        raise ValueError("A valid TELEGRAM_WEBHOOK_SECRET is required.")
    server = web.Application(client_max_size=1024 * 1024)
    deduplicator = UpdateDeduplicator(max_completed=10_000, wait_timeout=wait_timeout)

    bot_data = getattr(application, "bot_data", None)
    if isinstance(bot_data, dict):
        bot_data.setdefault(UPDATE_FAILURES_KEY, set())

    async def health(_request):
        return web.json_response({"ok": True})

    async def webhook(request):
        actual = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(actual.encode(), secret.encode()):
            raise web.HTTPForbidden()
        try:
            payload = await request.json()
            update_id = payload["update_id"]
            if isinstance(update_id, bool) or not isinstance(update_id, int) or update_id < 0:
                raise ValueError("Invalid update ID")
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest() from None

        outcome = await deduplicator.acquire(update_id)
        if outcome == AcquireResult.DUPLICATE_COMPLETED:
            return web.json_response({"ok": True, "duplicate": True})
        if outcome in (AcquireResult.DUPLICATE_FAILED, AcquireResult.DUPLICATE_TIMEOUT):
            raise web.HTTPServiceUnavailable()

        succeeded = False
        try:
            update = Update.de_json(payload, application.bot)
            await application.process_update(update)

            failures = bot_data.get(UPDATE_FAILURES_KEY) if isinstance(bot_data, dict) else None
            if isinstance(failures, set) and update_id in failures:
                failures.discard(update_id)
                raise web.HTTPServiceUnavailable()

            succeeded = True
            await deduplicator.complete(update_id)
            return web.json_response({"ok": True})
        except web.HTTPException:
            raise
        except Exception:
            raise web.HTTPServiceUnavailable() from None
        finally:
            if not succeeded:
                await deduplicator.fail(update_id)

    server.router.add_get("/health", health)
    server.router.add_post("/webhook", webhook)
    return server


def main():
    validate_config()
    if BOT_MODE != "webhook":
        raise RuntimeError("bot.webhook requires BOT_MODE=webhook.")
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required.")
    init_honeybadger()
    application = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    register_handlers(application)
    server = create_server(application, os.getenv("TELEGRAM_WEBHOOK_SECRET", ""))

    async def startup(_server):
        await application.initialize()
        await application.start()

    async def cleanup(_server):
        await application.stop()
        await application.shutdown()

    server.on_startup.append(startup)
    server.on_cleanup.append(cleanup)
    web.run_app(server, host="0.0.0.0", port=int(os.getenv("PORT", "8080")), access_log=None)


if __name__ == "__main__":
    main()
