"""Cancellation-safe, bounded, best-effort webhook update deduplication.

Note: Process-local / isolate-local deduplication provides best-effort duplicate
suppression within a single process or Cloudflare Worker isolate. It does not
provide cross-instance or cross-isolate exactly-once guarantees.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum


class UpdateStatus(str, Enum):
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class AcquireResult(str, Enum):
    PROCEED = "PROCEED"
    DUPLICATE_COMPLETED = "DUPLICATE_COMPLETED"
    DUPLICATE_FAILED = "DUPLICATE_FAILED"
    DUPLICATE_TIMEOUT = "DUPLICATE_TIMEOUT"


@dataclass
class _InFlightEntry:
    event: asyncio.Event = field(default_factory=asyncio.Event)
    status: UpdateStatus = UpdateStatus.PROCESSING


class UpdateDeduplicator:
    """Bounded async update deduplicator with in-flight coalescing and wait timeouts."""

    def __init__(self, max_completed: int = 10_000, wait_timeout: float = 15.0) -> None:
        if max_completed < 1:
            raise ValueError("max_completed must be >= 1")
        if wait_timeout <= 0:
            raise ValueError("wait_timeout must be > 0")
        self.max_completed = max_completed
        self.wait_timeout = wait_timeout
        self._lock = asyncio.Lock()
        self._completed: OrderedDict[int, None] = OrderedDict()
        self._in_flight: dict[int, _InFlightEntry] = {}

    @property
    def completed(self) -> OrderedDict[int, None]:
        return self._completed

    @property
    def in_flight_count(self) -> int:
        return len(self._in_flight)

    @property
    def completed_count(self) -> int:
        return len(self._completed)

    def clear(self) -> None:
        self._completed.clear()
        for entry in list(self._in_flight.values()):
            entry.status = UpdateStatus.FAILED
            entry.event.set()
        self._in_flight.clear()

    async def acquire(self, update_id: int) -> AcquireResult:
        """Acquire processing rights for update_id, or wait for an active primary request."""
        async with self._lock:
            if update_id in self._completed:
                self._completed.move_to_end(update_id)
                return AcquireResult.DUPLICATE_COMPLETED
            entry = self._in_flight.get(update_id)
            if entry is None:
                self._in_flight[update_id] = _InFlightEntry()
                return AcquireResult.PROCEED

        try:
            await asyncio.wait_for(entry.event.wait(), timeout=self.wait_timeout)
        except TimeoutError:
            return AcquireResult.DUPLICATE_TIMEOUT

        if entry.status == UpdateStatus.COMPLETED:
            return AcquireResult.DUPLICATE_COMPLETED
        return AcquireResult.DUPLICATE_FAILED

    async def complete(self, update_id: int) -> None:
        """Mark update_id as completed, cache it, and wake any waiting duplicates."""
        async with self._lock:
            entry = self._in_flight.pop(update_id, None)
            self._completed[update_id] = None
            self._completed.move_to_end(update_id)
            while len(self._completed) > self.max_completed:
                self._completed.popitem(last=False)
            if entry is not None:
                entry.status = UpdateStatus.COMPLETED
                entry.event.set()

    async def fail(self, update_id: int) -> None:
        """Mark update_id as failed without caching completion, waking waiting duplicates."""
        async with self._lock:
            entry = self._in_flight.pop(update_id, None)
            if entry is not None:
                entry.status = UpdateStatus.FAILED
                entry.event.set()
