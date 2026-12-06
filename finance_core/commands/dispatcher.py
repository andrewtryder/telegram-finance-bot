"""Central transport-agnostic command dispatcher enforcing security, validation, and services."""

from __future__ import annotations

import html

from finance_core.commands.parsing import ALLOWED_CHART_PERIODS, MAX_SEARCH_LEN
from finance_core.commands.registry import get_help_text, resolve_command_name
from finance_core.domain.models import CommandRequest, CommandResponse
from finance_core.domain.symbols import (
    crypto_display_symbol,
    resolve_market_symbol,
    to_yfinance_crypto,
    to_yfinance_stock,
    validate_crypto_symbol,
    validate_stock_ticker,
)
from finance_core.exceptions import (
    InvalidProviderResponse,
    ProviderError,
    ProviderRateLimited,
    ProviderUnavailable,
)
from finance_core.infrastructure.cache import AsyncTTLCache
from finance_core.infrastructure.metrics import MetricsRegistry
from finance_core.presentation.templates import render_retired_notice
from finance_core.providers.base import MarketDataProvider
from finance_core.security.access import AccessPolicy
from finance_core.security.rate_limit import RateLimiter
from finance_core.security.redaction import truncate_telegram_caption, truncate_telegram_text
from finance_core.services.charts import ChartService
from finance_core.services.quotes import QuoteService
from finance_core.services.research import ResearchService


class CommandDispatcher:
    """Executes normalized CommandRequests against shared security and application services."""

    def __init__(
        self,
        *,
        provider: MarketDataProvider,
        access_policy: AccessPolicy,
        rate_limiter: RateLimiter,
        metrics: MetricsRegistry,
        runtime_label: str = "Python",
        provider_name: str = "yahoo",
        enforce_guards: bool = True,
        cache: AsyncTTLCache | None = None,
    ) -> None:
        self.provider = provider
        self.access_policy = access_policy
        self.rate_limiter = rate_limiter
        self.metrics = metrics
        self.runtime_label = runtime_label
        self.provider_name = provider_name
        self.enforce_guards = enforce_guards
        shared_cache = cache or AsyncTTLCache(maxsize=200, default_ttl=45.0, metrics=metrics)
        self.quotes = QuoteService(provider, cache=shared_cache)
        self.research = ResearchService(provider, cache=shared_cache)
        self.charts = ChartService(provider)

    async def dispatch(self, req: CommandRequest) -> CommandResponse:
        if self.enforce_guards:
            if req.chat_id is None:
                return CommandResponse(text="Access denied.")
            if not self.access_policy.is_chat_authorized(req.chat_id):
                return CommandResponse(text="Access denied. This bot is private.")
            rate = self.rate_limiter.check(req.chat_id, req.user_id, command=req.command)
            if not rate.allowed:
                self.metrics.record_rate_limited()
                return CommandResponse(text="Too many requests. Please wait a moment.")

        canonical = resolve_command_name(req.command)
        if canonical is None:
            return CommandResponse(text=None)

        if self.enforce_guards:
            self.metrics.record_command(canonical)

        try:
            resp = await self._execute(canonical, req)
        except (ProviderUnavailable, ProviderRateLimited, InvalidProviderResponse, ProviderError):
            self.metrics.record_provider_error(self.provider_name)
            return CommandResponse(text="Market data is unavailable right now. Please try again later.")

        if resp.text is not None:
            return CommandResponse(
                text=truncate_telegram_text(resp.text),
                parse_mode=resp.parse_mode,
                disable_web_page_preview=resp.disable_web_page_preview,
                remove_reply_keyboard=resp.remove_reply_keyboard,
                metadata=resp.metadata,
            )
        if resp.image_png is not None:
            return CommandResponse(
                image_png=resp.image_png,
                caption=truncate_telegram_caption(resp.caption or "Chart generated."),
                metadata=resp.metadata,
            )
        return resp

    async def _execute(self, canonical: str, req: CommandRequest) -> CommandResponse:
        args = req.args

        if canonical in ("alert", "watchlist"):
            return CommandResponse(text=render_retired_notice())

        if canonical == "start":
            specific = args[0].lower().strip("/") if args else None
            text = get_help_text(req.user_first_name, specific)
            is_private = (req.chat_type or "").lower() == "private"
            return CommandResponse(text=text, remove_reply_keyboard=is_private)

        if canonical == "admin":
            allowed, denial = self.access_policy.can_view_admin_stats(req.user_id, req.chat_type)
            if not allowed:
                return CommandResponse(text=denial or "Access denied.")
            action = args[0].lower() if args else "stats"
            if action in ("stats", "status", "metrics"):
                return CommandResponse(
                    text=self.metrics.format_stats_html(runtime_label=self.runtime_label),
                )
            return CommandResponse(text="Usage: <code>/admin stats</code>")

        if canonical == "stock":
            if not args:
                return CommandResponse(text="Please provide a stock ticker. Example: <code>/stock AAPL</code>")
            ticker = args[0]
            if not validate_stock_ticker(ticker):
                return CommandResponse(
                    text=(
                        "Invalid stock ticker format. Tickers must be up to 16 alphanumeric "
                        "characters, dots, dashes, equal signs, or carets."
                    )
                )
            yf_sym = to_yfinance_stock(ticker)
            return CommandResponse(
                text=await self.quotes.get_quote_text(yf_sym, display_symbol=yf_sym, is_crypto=False)
            )

        if canonical == "crypto":
            if not args:
                return CommandResponse(text="Please provide a crypto symbol. Example: <code>/crypto BTC</code>")
            sym = args[0]
            if not validate_crypto_symbol(sym):
                return CommandResponse(
                    text=(
                        "Invalid crypto symbol format. Example: "
                        "<code>BTC</code>, <code>BTC/USD</code>, or <code>ETH-USD</code>."
                    )
                )
            return CommandResponse(
                text=await self.quotes.get_quote_text(
                    to_yfinance_crypto(sym),
                    display_symbol=crypto_display_symbol(sym),
                    is_crypto=True,
                )
            )

        if canonical == "indices":
            return CommandResponse(text=await self.quotes.get_indices_text())

        if canonical == "search":
            if not args:
                return CommandResponse(text="Please provide a search term. Example: <code>/search Vanguard</code>")
            query = " ".join(args)
            if len(query) > MAX_SEARCH_LEN:
                return CommandResponse(text=f"Search query is too long. Maximum length is {MAX_SEARCH_LEN} characters.")
            return CommandResponse(text=await self.research.search_text(query))

        if canonical == "stockinfo":
            if not args:
                return CommandResponse(text="Please provide a stock ticker. Example: <code>/stockinfo AAPL</code>")
            ticker = args[0]
            if not validate_stock_ticker(ticker):
                return CommandResponse(
                    text=(
                        "Invalid stock ticker format. Tickers must be up to 16 alphanumeric "
                        "characters, dots, dashes, equal signs, or carets."
                    )
                )
            return CommandResponse(
                text=await self.research.company_info_text(to_yfinance_stock(ticker)),
                disable_web_page_preview=True,
            )

        if canonical == "marketcap":
            if not args:
                return CommandResponse(text="Please provide a stock ticker. Example: <code>/marketcap AAPL</code>")
            ticker = args[0]
            if not validate_stock_ticker(ticker):
                return CommandResponse(
                    text=(
                        "Invalid stock ticker format. Tickers must be up to 16 alphanumeric "
                        "characters, dots, dashes, equal signs, or carets."
                    )
                )
            return CommandResponse(text=await self.research.market_cap_text(to_yfinance_stock(ticker)))

        if canonical == "stocknews":
            if not args:
                return CommandResponse(text="Please provide a stock ticker. Example: <code>/stocknews AAPL</code>")
            ticker = args[0]
            if not validate_stock_ticker(ticker):
                return CommandResponse(
                    text=(
                        "Invalid stock ticker format. Tickers must be up to 16 alphanumeric "
                        "characters, dots, dashes, equal signs, or carets."
                    )
                )
            return CommandResponse(
                text=await self.research.news_text(to_yfinance_stock(ticker)),
                disable_web_page_preview=True,
            )

        if canonical == "compare":
            if len(args) < 2 or len(args) > 4:
                return CommandResponse(
                    text=(
                        "Provide 2–4 tickers. Example: <code>/compare AAPL MSFT</code> or <code>/compare BTC ETH</code>"
                    )
                )
            resolved = []
            for raw in args:
                res = resolve_market_symbol(raw)
                if res is None:
                    return CommandResponse(text=f"Invalid ticker: <code>{html.escape(raw)}</code>")
                resolved.append(res)
            return CommandResponse(text=await self.quotes.get_compare_text(resolved))

        if canonical == "chart":
            if not args:
                return CommandResponse(
                    text="Usage: <code>/chart AAPL</code> or <code>/chart BTC 3mo</code> (1mo, 3mo, 6mo, 1y)"
                )
            ticker = args[0]
            period = args[1].lower() if len(args) > 1 else "1mo"
            if period not in ALLOWED_CHART_PERIODS:
                return CommandResponse(
                    text="Period must be one of: <code>1mo</code>, <code>3mo</code>, <code>6mo</code>, <code>1y</code>"
                )
            res = resolve_market_symbol(ticker)
            if res is None:
                return CommandResponse(text="Invalid ticker or crypto symbol format.")
            yf_sym, disp, _is_crypto = res
            rendered = await self.charts.render_chart_png(yf_sym, disp, period=period)
            if not rendered:
                return CommandResponse(text=f"Could not build a chart for {html.escape(disp)}.")
            png, caption = rendered
            return CommandResponse(image_png=png, caption=caption)

        return CommandResponse(text=None)
