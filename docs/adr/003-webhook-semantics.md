# ADR-003: Stateless Webhook Delivery Semantics & Best-Effort Deduplication

- **Status:** Accepted
- **Date:** 2026-12-06

## Context

The project requires a strictly stateless architecture without PostgreSQL, Redis, D1, or persistent storage. At the same time, Telegram webhooks can resend identical `update_id` payloads concurrently or after slow upstream fetches, while transient network failures or invalid payloads require explicit HTTP status semantics.

## Decision

1. **Constant-Time Secret Validation & Input Bounds:** Both `bot/webhook.py` and `cloudflare/webhook.py` validate `X-Telegram-Bot-Api-Secret-Token` with `hmac.compare_digest`, reject non-POST/wrong-path requests (`404`/`405`), enforce request body limits (`413`), and validate JSON objects with integer `update_id` (`400`).
2. **State-Tracked In-Memory Deduplication (`UpdateDeduplicator`):**
   - Tracks in-flight `update_id` entries (`PROCESSING`) with an `asyncio.Event` and bounded `wait_timeout` so concurrent duplicate requests wait without deadlocking.
   - Marks finished updates `COMPLETED` (bounded LRU eviction) so subsequent duplicate deliveries return `200 OK` without re-executing commands.
   - Marks failed or cancelled processing `FAILED` (without storing it in `COMPLETED`), allowing subsequent Telegram webhook retries to re-attempt delivery.
3. **Explicit HTTP Failure Semantics:**
   - Invalid/malformed requests (`400`/`403`/`413`) and completed duplicates (`200`) do not re-trigger work.
   - Retryable Telegram delivery errors or transient upstream failures return `503 Service Unavailable` so Telegram backs off and retries instead of silently dropping updates.

## Consequences

- Because no external coordination store exists, deduplication and cooldown rate limiting remain **process-local** (Railway/Docker) or **isolate-local** (Cloudflare Workers) and do not span multiple replicas, isolates, or cold restarts.
- Commands remain read-only market lookups, making rare cross-isolate retries idempotent for users.
