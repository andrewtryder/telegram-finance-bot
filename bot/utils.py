import asyncio
import logging
import random
from functools import wraps

from telegram import Update
from telegram.ext import ContextTypes

from bot import config
from bot.config import ALLOWED_CHAT_IDS
from finance_core.security import AccessConfigError, RateLimiter, validate_http_url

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
        from bot.metrics import record_command

        message = update.effective_message
        if message is None:
            logger.warning("Ignoring %s update without an effective message", func.__name__)
            return

        try:
            allowed_override = ALLOWED_CHAT_IDS if ALLOWED_CHAT_IDS is not config.ALLOWED_CHAT_IDS else None
            policy = config.get_access_policy(allowed_override=allowed_override)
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

        # 2. Enforce rate limiting independently of authorization (applies in both public & private modes)
        rate_result = RATE_LIMITER.check(chat_id, user_id, command=func.__name__)
        if not rate_result.allowed:
            logger.warning("Rate limit hit in chat_type=%s (%s)", update.effective_chat.type, rate_result.reason)
            await message.reply_text("Too many requests. Please wait a moment.")
            return

        record_command(func.__name__)
        return await func(update, context, *args, **kwargs)

    return wrapper


def send_action(action):
    """Sends `action` while processing func command; failures never block command execution."""

    def decorator(func):
        @wraps(func)
        async def command_func(update, context, *args, **kwargs):
            message = update.effective_message
            if message:
                try:
                    await context.bot.send_chat_action(chat_id=message.chat_id, action=action)
                except Exception as exc:
                    logger.debug("Ignoring send_chat_action failure: %s", type(exc).__name__)
            return await func(update, context, *args, **kwargs)

        return command_func

    return decorator


DIVIDER = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"


def _trend_arrow(change: float) -> str:
    """Returns a directional indicator for a price/level change."""
    if change is None:
        return "▪️"
    if change > 0:
        return "🔺"
    if change < 0:
        return "🔻"
    return "▪️"


def _format_market_time(info: dict) -> str:
    from datetime import datetime, timezone

    epoch = info.get("regularMarketTime")
    if not epoch:
        return ""
    try:
        dt = datetime.fromtimestamp(epoch, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception as e:
        logger.error(f"Error formatting time: {e}")
        return ""


def _format_large_number(num: float) -> str:
    if num is None:
        return "N/A"
    try:
        num = float(num)
        if num >= 1_000_000_000_000:
            return f"${num / 1_000_000_000_000:.2f}T"
        elif num >= 1_000_000_000:
            return f"${num / 1_000_000_000:.2f}B"
        elif num >= 1_000_000:
            return f"${num / 1_000_000:.2f}M"
        else:
            return f"${num:,.2f}"
    except (ValueError, TypeError):
        return "N/A"


def _truncate_text(text: str, max_length: int = 400) -> str:
    if not text:
        return "N/A"
    if len(text) <= max_length:
        return text
    return text[:max_length].rsplit(" ", 1)[0] + "..."


async def execute_provider_call(coro_func, *args, **kwargs):
    """
    Executes a provider-backed function with timeout and retries (with backoff/jitter).
    Attempts: 2 total (1 retry).
    """
    from bot import config

    max_attempts = 2
    last_ex = None

    for attempt in range(max_attempts):
        try:
            return await asyncio.wait_for(coro_func(*args, **kwargs), timeout=config.PROVIDER_TIMEOUT)
        except (asyncio.TimeoutError, Exception) as e:
            last_ex = e
            logger.warning(f"Provider call failed (attempt {attempt + 1}/{max_attempts}): {e}")
            if attempt < max_attempts - 1:
                sleep_time = config.INITIAL_BACKOFF * (2**attempt) + random.uniform(0, 0.1)
                await asyncio.sleep(sleep_time)

    raise last_ex


def validate_url(url: str | None) -> bool:
    return validate_http_url(url)
