# Deploy on Railway

Railway is the recommended production host for this bot's Telegram webhook mode. **You do not need a GitHub account, fork, GitHub Actions, or a connected repository to deploy from local source.** Choose either direct CLI deployment or optional GitHub automation.

## Before you begin

- Obtain the project source from a [release archive](https://github.com/andrewtryder/telegram-finance-bot/releases/latest), a Git checkout, or a source directory supplied to you.
- Create your bot with [@BotFather](https://t.me/BotFather).
- Create or sign in to a [Railway account](https://railway.com/).
- For local source uploads, install the [Railway CLI](https://docs.railway.com/cli).
- For local tests and webhook management, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.12+.

## 1. Set up your Railway service

In Railway, create a project and an empty service in the production environment, or select your existing bot service. Do not create a second service when updating an existing deployment.

In **Service → Variables**, configure:

| Variable | Value |
| --- | --- |
| `BOT_MODE` | `webhook` |
| `TELEGRAM_BOT_TOKEN` | Your bot token |
| `TELEGRAM_WEBHOOK_SECRET` | A random secret (see below) |
| `ACCESS_MODE` | `private` (recommended) |
| `ALLOWED_CHAT_IDS` | Your authorized chat IDs, comma-separated |
| `DROP_PENDING_UPDATES` | `false` |

For an intentionally public bot, use `ACCESS_MODE=public` and omit the allowlist. `ADMIN_USER_IDS` and Honeybadger configuration are optional. See [.env.example](../.env.example) for details. Railway injects the HTTP port; do not hardcode it in service settings.

Generate a webhook secret locally with `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"` (or another secure generator). Enter it in Railway Variables, not in source code. Keep the existing secret when upgrading a working service.

## 2. Choose a deployment method

### A. Direct deployment from your machine (no GitHub required)

From the project root (the directory containing the Dockerfile and uv.lock):

```bash
railway login
railway link
railway status
```

Select the correct project, production environment and existing service when prompted. Verify the linked target before uploading.

Run the [local validation checks](getting-started.md#development-checks). Then deploy:

```bash
railway up
```

This uploads local source to the selected Railway service and builds it using the included Dockerfile. A Git remote or GitHub account is not needed. The repository includes both `.railwayignore` and `.dockerignore` so local `.env` files, virtual environments, caches, and non-runtime directories are excluded even when uploading from an extracted archive without `.git`. Still inspect the source directory for secrets before uploading, avoid `--no-gitignore` unless intentionally overriding ignore rules, and keep secrets in Railway Variables rather than the upload. The Dockerfile starts `python -m bot.webhook` when `BOT_MODE=webhook`.

Check the deployment and logs:

```bash
railway deployment list
railway logs
```

See Railway's [CLI deployment guide](https://docs.railway.com/cli/deploying) for more options. You can repeat `railway up` after validating future local changes. A CLI upload does not require publishing a new GitHub release.

### B. Automatic GitHub deployment (optional)

If you maintain your own GitHub repository, connect that repository to the Railway service under **Settings → Source** and select the desired branch, typically `main`. Railway builds that branch when automatic deployments are enabled.

Consider enabling [Wait for CI](https://docs.railway.com/deployments/github-autodeploys) and requiring passing checks before merging. Do not enable GitHub auto-deploys if you prefer complete manual control of local uploads. If using both workflows, remember a later GitHub deployment can replace a CLI-uploaded build; choose one normal release path.

The upstream repository's manual GitHub Actions workflow is an optional recovery path for its maintainers, not a requirement to self-host.

## 3. Configure the public URL and health check

In the service's Networking settings, generate an HTTPS domain if you do not already have one. Keep the existing domain on upgrades. Set the Railway health-check path to `/health`.

Replace the example hostname below with your actual domain:

```bash
curl -fsS https://your-service.up.railway.app/health
curl -fsS https://your-service.up.railway.app/ready
```

Expected: `{"ok":true}` and `{"ok":true,"ready":true}` respectively (HTTP 200 after startup).

## 4. Register the Telegram webhook once

Run the webhook management helper from your local project directory. Set the following in your local untracked `.env` (for this bot), keeping the token and secret identical to the Railway values:

```dotenv
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_WEBHOOK_SECRET=your_matching_secret
WEBHOOK_URL=https://your-service.up.railway.app/webhook
```

```bash
uv sync --locked
uv run python -m bot.manage_webhook register
uv run python -m bot.manage_webhook info
```

Check the reported webhook URL and pending update count, then send `/start`, `/stock AAPL` and `/chart AAPL` in an authorized Telegram chat.

Only register when first setting up the bot or intentionally changing its webhook URL or secret. For ordinary code updates, keep the registration unchanged. The helper preserves pending updates by default. Do not run a poller with the same bot token.

## 5. Keep resource usage low

- Use webhook mode, one replica and App Sleeping (Serverless), where available.
- Avoid external uptime pings, background polling and unnecessary services.
- No database or persistent volume is required.
- Allow for a cold start on the first request after sleeping.
- Check Railway's [current pricing](https://railway.com/pricing) and your usage dashboard. Staying inside a free allowance depends on actual usage and plan limits; free hosting is not guaranteed.

## 6. Update or roll back

For CLI deployments, validate the desired source locally, confirm the linked service with `railway status`, and run `railway up` again. For GitHub deployments, merge validated changes to the connected branch. Do not run both deployment methods for the same release.

After each deploy, inspect Railway status and logs, verify both endpoints and test the bot. If a deployment fails, use Railway's previous healthy deployment rollback when available, or upload the source from a known-good release. Preserve the existing domain, secrets and Telegram webhook.

For advanced migration, polling deployments, Cloudflare and troubleshooting, see [Deployment modes](deployment-modes.md).
