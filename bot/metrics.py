"""In-memory usage metrics backed by finance_core.infrastructure.metrics."""

from __future__ import annotations

from finance_core.infrastructure.metrics import MetricsRegistry

_REGISTRY = MetricsRegistry(scope="process-local")


def record_command(name: str) -> None:
    _REGISTRY.record_command(name)


def record_error() -> None:
    _REGISTRY.record_error()


def record_provider_error(provider: str) -> None:
    _REGISTRY.record_provider_error(provider)


def snapshot() -> dict:
    return _REGISTRY.snapshot()


def format_stats_html(data: dict | None = None) -> str:
    """HTML summary of in-memory metrics for /admin stats."""
    return _REGISTRY.format_stats_html(data)


def reset() -> None:
    """Test helper."""
    _REGISTRY.reset()
