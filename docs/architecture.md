# Architecture Overview

The Telegram Finance Bot uses a **hexagonal / ports-and-adapters** structure centered on one pure Python 3.12+ standard-library core (`finance_core/`) and two thin runtime adapters (`cloudflare/` and `bot/`).

## System Diagram

```mermaid
flowchart TB
    subgraph Transports["Runtime Adapters"]
        CF["cloudflare/<br/>Cloudflare Python Worker<br/>(webhook, telegram_client, bootstrap)"]
        PTB["bot/<br/>PTB + aiohttp / Polling<br/>(webhook, main, _adapter, bootstrap)"]
    end

    subgraph Core["finance_core/ (Python 3.12+ stdlib only)"]
        CFG["config.py (Settings)"]
        SEC["security/<br/>AccessPolicy · RateLimiter · redaction"]
        INFRA["infrastructure/<br/>UpdateDeduplicator · AsyncTTLCache · MetricsRegistry · logging"]
        CMD["commands/<br/>parsing · registry · CommandDispatcher"]
        SVC["services/<br/>QuoteService · ResearchService · ChartService"]
        PRES["presentation/<br/>templates · formatting · chart (PNG/zlib)"]
        DOM["domain/<br/>models · symbols · sessions · calculations"]
        PORT["providers/base.py<br/>MarketDataProvider Protocol"]
    end

    subgraph Providers["Market Data Adapters"]
        YHTTP["cloudflare/providers/yahoo_http.py<br/>(YahooHTTPProvider)"]
        YF["bot/providers/yfinance_provider.py<br/>(YFinanceProvider)"]
    end

    CF --> CMD
    CF --> SEC
    CF --> INFRA
    PTB --> CMD
    PTB --> SEC
    PTB --> INFRA
    CMD --> SVC --> PORT
    SVC --> PRES --> DOM
    CMD --> DOM
    YHTTP -. implements .-> PORT
    YF -. implements .-> PORT
    CF --> YHTTP
    PTB --> YF
    CFG --> SEC
```

## Dependency Rules

1. **`finance_core/` has zero third-party or runtime-specific imports.** It must never import `telegram`, `aiohttp`, `yfinance`, `httpx`, `cachetools`, `js`, or `pyodide`. Both Cloudflare Pyodide Workers and standard CPython containers import the exact same domain, security, formatting, chart rendering, and dispatch logic.
2. **Adapters depend inward on `finance_core/`.** `bot/` and `cloudflare/` handle runtime-specific concerns (HTTP servers, Worker `fetch()`, `python-telegram-bot` Application wiring, Yahoo HTTP vs `yfinance` calls, Telegram API delivery) and construct services via `bootstrap.py`.
3. **Cloudflare bundling uses a deterministic stage directory.** `cloudflare/build_bundle.py` (invoked by `wrangler.jsonc`) stages only `cloudflare/` and `finance_core/` into `build/cloudflare/` so Wrangler never bundles `.venv` or dev dependencies.

## Request & Webhook Lifecycle

1. **Ingress & Transport Auth:** Webhook handlers (`bot/webhook.py`, `cloudflare/webhook.py`) validate HTTP method (`POST /webhook`), path, payload size limits, valid JSON + integer `update_id`, and `X-Telegram-Bot-Api-Secret-Token` via constant-time `hmac.compare_digest`.
2. **Deduplication:** `UpdateDeduplicator` tracks `PROCESSING` / `COMPLETED` / `FAILED` states per process or Worker isolate with bounded capacity and wait timeouts so concurrent duplicates coalesce safely while failed updates remain eligible for Telegram retry.
3. **Access Control & Rate Limiting (Independent):**
   - `AccessPolicy` (`ACCESS_MODE=public|private`) authorizes chat and admin access **before** any provider network call.
   - `RateLimiter` enforces bounded per-user cooldowns and chart generation limits independently of authorization.
4. **Command Dispatch & Caching:** `CommandDispatcher` parses commands, invokes `QuoteService` / `ResearchService` / `ChartService` backed by `AsyncTTLCache` (single-flight coalescing, negative caching for `SymbolNotFound`, stale-on-error fallback for transient `ProviderError`) and renders HTML or dependency-free PNG bytes.
5. **Delivery & Error Classification:** Transient provider/Telegram errors propagate to return HTTP `503` (enabling Telegram webhook retry with exponential backoff) while terminal errors or redacted error replies fail safely without leaking secrets.

## Health & Readiness Endpoints

- `GET /health`: Lightweight liveness check returning `{"ok": true}` (`200 OK`).
- `GET /ready`: Tracks PTB `Application` lifecycle readiness; returns `200 OK` (`{"ok": true, "ready": true}`) after `Application.start()` completes and `503 Service Unavailable` (`{"ok": false, "ready": false}`) during boot or graceful shutdown. Startup `Settings` and `AccessPolicy` validation fail fast before the HTTP server binds.
