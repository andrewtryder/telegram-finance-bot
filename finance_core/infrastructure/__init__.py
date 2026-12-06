"""Infrastructure primitives: deduplication, caching, metrics, and logging."""

from .cache import AsyncTTLCache, retry_transient
from .deduplication import AcquireResult, UpdateDeduplicator, UpdateStatus
from .logging import APPROVED_LOG_EXTRAS, JsonLogFormatter, RedactingTextFormatter, configure_logging
from .metrics import MetricsRegistry

__all__ = [
    "APPROVED_LOG_EXTRAS",
    "AcquireResult",
    "AsyncTTLCache",
    "JsonLogFormatter",
    "MetricsRegistry",
    "RedactingTextFormatter",
    "UpdateDeduplicator",
    "UpdateStatus",
    "configure_logging",
    "retry_transient",
]
