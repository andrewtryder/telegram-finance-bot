"""Infrastructure primitives: deduplication, caching, metrics, and logging."""

from .deduplication import AcquireResult, UpdateDeduplicator, UpdateStatus
from .metrics import MetricsRegistry

__all__ = [
    "AcquireResult",
    "MetricsRegistry",
    "UpdateDeduplicator",
    "UpdateStatus",
]
