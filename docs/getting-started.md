# Getting started

You can run this bot entirely on your own computer. A GitHub account, Railway account and Docker are not required for local polling.

## 1. Get the source and tools

- Install Python 3.12 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/).
- Download the source archive from the [latest release](https://github.com/andrewtryder/telegram-finance-bot/releases/latest) and extract it, or clone the repository if you use Git.
- Open a terminal in the project root (the folder containing `pyproject.toml` and `uv.lock`).

```bash
uv sync --locked
```

## 2. Create and configure a bot

Create a bot with Telegram's [@BotFather](https://t.me/BotFather) using `/newbot`. Keep its token private. Use a separate test bot for development if you have an existing production bot.

Copy the example environment file:

```bash
cp .env.example .env
```

On Windows PowerShell, use `Copy-Item .env.example .env`.

Edit `.env` in a text editor. For private local polling:

```dotenv
TELEGRAM_BOT_TOKEN=your_bot_token
BOT_MODE=polling
ACCESS_MODE=private
ALLOWED_CHAT_IDS=123456789
DROP_PENDING_UPDATES=false
```

Replace the example ID with your actual Telegram chat ID (group IDs are often negative). One way to find your private chat ID is to message a **new, unused** development bot, then inspect the `chat.id` in a Telegram Bot API `getUpdates` response using a trusted local client. Do not use this method against a bot already receiving updates by webhook or another poller. Never share the token or paste a token-bearing API URL into a public place.

To intentionally allow everyone, use `ACCESS_MODE=public` and leave `ALLOWED_CHAT_IDS` empty. Optional `ADMIN_USER_IDS` enables `/admin stats` for listed Telegram user IDs in private chats only.

See [.env.example](../.env.example) for all optional cache, provider, logging and rate-limit settings. Do not commit `.env`.

## 3. Run locally (polling)

```bash
uv run --locked python -m bot.main
```

Send `/start` to the bot in Telegram. Stop the program with Ctrl+C.

If your **development** token already has a webhook, inspect it first with `uv run python -m bot.manage_webhook info`. Remove it only if you intend to switch that bot to polling (`uv run python -m bot.manage_webhook remove`). Never remove your live production webhook just to run a local test.

## Local webhook mode

For testing the same transport as Railway, set `BOT_MODE=webhook` in `.env` and create a random `TELEGRAM_WEBHOOK_SECRET` (1–256 characters from A–Z, a–z, 0–9, underscore or hyphen). For example, generate a secret locally with:

```bash
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Start the server:

```bash
uv run --locked python -m bot.webhook
```

It listens on port 8080 by default. Check `http://localhost:8080/health` and `http://localhost:8080/ready`. To receive actual Telegram updates, expose that port using a trusted HTTPS tunnel, set `WEBHOOK_URL` to the tunnel's HTTPS URL ending in `/webhook` in `.env`, and run:

```bash
uv run python -m bot.manage_webhook register
uv run python -m bot.manage_webhook info
```

Use your dev token only. See [local webhook tunnel setup and migration](deployment-modes.md#5-local-development--testing).

## Run with Docker

Docker is optional. Build the included Dockerfile and run the image using your local environment file:

```bash
docker build -t telegram-finance-bot:local .
docker run --rm --env-file .env -e BOT_MODE=polling telegram-finance-bot:local
```

For webhook testing, set the webhook secret in `.env` and run:

```bash
docker run --rm --env-file .env -e BOT_MODE=webhook -e PORT=8080 -p 127.0.0.1:8080:8080 telegram-finance-bot:local
```

Use the HTTPS tunnel and registration procedure above for Telegram access. Never bake credentials into the image.

## Development checks

Run these from the project root before changing or deploying code:

```bash
uv sync --locked
uv lock --check
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy finance_core/
uv run --frozen pytest tests/ --cov=finance_core --cov=bot --cov=cloudflare --cov-branch --cov-fail-under=80
```

For Cloudflare packaging validation, install Node.js 22+ and run `npx --yes wrangler@4.171.0 deploy --dry-run`. For container validation, build the Dockerfile and smoke-test imports. Neither requires a production bot token.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for contribution conventions and [architecture.md](architecture.md) for the design.

Ready to host your bot? See [Deploy on Railway](railway.md).
