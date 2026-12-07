# Commands and market data

The bot retrieves market data from Yahoo Finance. No separate market-data API key is required. Quotes may be delayed or incomplete; the bot is not an exchange-grade real-time feed and should not be relied on for trading execution.

## Commands

| Command | Description |
| --- | --- |
| `/start`, `/help` | Welcome and command reference |
| `/stock AAPL` | Stock quote, range, volume and session information when available |
| `/crypto BTC` | Cryptocurrency quote; supports recognized crypto pairs |
| `/indices` | Major market indices and US index futures |
| `/compare AAPL MSFT` | Compact quotes for two to four securities |
| `/chart AAPL 1mo` | Historical closing-price PNG chart; periods: 1mo, 3mo, 6mo, 1y |
| `/search Apple` | Search for a symbol |
| `/stockinfo AAPL` | Company profile and available fundamentals |
| `/stocknews AAPL` | Recent headlines and links |
| `/marketcap AAPL` | Available market capitalization |
| `/admin stats` | Process-local counters, authorized admins in private chats only |

The legacy watchlist and price-alert features are retired; the bot requires no database.

## Understanding stock sessions

Typical US equity market hours (Eastern time) are pre-market 4:00–9:30 AM, regular 9:30 AM–4:00 PM, and after-hours 4:00–8:00 PM. Actual sessions depend on the venue, date, holidays, early closures and data provider.

- Pre-market moves are measured against the previous regular close.
- After-hours moves are measured against the most recent regular close.
- When closed, the bot may show the last regular close and a recent after-hours observation if available.
- Extended-hours freshness checks help avoid presenting old trades as current.
- Cash indices are distinct from their associated futures. Futures have their own session schedules.
- Crypto markets generally operate continuously; the bot does not label them with stock pre/post-market sessions.

Prices and changes depend on available provider data and timestamps. Missing data is not necessarily zero. Cache hits may return recent observations; check timestamps and currency when comparing values.

See [architecture](architecture.md) for provider and caching details and [deployment troubleshooting](deployment-modes.md#9-troubleshooting--common-errors) for connectivity problems.
