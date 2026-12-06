"""Python HTTP webhook transport for local and Railway deployments."""

import hmac
import re
import sys

from aiohttp import web
from telegram import Update
from telegram.ext import ApplicationBuilder

from bot.bootstrap import build_bot_container
from bot.config import init_honeybadger, logger
from bot.main import register_handlers
from finance_core.infrastructure import AcquireResult, UpdateDeduplicator

UPDATE_FAILURES_KEY = "_update_failures"
READY_STATE_KEY = web.AppKey("ready_state", dict)


def create_server(application, secret: str, *, wait_timeout: float = 15.0) -> web.Application:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret):
        raise ValueError("A valid TELEGRAM_WEBHOOK_SECRET is required.")
    server = web.Application(client_max_size=1024 * 1024)
    deduplicator = UpdateDeduplicator(max_completed=10_000, wait_timeout=wait_timeout)
    server[READY_STATE_KEY] = {"ready": True}

    bot_data = getattr(application, "bot_data", None)
    if isinstance(bot_data, dict):
        bot_data.setdefault(UPDATE_FAILURES_KEY, set())

    async def health(_request):
        return web.json_response({"ok": True})

    async def ready(_request):
        if not server[READY_STATE_KEY].get("ready", False):
            return web.json_response({"ok": False, "ready": False}, status=503)
        return web.json_response({"ok": True, "ready": True})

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
            if isinstance(bot_data, dict):
                metrics = bot_data.get("metrics")
                if metrics is not None:
                    metrics.record_duplicate()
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
    server.router.add_get("/ready", ready)
    server.router.add_post("/webhook", webhook)
    return server


def main():
    try:
        container = build_bot_container(require_webhook_secret=True)
    except ValueError as exc:
        logger.error("Invalid configuration: %s", exc)
        sys.exit(1)

    settings = container.settings
    if settings.bot_mode != "webhook":
        logger.error("bot.webhook requires BOT_MODE=webhook (got %s)", settings.bot_mode)
        sys.exit(1)

    for warning in settings.access_policy.warnings:
        logger.warning("%s", warning)

    init_honeybadger(api_key=settings.honeybadger_api_key, environment=settings.honeybadger_environment)
    application = ApplicationBuilder().token(settings.telegram_bot_token).build()
    application.bot_data["provider"] = container.provider
    application.bot_data["settings"] = settings
    application.bot_data["cache"] = container.cache
    application.bot_data["rate_limiter"] = container.rate_limiter
    application.bot_data["metrics"] = container.metrics
    register_handlers(application)
    server = create_server(application, settings.telegram_webhook_secret)
    server[READY_STATE_KEY]["ready"] = False

    async def startup(_server):
        await application.initialize()
        await application.start()
        server[READY_STATE_KEY]["ready"] = True
        logger.info("Webhook server ready on 0.0.0.0:%s (access_mode=%s)", settings.port, settings.access_policy.mode)

    async def shutdown(_server):
        server[READY_STATE_KEY]["ready"] = False
        logger.info("Webhook server shutting down gracefully...")

    async def cleanup(_server):
        server[READY_STATE_KEY]["ready"] = False
        await application.stop()
        await application.shutdown()
        logger.info("metrics_snapshot_shutdown %s", container.metrics.snapshot())

    server.on_startup.append(startup)
    server.on_shutdown.append(shutdown)
    server.on_cleanup.append(cleanup)
    web.run_app(server, host="0.0.0.0", port=settings.port, access_log=None)


if __name__ == "__main__":
    main()
