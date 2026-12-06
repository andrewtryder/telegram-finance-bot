"""Single source of truth for supported commands, aliases, retired notices, and help text."""

from __future__ import annotations

import html
from dataclasses import dataclass

from finance_core.presentation.formatting import DIVIDER
from finance_core.presentation.templates import render_retired_notice


@dataclass(frozen=True)
class CommandSpec:
    name: str
    summary: str
    help_html: str
    aliases: tuple[str, ...] = ()
    retired: bool = False
    admin_only: bool = False
    expensive: bool = False


COMMAND_SPECS: dict[str, CommandSpec] = {
    "stock": CommandSpec(
        name="stock",
        summary="Current quote with pre/post-market",
        help_html=(
            f"<b>/stock &lt;ticker&gt;</b>\n{DIVIDER}\n"
            "Shows a quote snapshot for a stock, ETF, fund, or Yahoo Finance-compatible symbol.\n\n"
            "Examples:\n"
            "  /stock AAPL\n"
            "  /stock MSFT\n"
            "  /stock BRK.B\n"
            "  /stock ^GSPC\n\n"
            "Default output:\n"
            "  • Current price and change today\n"
            "  • Previous close and open (regular session)\n"
            "  • Day range and 52-week range\n"
            "  • Volume, average volume, and market cap\n"
            "  • Exchange, currency, and quote timestamp\n"
            "  • Pre/post-market price when fresh and available\n\n"
            "Notes:\n"
            "  Data may be delayed or unavailable for some symbols."
        ),
    ),
    "crypto": CommandSpec(
        name="crypto",
        summary="Current price of a cryptocurrency",
        help_html=(
            f"<b>/crypto &lt;symbol&gt;</b>\n{DIVIDER}\n"
            "Shows a quote snapshot for a crypto pair.\n\n"
            "Examples:\n"
            "  /crypto BTC\n"
            "  /crypto ETH\n"
            "  /crypto BTC/USD\n"
            "  /crypto SOL-USD\n\n"
            "Notes:\n"
            "  Bare symbols default to USD, so /crypto BTC means BTC-USD."
        ),
    ),
    "indices": CommandSpec(
        name="indices",
        summary="Major market indices and futures",
        aliases=("indicies",),
        expensive=True,
        help_html=(
            f"<b>/indices</b>\n{DIVIDER}\n"
            "Shows current levels and ranges of major market indices (S&P 500, Dow Jones, Nasdaq) "
            "and active U.S. futures."
        ),
    ),
    "stockinfo": CommandSpec(
        name="stockinfo",
        summary="Detailed company info",
        help_html="<b>/stockinfo &lt;ticker&gt;</b>\nFetches company profile, sector, industry, and valuation summary.",
    ),
    "stocknews": CommandSpec(
        name="stocknews",
        summary="Latest news for a stock",
        help_html="<b>/stocknews &lt;ticker&gt;</b>\nFetches the latest 5 news headlines for a given stock symbol.",
    ),
    "marketcap": CommandSpec(
        name="marketcap",
        summary="Market cap of a stock",
        help_html="<b>/marketcap &lt;ticker&gt;</b>\nFetches the current market capitalization of a company.",
    ),
    "search": CommandSpec(
        name="search",
        summary="Search for a symbol",
        help_html="<b>/search &lt;query&gt;</b>\nSearches Yahoo Finance for a given company name or symbol.",
    ),
    "compare": CommandSpec(
        name="compare",
        summary="Compare tickers",
        help_html=(
            "<b>/compare &lt;t1&gt; &lt;t2&gt; [t3] [t4]</b>\n"
            "Compares 2–4 stock or crypto quotes side by side "
            "(e.g. <code>/compare AAPL MSFT</code>, <code>/compare BTC ETH</code>)."
        ),
    ),
    "chart": CommandSpec(
        name="chart",
        summary="Price chart PNG",
        expensive=True,
        help_html=(
            "<b>/chart &lt;ticker&gt; [1mo|3mo|6mo|1y]</b>\n"
            "Renders a closing-price line chart as a PNG (default period: 1mo). "
            "Works for stocks and crypto (e.g. <code>/chart BTC</code>)."
        ),
    ),
    "admin": CommandSpec(
        name="admin",
        summary="Admin metrics (private chats only)",
        admin_only=True,
        help_html="<b>/admin stats</b>\nCommand counts and error stats (admin only, private chats).",
    ),
    "start": CommandSpec(
        name="start",
        summary="Welcome and command overview",
        aliases=("help",),
        help_html="<b>/help [command]</b>\nShows all supported commands or details for one command.",
    ),
    "alert": CommandSpec(
        name="alert",
        summary="Retired stateful command",
        retired=True,
        help_html=render_retired_notice("alert"),
    ),
    "watchlist": CommandSpec(
        name="watchlist",
        summary="Retired stateful command",
        retired=True,
        help_html=render_retired_notice("watchlist"),
    ),
}

_ALIAS_MAP: dict[str, str] = {}
for _canonical, _spec in COMMAND_SPECS.items():
    _ALIAS_MAP[_canonical] = _canonical
    for _alias in _spec.aliases:
        _ALIAS_MAP[_alias] = _canonical


def resolve_command_name(raw_command: str) -> str | None:
    """Resolve command name or alias to canonical command name, or None if unknown."""
    key = raw_command.strip().lstrip("/").lower()
    return _ALIAS_MAP.get(key)


def get_help_text(first_name: str = "there", specific_command: str | None = None) -> str:
    """Generate main welcome/help text or detailed per-command help."""
    if specific_command:
        canonical = resolve_command_name(specific_command)
        if canonical and canonical in COMMAND_SPECS and canonical != "start":
            return COMMAND_SPECS[canonical].help_html

    escaped_name = html.escape(first_name or "there")
    lines = [
        f"👋 Hello {escaped_name}! I am your Financial Market Bot 📈",
        DIVIDER,
        "",
        "📈 <b>Stocks</b>",
        "📊 <b>/stock &lt;ticker&gt;</b> - Current price of a stock (with pre/post-market)",
        "ℹ️ <b>/stockinfo &lt;ticker&gt;</b> - Detailed company info",
        "📰 <b>/stocknews &lt;ticker&gt;</b> - Latest news for a stock",
        "💰 <b>/marketcap &lt;ticker&gt;</b> - Market cap of a stock",
        "⚖️ <b>/compare &lt;t1&gt; &lt;t2&gt;</b> - Compare tickers",
        "📈 <b>/chart &lt;ticker&gt;</b> - Price chart PNG",
        "",
        "🪙 <b>Crypto &amp; Markets</b>",
        "🪙 <b>/crypto &lt;symbol&gt;</b> - Current price of a cryptocurrency",
        "📈 <b>/indices</b> - Major market indices and futures",
        "",
        "🔍 <b>Search</b>",
        "🔍 <b>/search &lt;query&gt;</b> - Search for a symbol",
        "",
        DIVIDER,
        "💡 For more info on a command, use <b>/help &lt;command&gt;</b> (e.g., <code>/help stock</code>)",
        "",
        "⚠️ <i>Disclaimer: Data is for informational purposes only, "
        "may be delayed, and does not constitute financial advice.</i>",
    ]
    return "\n".join(lines)
