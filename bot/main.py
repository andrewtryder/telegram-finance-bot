"""Conventional Python polling entrypoint for local/Docker development."""

import sys

from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    filters,
)

from bot.bootstrap import build_bot_container
from bot.commands import (
    _ignore_non_command_group_messages,
    admin,
    chart,
    compare,
    crypto,
    indices,
    marketcap,
    retired_command,
    search,
    setup_commands,
    start,
    stock,
    stockinfo,
    stocknews,
)
from bot.config import init_honeybadger, logger
from bot.error_handler import error_handler
from bot.metrics import snapshot

# Optional: Only ignore text/commands in groups if you didn't enable Privacy Mode
GROUP_PRIVACY_FILTER = filters.ChatType.GROUPS & ~filters.COMMAND & ~filters.Regex(r"^/")


async def post_init(application) -> None:
    webhook = await application.bot.get_webhook_info()
    if webhook.url:
        raise RuntimeError("Telegram webhook is active; remove it before starting polling")
    await setup_commands(application)


async def post_shutdown(application) -> None:
    bot_data = getattr(application, "bot_data", None)
    metrics = bot_data.get("metrics") if isinstance(bot_data, dict) else None
    data = metrics.snapshot() if metrics is not None else snapshot()
    logger.info("metrics_snapshot_shutdown %s", data)


def register_handlers(application):
    """Register the command and error handlers for any transport."""
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", start))
    application.add_handler(CommandHandler("stock", stock))
    application.add_handler(CommandHandler("crypto", crypto))
    application.add_handler(CommandHandler("search", search))
    application.add_handler(CommandHandler("stockinfo", stockinfo))
    application.add_handler(CommandHandler("stocknews", stocknews))
    application.add_handler(CommandHandler("marketcap", marketcap))
    application.add_handler(CommandHandler("compare", compare))
    application.add_handler(CommandHandler("chart", chart))
    application.add_handler(CommandHandler("admin", admin))
    application.add_handler(CommandHandler(("indices", "indicies"), indices))

    # Gracefully inform users when retired stateful commands are sent
    application.add_handler(CommandHandler(("alert", "watchlist"), retired_command))

    # Error handler
    application.add_error_handler(error_handler)

    # Groups: only respond to /commands (matches BotFather privacy mode behavior).
    application.add_handler(
        MessageHandler(GROUP_PRIVACY_FILTER, _ignore_non_command_group_messages),
        group=1,
    )


def main():
    """Start the bot in polling mode."""
    try:
        container = build_bot_container(require_webhook_secret=False)
    except ValueError as exc:
        logger.error("Invalid configuration: %s", exc)
        sys.exit(1)

    settings = container.settings
    if settings.bot_mode != "polling":
        logger.error("bot.main only supports BOT_MODE=polling (got %s)", settings.bot_mode)
        sys.exit(1)

    for warning in settings.access_policy.warnings:
        logger.warning("%s", warning)

    init_honeybadger(api_key=settings.honeybadger_api_key, environment=settings.honeybadger_environment)

    application = (
        ApplicationBuilder()
        .token(settings.telegram_bot_token)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    application.bot_data["provider"] = container.provider
    application.bot_data["settings"] = settings
    application.bot_data["cache"] = container.cache
    application.bot_data["rate_limiter"] = container.rate_limiter
    application.bot_data["metrics"] = container.metrics
    register_handlers(application)

    logger.info("Starting bot (drop_pending_updates=%s)... Waiting for commands.", settings.drop_pending_updates)
    application.run_polling(drop_pending_updates=settings.drop_pending_updates)


if __name__ == "__main__":
    main()
