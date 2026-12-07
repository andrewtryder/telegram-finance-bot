import logging
from functools import wraps

from telegram import Update
from telegram.ext import ContextTypes

from bot import config
from finance_core.security import AccessConfigError, RateLimiter

logger = logging.getLogger(__name__)

# Cooldown & burst rate limiter (independent of authorization; bounded memory)
COOLDOWN_SECONDS = 2.0
RATE_LIMITER = RateLimiter(user_cooldown=COOLDOWN_SECONDS)


class _RateLimiterCompat:
    """Backward-compatible proxy allowing legacy USER_COOLDOWNS.clear() calls in tests."""

    def clear(self) -> None:
        RATE_LIMITER.clear()


USER_COOLDOWNS = _RateLimiterCompat()


def command_guard(func):
    """Enforce access control and rate limiting (independently) before invoking a command."""

    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        from bot.metrics import _REGISTRY as BOT_METRICS_REGISTRY
        from bot.metrics import record_command

        message = update.effective_message
        if message is None:
            logger.warning("Ignoring %s update without an effective message", func.__name__)
            return

        bot_data = getattr(context, "bot_data", None)
        has_bot_data = isinstance(bot_data, dict)
        settings = bot_data.get("settings") if has_bot_data else None
        if settings is not None:
            policy = settings.access_policy
        else:
            try:
                policy = config.get_access_policy()
            except AccessConfigError as exc:
                logger.error("Access policy invalid during %s: %s", func.__name__, exc)
                await message.reply_text("Access denied. Bot access configuration is invalid.")
                return

        if not update.effective_chat or not update.effective_user:
            logger.warning("Ignoring %s update without effective chat or user", func.__name__)
            return

        chat_id = update.effective_chat.id
        user_id = update.effective_user.id

        # 1. Enforce access policy
        if not policy.is_chat_authorized(chat_id):
            logger.warning("Unauthorized chat attempt (chat_type=%s)", update.effective_chat.type)
            await message.reply_text("Access denied. This bot is private.")
            return

        limiter = bot_data.get("rate_limiter", RATE_LIMITER) if has_bot_data else RATE_LIMITER
        metrics = bot_data.get("metrics") if has_bot_data else None

        # 2. Enforce rate limiting independently of authorization (applies in both public & private modes)
        rate_result = limiter.check(chat_id, user_id, command=func.__name__)
        if not rate_result.allowed:
            logger.warning("Rate limit hit in chat_type=%s (%s)", update.effective_chat.type, rate_result.reason)
            if metrics is not None:
                metrics.record_rate_limited()
            else:
                BOT_METRICS_REGISTRY.record_rate_limited()
            await message.reply_text("Too many requests. Please wait a moment.")
            return

        if metrics is not None:
            metrics.record_command(func.__name__)
        else:
            record_command(func.__name__)
        return await func(update, context, *args, **kwargs)

    return wrapper
