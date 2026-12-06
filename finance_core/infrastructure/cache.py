"""Bounded monotonic TTL cache with single-flight coalescing, negative caching, and stale-on-error."""

from __future__ import annotations

import asyncio
import random
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from finance_core.exceptions import ProviderError, SymbolNotFound
from finance_core.infrastructure.metrics import MetricsRegistry

T = TypeVar("T")


@dataclass
class _CacheEntry:
    value: Any
    expires_at: float
    is_negative: bool = False
    negative_exc: BaseException | None = None


class AsyncTTLCache:
    """Monotonic-clock LRU+TTL cache with single-flight request coalescing."""

    def __init__(
        self,
        *,
        maxsize: int = 200,
        default_ttl: float = 60.0,
        negative_ttl: float = 20.0,
        stale_ttl: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self.maxsize = maxsize
        self.default_ttl = default_ttl
        self.negative_ttl = negative_ttl
        self.stale_ttl = stale_ttl
        self._clock = clock
        self._metrics = metrics
        self._entries: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._in_flight: dict[str, asyncio.Future[Any]] = {}

    def clear(self) -> None:
        self._entries.clear()

    def _put(self, key: str, entry: _CacheEntry) -> None:
        self._entries[key] = entry
        self._entries.move_to_end(key)
        while len(self._entries) > self.maxsize:
            self._entries.popitem(last=False)

    async def get_or_load(
        self,
        key: str,
        loader: Callable[[], Awaitable[T]],
        *,
        ttl: float | None = None,
        cache_negative: bool = True,
        stale_transform: Callable[[T, BaseException], T] | None = None,
    ) -> T:
        now = self._clock()
        entry = self._entries.get(key)
        if entry is not None and now < entry.expires_at:
            self._entries.move_to_end(key)
            if self._metrics:
                self._metrics.record_cache_hit()
            if entry.is_negative and entry.negative_exc is not None:
                raise entry.negative_exc
            return entry.value

        # Single-flight coalescing
        existing_fut = self._in_flight.get(key)
        if existing_fut is not None:
            return await asyncio.shield(existing_fut)

        if self._metrics:
            self._metrics.record_cache_miss()

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Any] = loop.create_future()
        self._in_flight[key] = fut

        try:
            value = await loader()
            effective_ttl = self.default_ttl if ttl is None else ttl
            self._put(key, _CacheEntry(value=value, expires_at=self._clock() + effective_ttl))
            if not fut.done():
                fut.set_result(value)
            return value
        except SymbolNotFound as exc:
            if cache_negative and self.negative_ttl > 0:
                self._put(
                    key,
                    _CacheEntry(
                        value=None,
                        expires_at=self._clock() + self.negative_ttl,
                        is_negative=True,
                        negative_exc=exc,
                    ),
                )
            if not fut.done():
                fut.set_exception(exc)
                fut.exception()
            raise
        except ProviderError as exc:
            # Stale-on-error fallback if a previous non-negative value exists within stale_ttl
            if (
                entry is not None
                and not entry.is_negative
                and getattr(exc, "retryable", False)
                and stale_transform is not None
                and self._clock() < entry.expires_at + self.stale_ttl
            ):
                stale_val = stale_transform(entry.value, exc)
                if not fut.done():
                    fut.set_result(stale_val)
                return stale_val
            if not fut.done():
                fut.set_exception(exc)
                fut.exception()
            raise
        except BaseException as exc:
            if not fut.done():
                fut.set_exception(exc)
                fut.exception()
            raise
        finally:
            self._in_flight.pop(key, None)


async def retry_transient[T](
    operation: Callable[[float], Awaitable[T]],
    *,
    max_attempts: int = 2,
    initial_backoff: float = 0.5,
    total_deadline: float = 15.0,
    clock: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Retry only retryable ProviderErrors with exponential backoff, jitter, and total deadline."""
    deadline = clock() + total_deadline
    last_exc: BaseException | None = None

    for attempt in range(max_attempts):
        remaining = deadline - clock()
        if remaining <= 0:
            break
        try:
            return await operation(remaining)
        except ProviderError as exc:
            if not getattr(exc, "retryable", False):
                raise
            last_exc = exc
            if attempt >= max_attempts - 1:
                break
            retry_after = getattr(exc, "retry_after", None)
            delay = (
                float(retry_after)
                if isinstance(retry_after, (int, float)) and retry_after > 0
                else initial_backoff * (2**attempt) + random.uniform(0.0, 0.1)
            )
            remaining_after = deadline - clock()
            if delay >= remaining_after:
                break
            await sleeper(delay)

    assert last_exc is not None
    raise last_exc
