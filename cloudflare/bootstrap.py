"""Per-isolate composition root for Cloudflare Python Worker deployments."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cloudflare.providers import YahooHTTPProvider
from finance_core.config import Settings
from finance_core.infrastructure import AsyncTTLCache, MetricsRegistry
from finance_core.security import RateLimiter


@dataclass
class CloudflareContainer:
    settings: Settings
    provider: YahooHTTPProvider
    cache: AsyncTTLCache
    rate_limiter: RateLimiter
    metrics: MetricsRegistry


def build_cloudflare_container(
    env: Any,
    *,
    fetcher: Any,
    rate_limiter: RateLimiter,
    metrics: MetricsRegistry,
) -> CloudflareContainer:
    """Validate Worker env bindings into Settings and wire isolate dependencies."""
    settings = Settings.from_mapping(env, require_token=True, require_webhook_secret=True)
    cache = AsyncTTLCache(
        maxsize=settings.cache_maxsize,
        default_ttl=settings.cache_ttl_seconds,
        metrics=metrics,
    )
    provider = YahooHTTPProvider(
        fetcher=fetcher,
        timeout=settings.provider_timeout,
        initial_backoff=settings.initial_backoff,
        max_attempts=settings.max_attempts,
    )
    return CloudflareContainer(
        settings=settings,
        provider=provider,
        cache=cache,
        rate_limiter=rate_limiter,
        metrics=metrics,
    )
