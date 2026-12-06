"""Composition root for conventional Python (webhook and polling) deployments."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import find_dotenv, load_dotenv

from bot.providers import YFinanceProvider
from finance_core.config import Settings
from finance_core.infrastructure import AsyncTTLCache, MetricsRegistry, configure_logging
from finance_core.security import RateLimiter


@dataclass
class BotContainer:
    settings: Settings
    provider: YFinanceProvider
    cache: AsyncTTLCache
    rate_limiter: RateLimiter
    metrics: MetricsRegistry


def build_bot_container(*, require_webhook_secret: bool = False) -> BotContainer:
    """Load .env, validate Settings, configure logging/Honeybadger, and wire dependencies."""
    dotenv_path = find_dotenv(usecwd=True)
    if dotenv_path:
        load_dotenv(dotenv_path=dotenv_path)
    settings = Settings.from_mapping(
        os.environ,
        require_token=True,
        require_webhook_secret=require_webhook_secret,
    )
    configure_logging(
        level=settings.log_level,
        log_format=settings.log_format,
        secrets=(settings.telegram_bot_token, settings.honeybadger_api_key, settings.telegram_webhook_secret),
        logger_name="bot",
    )
    metrics = MetricsRegistry(scope="process-local")
    cache = AsyncTTLCache(
        maxsize=settings.cache_maxsize,
        default_ttl=settings.cache_ttl_seconds,
        metrics=metrics,
    )
    provider = YFinanceProvider(
        timeout=settings.provider_timeout,
        initial_backoff=settings.initial_backoff,
        max_attempts=settings.max_attempts,
    )
    rate_limiter = RateLimiter(user_cooldown=settings.rate_limit_cooldown)
    return BotContainer(
        settings=settings,
        provider=provider,
        cache=cache,
        rate_limiter=rate_limiter,
        metrics=metrics,
    )
