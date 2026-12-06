"""Bounded, monotonic-clock rate limiter independent of authorization.

Note: State is process-local (PTB) or isolate-local (Cloudflare Workers) and
does not synchronize across multiple instances or Cloudflare Worker isolates.
"""

from __future__ import annotations

import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_EXPENSIVE_COMMANDS = frozenset({"chart", "indices", "indicies"})


@dataclass(frozen=True)
class RateLimitResult:
    """Outcome of a rate-limit evaluation."""

    allowed: bool
    retry_after: float = 0.0
    reason: str = ""


class RateLimiter:
    """Bounded per-user cooldown + per-chat sliding window rate limiter."""

    def __init__(
        self,
        *,
        user_cooldown: float = 2.0,
        expensive_cooldown: float = 5.0,
        chat_limit: int = 20,
        chat_window: float = 60.0,
        max_entries: int = 10_000,
        expensive_commands: frozenset[str] = DEFAULT_EXPENSIVE_COMMANDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.user_cooldown = user_cooldown
        self.expensive_cooldown = expensive_cooldown
        self.chat_limit = chat_limit
        self.chat_window = chat_window
        self.max_entries = max_entries
        self.expensive_commands = expensive_commands
        self._clock = clock
        self._user_last: OrderedDict[tuple[int, int], float] = OrderedDict()
        self._chat_history: OrderedDict[int, deque[float]] = OrderedDict()

    def clear(self) -> None:
        self._user_last.clear()
        self._chat_history.clear()

    def check(self, chat_id: int, user_id: int | None, command: str = "") -> RateLimitResult:
        """Check and record rate-limit state for a command invocation."""
        now = self._clock()
        cmd = command.lower().lstrip("/")

        # 1. Per-chat sliding window check
        if self.chat_limit > 0 and self.chat_window > 0:
            history = self._chat_history.get(chat_id)
            if history is None:
                history = deque()
                self._chat_history[chat_id] = history
            else:
                self._chat_history.move_to_end(chat_id)

            cutoff = now - self.chat_window
            while history and history[0] <= cutoff:
                history.popleft()

            if len(history) >= self.chat_limit:
                retry_after = max(0.1, (history[0] + self.chat_window) - now)
                return RateLimitResult(allowed=False, retry_after=retry_after, reason="chat_rate_limit")

        # 2. Per-user cooldown check (stricter for expensive commands)
        cooldown = self.expensive_cooldown if cmd in self.expensive_commands else self.user_cooldown
        user_key = (chat_id, user_id) if user_id is not None else None
        if user_key is not None and cooldown > 0:
            last_time = self._user_last.get(user_key)
            if last_time is not None:
                elapsed = now - last_time
                if elapsed < cooldown:
                    return RateLimitResult(
                        allowed=False,
                        retry_after=max(0.1, cooldown - elapsed),
                        reason="user_cooldown",
                    )

        # Record accepted invocation
        if self.chat_limit > 0 and self.chat_window > 0:
            self._chat_history[chat_id].append(now)
            while len(self._chat_history) > self.max_entries:
                self._chat_history.popitem(last=False)

        if user_key is not None and cooldown > 0:
            self._user_last[user_key] = now
            self._user_last.move_to_end(user_key)
            while len(self._user_last) > self.max_entries:
                self._user_last.popitem(last=False)

        return RateLimitResult(allowed=True)
