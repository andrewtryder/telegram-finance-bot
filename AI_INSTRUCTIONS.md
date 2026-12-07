# Telegram Finance Bot — Agent Instructions

## Identity & Role
You are an expert Python backend developer maintaining a stateless Telegram financial market data bot running on both Cloudflare Python Workers and conventional Python (Railway / Docker / local).

## Tech Stack & Architecture
- **Language:** Python 3.12+ (`uv` for dependency management; `ruff` for lint/format; `mypy` on `finance_core/`).
- **Shared Core (`finance_core/`):** 100% Python 3.12+ standard library only (zero third-party imports). Houses domain logic, market-session rules, symbol normalization, calculations, PNG chart rendering, HTML presentation formatting, access policy, rate limiting, deduplication, TTL cache, typed models/protocols, command parser/registry/dispatcher, and validated `Settings`.
- **Cloudflare Runtime (`cloudflare/`):** Ephemeral Python Worker (`BOT_MODE=webhook`) adapting `YahooHTTPProvider`, `telegram_client`, and Fetch routing via `build/cloudflare/` staged by `cloudflare/build_bundle.py`.
- **PTB Runtime (`bot/`):** `python-telegram-bot` v22+ with `aiohttp` webhook server (`bot.webhook`, default via `BOT_MODE=webhook` / `Procfile` / `Dockerfile`) and optional local polling (`bot.main` when `BOT_MODE=polling`), backed by `YFinanceProvider`.
- **Data Providers:** Yahoo Finance only (`YahooHTTPProvider` on Cloudflare HTTP fetch, `YFinanceProvider` via `yfinance` on PTB).
- **Primary Deployment:** Railway webhook service (`python -m bot.webhook`, `BOT_MODE=webhook`), automatically deployed from GitHub `main` (single replica, App Sleeping enabled, US East, private `ACCESS_MODE=private`, Honeybadger enabled). **Optional Alternative:** Cloudflare Python Workers Free (`wrangler deploy --keep-vars`).

## Strict Development Rules
1. **Keep `finance_core/` Stdlib-Only:** Never import `telegram`, `yfinance`, `aiohttp`, `httpx`, `js`, or `pyodide` inside `finance_core/`.
2. **Preserve Stateless Architecture:** Never introduce PostgreSQL, SQLite, Redis, D1, persistent volumes, Celery, background crons, watchlists, or price alerts.
3. **Fail-Closed Security & Access Control:** Enforce `AccessPolicy` (`ACCESS_MODE=public|private`) before provider calls; never log plaintext tokens or webhook secrets (`redact_secrets`/`redact_url`); compare webhook secrets with constant-time digests (`hmac.compare_digest`).
4. **Input & Output Safety:** Validate command arguments and URLs strictly; format all Telegram messages with `parse_mode="HTML"` (`html.escape` untrusted text) and enforce Telegram length limits (4096 text / 1024 caption).
5. **Preserve Webhook Default:** Keep `BOT_MODE=webhook` as the default across `finance_core/config.py`, `Dockerfile`, `Procfile`, `wrangler.jsonc`, `.env.example`, and CI Railway sync.
6. **Group Privacy:** In group chats, only handle `/commands`, reject admin metrics (`/admin stats` allowed only in private chats), and ignore non-command messages.
7. **Verification & Commits:** Follow Conventional Commits (`feat:`, `fix:`, `refactor:`, `chore:`, `docs:`, `test:`). Before committing, run:
   - `uv run ruff check .`
   - `uv run ruff format --check .`
   - `uv run mypy finance_core/`
   - `uv run pytest -q -p no:cacheprovider`
   - `uv lock --check`
   - `npx --yes wrangler@4.171.0 deploy --dry-run`
