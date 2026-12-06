"""Infrastructure primitives: deduplication, caching, metrics, and logging."""

from .deduplication import AcquireResult, UpdateDeduplicator, UpdateStatus

__all__ = [
    "AcquireResult",
    "UpdateDeduplicator",
    "UpdateStatus",
]
