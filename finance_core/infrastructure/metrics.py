"""Bounded-cardinality in-memory metrics registry shared across runtimes."""

from __future__ import annotations

import html
import threading
from collections import defaultdict


class MetricsRegistry:
    """Thread-safe in-memory counters with explicit scope labeling."""

    def __init__(self, scope: str = "process-local") -> None:
        self.scope = scope
        self._lock = threading.Lock()
        self._commands_total: dict[str, int] = defaultdict(int)
        self._errors_total = 0
        self._provider_errors: dict[str, int] = defaultdict(int)
        self._cache_hits = 0
        self._cache_misses = 0
        self._rate_limited_total = 0
        self._duplicates_total = 0
        self._delivery_errors_total = 0

    def record_command(self, name: str) -> None:
        with self._lock:
            self._commands_total[name] += 1

    def record_error(self) -> None:
        with self._lock:
            self._errors_total += 1

    def record_provider_error(self, provider: str) -> None:
        with self._lock:
            self._provider_errors[provider] += 1

    def record_cache_hit(self) -> None:
        with self._lock:
            self._cache_hits += 1

    def record_cache_miss(self) -> None:
        with self._lock:
            self._cache_misses += 1

    def record_rate_limited(self) -> None:
        with self._lock:
            self._rate_limited_total += 1

    def record_duplicate(self) -> None:
        with self._lock:
            self._duplicates_total += 1

    def record_delivery_error(self) -> None:
        with self._lock:
            self._delivery_errors_total += 1

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "scope": self.scope,
                "commands_total": dict(self._commands_total),
                "errors_total": self._errors_total,
                "provider_errors": dict(self._provider_errors),
                "cache_hits": self._cache_hits,
                "cache_misses": self._cache_misses,
                "rate_limited_total": self._rate_limited_total,
                "duplicates_total": self._duplicates_total,
                "delivery_errors_total": self._delivery_errors_total,
            }

    def format_stats_html(
        self,
        data: dict | None = None,
        *,
        runtime_label: str | None = None,
        title: str = "Admin stats",
    ) -> str:
        """Render bounded HTML metrics summary for /admin stats."""
        snap = data if data is not None else self.snapshot()
        scope = html.escape(str(snap.get("scope") or self.scope))
        lines = [f"📊 <b>{html.escape(title)}</b>", "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"]
        if runtime_label:
            lines.append(f"<b>Runtime:</b> {html.escape(runtime_label)} ({scope})")
        else:
            lines.append(f"<b>Scope:</b> {scope}")
        lines.append("")

        commands = snap.get("commands_total") or {}
        lines.append("<b>Commands</b>")
        if commands:
            for name in sorted(commands):
                lines.append(f"  {html.escape(str(name))}: {commands[name]}")
        else:
            lines.append("  (none yet)")

        lines.append("")
        lines.append(f"<b>Errors:</b> {snap.get('errors_total', 0)}")
        lines.append("<b>Provider errors</b>")
        providers = snap.get("provider_errors") or {}
        if providers:
            for name in sorted(providers):
                lines.append(f"  {html.escape(str(name))}: {providers[name]}")
        else:
            lines.append("  (none)")

        return "\n".join(lines)

    def reset(self) -> None:
        with self._lock:
            self._commands_total.clear()
            self._errors_total = 0
            self._provider_errors.clear()
            self._cache_hits = 0
            self._cache_misses = 0
            self._rate_limited_total = 0
            self._duplicates_total = 0
            self._delivery_errors_total = 0
