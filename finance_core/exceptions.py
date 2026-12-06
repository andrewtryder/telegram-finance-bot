"""Classified provider exception hierarchy shared across runtimes."""

from __future__ import annotations


class ProviderError(RuntimeError):
    """Base error for upstream market-data provider failures."""

    retryable: bool = False


class ProviderUnavailable(ProviderError):
    """Transient upstream outage, timeout, or HTTP 5xx response."""

    retryable = True


class ProviderRateLimited(ProviderError):
    """Upstream rate-limit rejection (HTTP 429)."""

    retryable = True

    def __init__(self, message: str = "Provider rate limit exceeded", *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class SymbolNotFound(ProviderError):
    """Confirmed unknown or delisted market symbol."""

    retryable = False


class InvalidProviderResponse(ProviderError):
    """Malformed, unparseable, or structurally invalid upstream payload."""

    retryable = False
