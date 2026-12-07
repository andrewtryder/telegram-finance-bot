<!-- OpenGraph / Social Preview -->
<meta property="og:title" content="Telegram Financial Bot" />
<meta property="og:description" content="A lightweight, stateless Telegram bot for stock quotes with pre-market and after-hours pricing, market indices, crypto, and charts." />
<meta property="og:image" content="https://raw.githubusercontent.com/andrewtryder/telegram-finance-bot/main/docs/screenshot.png" />
<meta property="og:type" content="website" />
<meta property="og:url" content="https://github.com/andrewtryder/telegram-finance-bot" />

# Telegram Financial Bot

[![CI/CD Pipeline](https://github.com/andrewtryder/telegram-finance-bot/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/andrewtryder/telegram-finance-bot/actions/workflows/ci-cd.yml)
[![License](https://img.shields.io/github/license/andrewtryder/telegram-finance-bot)](https://github.com/andrewtryder/telegram-finance-bot/blob/main/LICENSE)

A fast, lightweight, and completely **stateless** Telegram finance bot providing real-time and extended-hours stock quotes, major market indices, U.S. market futures, cryptocurrency quotes, symbol search, company fundamentals, news, and charts.

Built around a shared Python 3.12+ standard-library core (`finance_core/`) with thin runtime adapters for **Railway / Docker / local** (`bot/`, webhook by default via `python -m bot.webhook`, or polling via `python -m bot.main`) and an optional **Cloudflare Workers Free** deployment (`cloudflare/`). See [`docs/architecture.md`](docs/architecture.md) for architecture details.

![Telegram Financial Bot in action](https://raw.githubusercontent.com/andrewtryder/telegram-finance-bot/main/docs/screenshot.png)

## Features

- `/stock AAPL` — Stock quote with **pre-market and after-hours trading**, session indicators, and timestamps
- `/crypto BTC` — 24/7 cryptocurrency quotes and trading ranges
- `/indices` — Major cash market indices (S&P 500, Dow Jones, Nasdaq) and active U.S. market futures
- `/compare AAPL MSFT` — Side-by-side quotes for 2–4 securities
- `/chart AAPL [1mo|3mo|6mo|1y]` — Dependency-free closing-price line chart PNG
- `/search Apple` — Yahoo Finance symbol lookup
- `/stockinfo AAPL` — Company profile, sector, industry, and valuation metrics
- `/stocknews AAPL` — Recent market news headlines
- `/marketcap AAPL` — Market capitalization
- `/admin stats` — In-memory command and error statistics (authorized admins only)

> [!NOTE]
> Persistent watchlists and price alerts have been retired to keep the bot completely stateless, instant, and free of database requirements. Historical data on previously used external databases (D1 or Railway SQLite volumes) is not automatically deleted and remains safely preserved externally until manually removed by the owner.

---

## Deployment Matrix

The bot is entirely stateless and requires **no database, no persistent volumes, no cron jobs, and no background workers**:

| Target | Transport | Database | Role | Notes |
|---|:---:|:---:|:---:|---|
| **Railway (Standard or Serverless)** | Webhook | None | **Primary Production** | Automatic GitHub `main` deploys (`python -m bot.webhook`, `BOT_MODE=webhook`). Free-tier profile: single replica, US East, App Sleeping enabled. |
| **Cloudflare Workers** | Webhook | None | Optional Alternative | Zero cost on Workers Free tier. Ephemeral Python serverless handler (`cloudflare/worker.py`). |
| **Railway** | Polling | None | Supported (Not Recommended) | Requires an always-on persistent process (`BOT_MODE=polling`, 1 replica, higher cost). |
| **Local / Docker** | Webhook | None | Supported (Dev) | For local webhook testing via an HTTPS tunnel (e.g. ngrok or Cloudflare Tunnel). |
| **Local / Dev** | Polling | None | Supported (Dev) | Fastest way to run locally (`BOT_MODE=polling`) without public HTTPS URLs or tunnels. |

> [!TIP]
> 📖 **Comprehensive Deployment & Migration Guide:**  
> For complete step-by-step setup instructions, switching procedures, rollback plans, and troubleshooting for every mode, refer to [**`docs/deployment-modes.md`**](docs/deployment-modes.md).

---

## Extended-Hours Pricing (Pre-Market & After-Hours)

The bot provides extended-hours pricing whenever the market data provider makes it available:

- **Pre-Market:** Displays active pre-market prices (~4:00 AM–9:30 AM ET). Price change and percentage are calculated against the previous regular-session close.
- **Regular Session:** Displays live regular prices (~9:30 AM–4:00 PM ET) prominently with day range, 52-week range, volume, and open/close levels.
- **After-Hours:** Displays active post-market prices (~4:00 PM–8:00 PM ET). Price change and percentage are calculated against the most recent completed regular close.
- **Market Closed / Weekends:** Displays the final regular close, along with the most recent after-hours closing trade when available.
- **Anti-Stale Safeguards:** Stale pre-market trades from earlier sessions are never displayed as live quotes.
- **Cash Indices vs. Futures:** Cash indices (`^GSPC`, `^DJI`, `^IXIC`) do not have extended-hours trading and are clearly labeled as cash indices. Active U.S. index futures (`ES=F`, `NQ=F`, `YM=F`) are displayed in a separate section.
- **Cryptocurrency:** Crypto trades continuously 24/7/365 and is labeled accordingly without pre/post-market sessions.

---

## Primary Production Deployment: Railway (Webhooks)

The primary production configuration runs the stateless `aiohttp` + `python-telegram-bot` webhook server (`python -m bot.webhook`) inside the repository `Dockerfile` (`Procfile`: `web: python -m bot.webhook`).

### 1. Required & Recommended Railway Variables

Set these in Railway **Service → Variables**:

- `BOT_MODE=webhook`
- `TELEGRAM_BOT_TOKEN=<your-bot-token>`
- `TELEGRAM_WEBHOOK_SECRET=<your-webhook-secret>` (`[A-Za-z0-9_-]{1,256}`)
- `DROP_PENDING_UPDATES=false`
- `ACCESS_MODE=private` with non-empty integer `ALLOWED_CHAT_IDS=123456789,-100987654321` *(recommended for private production deployments)* — or `ACCESS_MODE=public` *(open access, rate-limited)*
- Optional: `ADMIN_USER_IDS`, `HONEYBADGER_API_KEY`, `HONEYBADGER_ENVIRONMENT=production`, `LOG_LEVEL=INFO`, `LOG_FORMAT=json`

> [!NOTE]
> Railway automatically injects `PORT` and `RAILWAY_ENVIRONMENT`. The server binds `0.0.0.0:$PORT` (default `8080`) and automatically defaults `LOG_FORMAT` to `json` when `RAILWAY_ENVIRONMENT` is set.

### 2. Deploy & Verify

1. **Automatic GitHub Deployment (Primary):** Railway is connected to the GitHub `main` branch and automatically builds and deploys the `Dockerfile` on pushes/merges to `main`. Code-only updates to an existing Railway webhook service **do not** require deleting or re-registering your Telegram webhook as long as your domain and `TELEGRAM_WEBHOOK_SECRET` stay unchanged.
   - *(Emergency Fallback Only):* GitHub Actions **Workflow Dispatch → `railway`** triggers a CLI deploy (`railway up`) without overwriting live Railway environment variables or webhook settings.
2. Verify health and readiness:
   ```bash
   curl -sS https://<your-railway-domain>.up.railway.app/health
   # {"ok": true}
   curl -sS https://<your-railway-domain>.up.railway.app/ready
   # {"ok": true, "ready": true}
   ```
3. Only if setting up a new Railway domain or changing secrets, register the webhook with Telegram:
   ```bash
   WEBHOOK_URL="https://<your-railway-domain>.up.railway.app/webhook" \
   TELEGRAM_WEBHOOK_SECRET="<your-webhook-secret>" \
     uv run python -m bot.manage_webhook register
   ```
4. Inspect webhook registration:
   ```bash
   uv run python -m bot.manage_webhook info
   ```

### 3. Railway App-Sleeping & Free-Plan Hosting Profile

The production Railway deployment uses **1 replica** (US East) with **App Sleeping / Serverless** enabled to stay within Railway's Free plan allowance ($0/month):

- **How it works:** When no requests arrive for ~5–10 minutes, Railway puts the container to sleep to reduce billable CPU/memory time.
- **Zero background traffic:** The bot has no background pollers, metrics-push loops, or alert crons while idle, allowing the container to sleep uninterrupted.
- **Cold starts:** The first Telegram request to a sleeping container may take a few seconds to wake; Telegram retries transient delivery failures automatically.

---

## Optional Alternative Deployment: Cloudflare Workers (Free)

The bot also runs as a pure Python Worker using Cloudflare's `python_workers` compatibility runtime with zero database overhead.

### 1. Prerequisites

- Node.js 22+ and `wrangler` (`npx wrangler --version`)
- A Cloudflare account

### 2. Configure Secrets

Set required secrets in Cloudflare:

```bash
npx wrangler secret put TELEGRAM_BOT_TOKEN
npx wrangler secret put TELEGRAM_WEBHOOK_SECRET
```

The webhook secret must contain 1–256 ASCII characters (`[A-Za-z0-9_-]`). Optionally set `ACCESS_MODE` (`public` or `private`), `ALLOWED_CHAT_IDS`, and `ADMIN_USER_IDS`.

For local emulation: create `.dev.vars` (never committed to git) and run `npx wrangler dev`.

### 3. Deploy Worker

Deploy to Cloudflare preserving environment variables:

```bash
npx wrangler deploy --keep-vars
```

Your Worker URL will be: `https://<worker-name>.<subdomain>.workers.dev`.

### 4. Register Telegram Webhook

```bash
export TELEGRAM_BOT_TOKEN="<bot-token>"
export TELEGRAM_WEBHOOK_SECRET="<webhook-secret>"
export WEBHOOK_URL="https://<worker-name>.<subdomain>.workers.dev/webhook"

uv run python -m bot.manage_webhook register
uv run python -m bot.manage_webhook info
```

---

## Quickstart: Local Development (Polling or Webhooks)

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token (use a separate dev bot token from production).
2. Clone repository and install dependencies with [uv](https://docs.astral.sh/uv/):
   ```bash
   uv sync --locked
   ```
3. Copy environment configuration:
   ```bash
   cp .env.example .env
   ```
4. Set `TELEGRAM_BOT_TOKEN` in `.env` and run locally in **polling mode**:
   ```bash
   BOT_MODE=polling uv run python -m bot.main
   ```
   *(Before starting a poller, ensure no webhook is active on your dev token via `uv run python -m bot.manage_webhook remove`.)*
5. Or test **local webhook mode** with an HTTPS tunnel:
   ```bash
   BOT_MODE=webhook TELEGRAM_WEBHOOK_SECRET=local-dev-secret-123 uv run python -m bot.webhook
   ```
   See [`docs/deployment-modes.md`](docs/deployment-modes.md) for tunnel setup, configuration migration, troubleshooting, and rollback procedures.

---

## Moving the Telegram Webhook Between Deployments

Use the included helper CLI (`bot.manage_webhook`) to seamlessly switch transports:

- **Check status:** `uv run python -m bot.manage_webhook info`
- **Register Cloudflare:** `WEBHOOK_URL="https://<worker>.workers.dev/webhook" TELEGRAM_WEBHOOK_SECRET="<secret>" uv run python -m bot.manage_webhook register`
- **Register Railway:** `WEBHOOK_URL="https://<railway-domain>/webhook" TELEGRAM_WEBHOOK_SECRET="<secret>" uv run python -m bot.manage_webhook register`
- **Switch to Polling:** `uv run python -m bot.manage_webhook remove`

For comprehensive migration procedures between all platforms and transports, see [**`docs/deployment-modes.md`**](docs/deployment-modes.md).

Always ensure the previous instance is stopped before starting a poller.

---

## Testing & Verification

Run linter, formatter, type check, and tests with branch coverage:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy finance_core/
uv run pytest --cov=finance_core --cov=bot --cov=cloudflare --cov-branch --cov-report=term-missing
uv lock --check
```

Validate Cloudflare Worker bundling:

```bash
npx --yes wrangler@4 deploy --dry-run
```

---

## CI/CD & Security Analysis

- **Automated Validation:** Every push and pull request runs `uv lock --check`, `ruff check`, `ruff format --check`, `mypy finance_core/`, `pytest` (with `>= 80%` branch+line coverage enforcement), `wrangler deploy --dry-run`, and a Docker build + import smoke test. Requiring `test-and-lint` via GitHub branch protection on `main` is recommended so failing changes cannot trigger automatic Railway production deploys.
- **Deployment Workflows:** Railway automatically deploys pushes/merges on `main` via its GitHub integration. Manual **Workflow Dispatch** (`none`, `railway`, or `cloudflare`) is preserved strictly for emergency CLI recovery (without overwriting Railway service variables) or optional Cloudflare Worker deploys. No credentials are committed or required for tests.
- **CodeQL Analysis:** GitHub CodeQL scans Python and GitHub Actions workflows with zero JavaScript overhead.

---

## License

This project is licensed under the [MIT License](LICENSE).
