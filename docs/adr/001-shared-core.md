# ADR-001: Shared Standard-Library Core (`finance_core/`)

- **Status:** Accepted
- **Date:** 2026-12-06

## Context

The bot runs in two distinct Python runtimes:
1. Cloudflare Python Workers (Pyodide runtime with strict bundle size limits and Web Fetch APIs).
2. Conventional Python 3.12+ containers (Railway / Docker / local via `python-telegram-bot`, `aiohttp`, and `yfinance`).

Previously, formatting, market-session inference, symbol normalization, command routing, and chart rendering were duplicated or partially mirrored between `bot/` and `cloudflare/`, leading to behavioral drift and subtle divergence on extended-hours edge cases and security checks.

## Decision

Extract all pure domain logic, security primitives, infrastructure algorithms (deduplication, rate limiting, bounded TTL cache, metrics, logging), HTML formatting, PNG chart rendering, service orchestration, and command dispatch into a single **100% Python 3.12+ standard-library** package: `finance_core/`.

Runtime-specific libraries remain isolated in thin adapters:
- `bot/` owns `python-telegram-bot`, `aiohttp`, `yfinance`, and `python-dotenv`.
- `cloudflare/` owns Pyodide `js.fetch`, Cloudflare Workers entrypoint routing, and raw Yahoo Finance HTTP requests (`YahooHTTPProvider`).
- `finance_core/providers/base.py` defines the `MarketDataProvider` protocol implemented by both `YFinanceProvider` and `YahooHTTPProvider`.

## Consequences

- Zero extra package dependencies in Cloudflare Workers bundles (`cloudflare/build_bundle.py` copies `finance_core/` + `cloudflare/` cleanly into `build/cloudflare/`).
- Runtime parity between Cloudflare and Railway/local is enforced directly via contract and parity tests (`tests/contract/`).
- `mypy finance_core/` type-checks the entire core independently of third-party stub availability.
