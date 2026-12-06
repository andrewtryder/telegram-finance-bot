"""PTB error handler with secret redaction and privacy-safe Honeybadger reporting."""

from __future__ import annotations

import os

from telegram import Update
from telegram.error import Conflict, NetworkError, RetryAfter
from telegram.ext import ContextTypes

from bot.config import (
    HONEYBADGER_API_KEY,
    TELEGRAM_BOT_TOKEN,
    is_network_timeout,
    logger,
    notify_honeybadger,
)
from bot.metrics import record_error
from finance_core.security import redact_secrets


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log unexpected exceptions with redacted secrets and reply with a generic safe message."""
    if isinstance(context.error, Conflict):
        logger.warning(
            "Telegram Conflict: another getUpdates poller is using this bot token. Ensure only one instance is running."
        )
        return

    bot_data = getattr(context, "bot_data", None)
    secret_candidates: list[str | None] = [
        TELEGRAM_BOT_TOKEN,
        HONEYBADGER_API_KEY,
        os.getenv("TELEGRAM_WEBHOOK_SECRET"),
    ]
    if isinstance(bot_data, dict):
        settings = bot_data.get("settings")
        if settings is not None:
            secret_candidates.extend(
                [
                    getattr(settings, "telegram_bot_token", None),
                    getattr(settings, "honeybadger_api_key", None),
                    getattr(settings, "telegram_webhook_secret", None),
                ]
            )
    secrets = tuple(secret_candidates)
    failures = bot_data.get("_update_failures") if isinstance(bot_data, dict) else None

    def _mark_transient_failure() -> None:
        if isinstance(update, Update) and isinstance(failures, set):
            failures.add(update.update_id)

    if is_network_timeout(context.error):
        _mark_transient_failure()
        logger.warning(
            "Telegram network timeout encountered: %s",
            redact_secrets(str(context.error), secrets),
        )
        return

    if isinstance(context.error, (NetworkError, RetryAfter)):
        _mark_transient_failure()

    metrics = bot_data.get("metrics") if isinstance(bot_data, dict) else None
    if metrics is not None:
        metrics.record_error()
    else:
        record_error()
    logger.error(
        "Exception occurred while handling an update: %s",
        redact_secrets(str(context.error), secrets) if context.error else "unknown",
    )

    hb_context: dict[str, str] = {}
    if isinstance(update, Update):
        if update.effective_chat:
            hb_context["chat_type"] = str(update.effective_chat.type)
        if update.effective_message and update.effective_message.text:
            raw_text = update.effective_message.text.strip()
            if raw_text.startswith("/"):
                hb_context["command"] = raw_text.split()[0].split("@")[0][:32]

    notify_honeybadger(context.error, **hb_context)

    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text("An unexpected error occurred. Please try again later.")
        except Exception as exc:
            _mark_transient_failure()
            logger.error("Failed to send error message to user: %s", redact_secrets(str(exc), secrets))
