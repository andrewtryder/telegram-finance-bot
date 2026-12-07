# Telegram Finance Bot

[![CI/CD](https://github.com/andrewtryder/telegram-finance-bot/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/andrewtryder/telegram-finance-bot/actions/workflows/ci-cd.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Get stock prices, crypto quotes, market indices, company news and charts right in Telegram.

Run your own bot on your computer, in Docker, or on Railway. Cloudflare Workers is also supported. No database, persistent storage or separate market-data API key is required. Market data comes from Yahoo Finance and may be delayed or unavailable.

![Telegram Finance Bot screenshot](docs/screenshot.png)

## Try these commands

| Command | What it does |
| --- | --- |
| `/start` or `/help` | Show available commands |
| `/stock AAPL` | Stock quote, including extended hours when available |
| `/crypto BTC` | Cryptocurrency quote |
| `/indices` | Market indices and US index futures |
| `/compare AAPL MSFT` | Compare up to four symbols |
| `/chart AAPL 1mo` | Historical price chart |
| `/search Apple` | Find a ticker |
| `/stockinfo AAPL` | Company information |
| `/stocknews AAPL` | Recent news |
| `/marketcap AAPL` | Market capitalization |

## Run on your computer

You need Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/) and a bot token from [@BotFather](https://t.me/BotFather).

Download and extract the [latest release source](https://github.com/andrewtryder/telegram-finance-bot/releases/latest), or clone the repository. Open a terminal in the extracted project directory:

```bash
uv sync --locked
cp .env.example .env
```

Edit `.env`: set your bot token, `BOT_MODE=polling`, `ACCESS_MODE=private` and your Telegram chat ID in `ALLOWED_CHAT_IDS`. For an intentionally public bot, use `ACCESS_MODE=public` instead.

```bash
uv run --locked python -m bot.main
```

Open Telegram and send `/start` to your bot. Use a separate development bot token if you already have a production webhook; polling and webhooks cannot share the same token at the same time.

See [Getting started](docs/getting-started.md) for chat IDs, Windows instructions, Docker and local webhook testing.

## Deploy on Railway

**GitHub is optional.** You can upload the source directly from your computer using the [Railway CLI](https://docs.railway.com/cli), or connect your own repository for automatic deployments.

1. Create or select a Railway service and configure its variables.
2. In the project directory, run `railway login`, `railway link`, then `railway up`.
3. Generate a public HTTPS domain and register your Telegram webhook once.

Follow the [Railway deployment guide](docs/railway.md) for exact setup, secret handling, health checks and future updates. Use webhook mode, one replica and App Sleeping for low resource consumption; actual costs depend on your plan and usage.

## Documentation

| Guide | What's inside |
| --- | --- |
| [Getting started](docs/getting-started.md) | Local polling, Docker, local webhooks and configuration |
| [Railway deployment](docs/railway.md) | Direct CLI uploads or optional GitHub auto-deploys |
| [Deployment modes](docs/deployment-modes.md) | Cloudflare Workers, switching hosts, troubleshooting and rollback |
| [Market data](docs/market-data.md) | Extended hours, data limitations and command details |
| [Architecture](docs/architecture.md) | Shared core and runtime adapters |
| [Contributing](CONTRIBUTING.md) · [Development checks](docs/getting-started.md#development-checks) | Tests, linting and code contributions |
| [Releases](docs/release.md) · [Changelog](CHANGELOG.md) | Versioning and changes |
| [Security](SECURITY.md) | Reporting vulnerabilities |

Licensed under the [MIT License](LICENSE).
