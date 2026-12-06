# ADR-002: Explicit Access Modes & Fail-Closed Authorization

- **Status:** Accepted
- **Date:** 2026-12-06

## Context

Prior allowlist parsing skipped malformed `ALLOWED_CHAT_IDS` tokens or treated empty/sentinel values permissively, creating fail-open edge cases if an operator typoed a configuration variable. Additionally, `/admin stats` needed strict isolation to private chats so internal metrics would not leak into group conversations, and authorization checks had to execute prior to making external market-data API calls.

## Decision

Introduce `AccessPolicy` (`finance_core/security/access.py`) with two explicit modes controlled by `ACCESS_MODE`:

1. **`ACCESS_MODE=public`**: Explicitly allows any chat. Rate limiting (`RateLimiter`) still applies independently to protect upstream Yahoo endpoints and Worker compute budgets.
2. **`ACCESS_MODE=private`**: **Fail-closed**. Requires a non-empty, strictly parsed comma-separated list of integer chat IDs in `ALLOWED_CHAT_IDS`. Malformed tokens or empty lists raise configuration errors at startup/readiness checks and deny requests rather than failing open.
3. **Legacy Sentinel Compatibility**: If `ACCESS_MODE` is omitted and `ALLOWED_CHAT_IDS` is explicitly `"0"`, preserve public access with a deprecation warning recommending `ACCESS_MODE=public`. If `ACCESS_MODE` is omitted and `ALLOWED_CHAT_IDS` contains specific IDs, infer `private` mode and validate strictly.
4. **Admin Isolation**: `/admin stats` requires an authorized user in `ADMIN_USER_IDS` **and** a private chat (`chat_type == "private"`).

## Consequences

- Misconfigured private deployments fail cleanly at startup (`Settings`) or readiness (`GET /ready`) and never expose quotes or admin stats unexpectedly.
- Authorization runs in `CommandDispatcher` / PTB handler gates before invoking `MarketDataProvider`.
