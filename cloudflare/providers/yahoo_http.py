"""Yahoo Finance HTTP adapter implementing MarketDataProvider for Cloudflare Workers."""

from __future__ import annotations

import asyncio
import json
import time
import urllib.parse
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from finance_core.domain import (
    CompanyProfile,
    HistoricalPrices,
    HistoryPoint,
    Instrument,
    InstrumentType,
    MarketSession,
    NewsArticle,
    Quote,
    SearchResult,
    compute_change,
    infer_market_session,
    is_crypto_symbol,
    is_post_market_closed_valid,
    is_post_market_fresh,
    is_pre_market_fresh,
    normalize_minor_unit,
    to_finite_float,
)
from finance_core.exceptions import (
    InvalidProviderResponse,
    ProviderRateLimited,
    ProviderUnavailable,
    SymbolNotFound,
)
from finance_core.infrastructure import retry_transient
from finance_core.security import validate_http_url

Fetcher = Callable[..., Awaitable[Any]]


def _raw_val(value: Any) -> Any:
    if isinstance(value, dict) and "raw" in value:
        return value["raw"]
    return value


def _classify_instrument_type(symbol: str, raw_type: str | None, *, is_crypto: bool) -> InstrumentType:
    if is_crypto or is_crypto_symbol(symbol):
        return InstrumentType.CRYPTO
    if symbol.startswith("^"):
        return InstrumentType.INDEX
    if symbol.endswith("=F"):
        return InstrumentType.FUTURE
    mapping = {
        "EQUITY": InstrumentType.EQUITY,
        "ETF": InstrumentType.ETF,
        "CRYPTOCURRENCY": InstrumentType.CRYPTO,
        "INDEX": InstrumentType.INDEX,
        "FUTURE": InstrumentType.FUTURE,
        "MUTUALFUND": InstrumentType.MUTUALFUND,
        "CURRENCY": InstrumentType.CURRENCY,
    }
    return mapping.get((raw_type or "").strip().upper(), InstrumentType.UNKNOWN)


class YahooHTTPProvider:
    """Async HTTP provider for Yahoo Finance endpoints with isolate-local crumb/company caching."""

    def __init__(
        self,
        *,
        fetcher: Fetcher | None = None,
        timeout: float = 10.0,
        total_deadline: float = 15.0,
        max_attempts: int = 2,
        initial_backoff: float = 0.5,
        max_concurrency: int = 6,
        monotonic_clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._fetcher = fetcher
        self.timeout = timeout
        self.total_deadline = total_deadline
        self.max_attempts = max_attempts
        self.initial_backoff = initial_backoff
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._monotonic = monotonic_clock
        self._wall_clock = wall_clock or (lambda: datetime.now(timezone.utc))
        self._crumb_cache: tuple[float, str, str] | None = None  # (expire_at, cookie, crumb)
        self._company_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()

    def clear_caches(self) -> None:
        self._crumb_cache = None
        self._company_cache.clear()

    async def _fetch_once(self, url: str, options: dict[str, Any], remaining_budget: float) -> Any:
        fetcher = self._fetcher
        if fetcher is None:
            from cloudflare.webhook import timed_fetch

            fetcher = timed_fetch
        async with self._semaphore:
            try:
                resp = await fetcher(url, options, timeout=min(self.timeout, remaining_budget))
            except TimeoutError as exc:
                raise ProviderUnavailable("Yahoo Finance request timed out") from exc
            except ProviderUnavailable:
                raise
            except RuntimeError as exc:
                msg = str(exc).lower()
                if "timed out" in msg or "unavailable" in msg or "failed" in msg:
                    raise ProviderUnavailable(str(exc)) from exc
                raise
        status = getattr(resp, "status", 200)
        if status == 429:
            retry_after = None
            headers = getattr(resp, "headers", None)
            if headers and hasattr(headers, "get"):
                retry_after = to_finite_float(headers.get("retry-after"))
            raise ProviderRateLimited(retry_after=retry_after)
        if status == 404:
            raise SymbolNotFound(f"Symbol not found at {url}")
        if status >= 500:
            raise ProviderUnavailable(f"Yahoo Finance HTTP {status}")
        if status >= 400:
            raise InvalidProviderResponse(f"Yahoo Finance HTTP {status}")
        return resp

    async def _fetch(self, url: str, options: dict[str, Any] | None = None) -> Any:
        opts = options or {}
        return await retry_transient(
            lambda budget: self._fetch_once(url, opts, budget),
            max_attempts=self.max_attempts,
            initial_backoff=self.initial_backoff,
            total_deadline=self.total_deadline,
            clock=self._monotonic,
        )

    async def _get_json(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        query = urllib.parse.urlencode(params)
        url = f"https://query1.finance.yahoo.com/{path}?{query}"
        resp = await self._fetch(url, {"headers": {"User-Agent": "Mozilla/5.0"}})
        text = await resp.text()
        try:
            data = json.loads(text)
        except (TypeError, ValueError) as exc:
            raise InvalidProviderResponse("Yahoo Finance returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise InvalidProviderResponse("Yahoo Finance JSON root must be an object")
        return data

    async def _get_yahoo_session(self) -> tuple[str, str]:
        now = self._monotonic()
        if self._crumb_cache and now < self._crumb_cache[0]:
            return self._crumb_cache[1], self._crumb_cache[2]

        headers = {"User-Agent": "Mozilla/5.0"}
        first = await self._fetch("https://fc.yahoo.com", {"headers": headers, "redirect": "manual"})
        raw_cookie = ""
        resp_headers = getattr(first, "headers", None)
        if resp_headers and hasattr(resp_headers, "get"):
            raw_cookie = resp_headers.get("set-cookie") or ""
        cookie = raw_cookie.split(";")[0] if raw_cookie else ""
        if not cookie:
            raise ProviderUnavailable("Yahoo session cookie unavailable")

        session_headers = {"User-Agent": "Mozilla/5.0", "Cookie": cookie}
        crumb_resp = await self._fetch(
            "https://query1.finance.yahoo.com/v1/test/getcrumb",
            {"headers": session_headers},
        )
        crumb = (await crumb_resp.text()).strip()
        if not crumb or len(crumb) > 128:
            raise ProviderUnavailable("Yahoo session crumb unavailable")

        self._crumb_cache = (now + 1800.0, cookie, crumb)
        return cookie, crumb

    async def _fetch_company_summary(self, symbol: str) -> dict[str, Any]:
        now = self._monotonic()
        cached = self._company_cache.get(symbol)
        if cached and now < cached[0]:
            self._company_cache.move_to_end(symbol)
            return cached[1]

        cookie, crumb = await self._get_yahoo_session()
        encoded = urllib.parse.quote(symbol)
        url = (
            f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{encoded}"
            f"?modules=price,assetProfile,summaryDetail,defaultKeyStatistics&crumb={urllib.parse.quote(crumb)}"
        )
        resp = await self._fetch(url, {"headers": {"User-Agent": "Mozilla/5.0", "Cookie": cookie}})
        text = await resp.text()
        try:
            data = json.loads(text)
        except (TypeError, ValueError) as exc:
            raise InvalidProviderResponse("Invalid quoteSummary JSON") from exc

        res = (data.get("quoteSummary") or {}).get("result")
        if not res or not isinstance(res, list) or not isinstance(res[0], dict):
            raise SymbolNotFound(f"No company summary for {symbol}")

        summary = res[0]
        self._company_cache[symbol] = (now + 300.0, summary)
        self._company_cache.move_to_end(symbol)
        while len(self._company_cache) > 100:
            self._company_cache.popitem(last=False)
        return summary

    async def get_quote(
        self,
        symbol: str,
        *,
        display_symbol: str | None = None,
        is_crypto: bool = False,
    ) -> Quote:
        data = await self._get_json(
            f"v8/finance/chart/{urllib.parse.quote(symbol)}",
            {"range": "1d", "interval": "5m", "includePrePost": "true"},
        )
        result_list = (data.get("chart") or {}).get("result") or []
        if not result_list:
            raise SymbolNotFound(f"Quote missing for {symbol}")
        result = result_list[0]
        meta = result.get("meta") or {}
        raw_price = to_finite_float(meta.get("regularMarketPrice"))
        if raw_price is None:
            raise SymbolNotFound(f"Price missing for {symbol}")

        raw_currency = meta.get("currency")
        price, currency = normalize_minor_unit(raw_price, raw_currency)
        assert price is not None

        prev_close, _ = normalize_minor_unit(
            to_finite_float(
                meta.get("previousClose") if meta.get("previousClose") is not None else meta.get("chartPreviousClose")
            ),
            raw_currency,
        )
        day_low, _ = normalize_minor_unit(to_finite_float(meta.get("regularMarketDayLow")), raw_currency)
        day_high, _ = normalize_minor_unit(to_finite_float(meta.get("regularMarketDayHigh")), raw_currency)
        w52_low, _ = normalize_minor_unit(to_finite_float(meta.get("fiftyTwoWeekLow")), raw_currency)
        w52_high, _ = normalize_minor_unit(to_finite_float(meta.get("fiftyTwoWeekHigh")), raw_currency)

        quotes = (result.get("indicators") or {}).get("quote") or [{}]
        bars = quotes[0] if quotes else {}
        times = result.get("timestamp") or []
        closes = bars.get("close") or []
        opens = bars.get("open") or []

        period = meta.get("currentTradingPeriod") or {}
        pre_p = period.get("pre") or {}
        reg_p = period.get("regular") or {}
        post_p = period.get("post") or {}

        pre_start, pre_end = to_finite_float(pre_p.get("start")), to_finite_float(pre_p.get("end"))
        reg_start = to_finite_float(reg_p.get("start"))
        post_start, post_end = to_finite_float(post_p.get("start")), to_finite_float(post_p.get("end"))

        raw_open = None
        raw_pre = to_finite_float(meta.get("preMarketPrice"))
        pre_time_f = to_finite_float(meta.get("preMarketTime"))
        raw_post = to_finite_float(meta.get("postMarketPrice"))
        post_time_f = to_finite_float(meta.get("postMarketTime"))

        for idx, t in enumerate(times):
            tn = to_finite_float(t)
            if tn is None:
                continue
            if raw_open is None and reg_start is not None and tn >= reg_start and idx < len(opens):
                raw_open = to_finite_float(opens[idx])
            if pre_start is not None and pre_end is not None and pre_start <= tn < pre_end and idx < len(closes):
                c = to_finite_float(closes[idx])
                if c is not None:
                    raw_pre, pre_time_f = c, tn
            elif post_start is not None and post_end is not None and post_start <= tn <= post_end and idx < len(closes):
                c = to_finite_float(closes[idx])
                if c is not None:
                    raw_post, post_time_f = c, tn

        open_price, _ = normalize_minor_unit(raw_open, raw_currency)
        pre_raw, _ = normalize_minor_unit(raw_pre, raw_currency)
        post_raw, _ = normalize_minor_unit(raw_post, raw_currency)

        inst_type = _classify_instrument_type(symbol, meta.get("instrumentType"), is_crypto=is_crypto)
        inst = Instrument(
            symbol=symbol,
            display_symbol=(display_symbol or symbol).upper(),
            name=str(meta.get("shortName") or meta.get("longName") or display_symbol or symbol),
            instrument_type=inst_type,
            exchange=meta.get("exchangeName"),
            exchange_timezone=meta.get("exchangeTimezoneName"),
            currency=currency,
        )

        now_dt = self._wall_clock()
        if inst_type == InstrumentType.CRYPTO:
            session = MarketSession.CONTINUOUS
        elif inst_type == InstrumentType.INDEX:
            session = MarketSession.REGULAR
        else:
            state = infer_market_session(
                meta.get("marketState"),
                exchange_timezone=meta.get("exchangeTimezoneName"),
                symbol=symbol,
                now_dt=now_dt,
            )
            try:
                session = MarketSession(state)
            except ValueError:
                session = MarketSession.UNKNOWN

        reg_time_f = to_finite_float(meta.get("regularMarketTime"))
        reg_time = int(reg_time_f) if reg_time_f and reg_time_f > 0 else None
        pre_time = int(pre_time_f) if pre_time_f and pre_time_f > 0 else None
        post_time = int(post_time_f) if post_time_f and post_time_f > 0 else None

        pre_price = pre_change = pre_pct = None
        if session == MarketSession.PRE and is_pre_market_fresh(pre_raw, pre_time, reg_time, now_dt=now_dt):
            pre_price = pre_raw
            ref = prev_close if prev_close is not None else price
            pre_change, pre_pct = compute_change(pre_price, ref)
        else:
            pre_time = None

        post_price = post_change = post_pct = None
        if (session == MarketSession.POST and is_post_market_fresh(post_raw, post_time, reg_time, now_dt=now_dt)) or (
            session == MarketSession.CLOSED and is_post_market_closed_valid(post_raw, post_time, reg_time)
        ):
            post_price = post_raw
            post_change, post_pct = compute_change(post_price, price)
        else:
            post_time = None

        return Quote(
            instrument=inst,
            price=price,
            previous_close=prev_close,
            open_price=open_price,
            day_low=day_low,
            day_high=day_high,
            week52_low=w52_low,
            week52_high=w52_high,
            volume=to_finite_float(meta.get("regularMarketVolume")),
            market_time=reg_time,
            session=session,
            pre_price=pre_price,
            pre_change=pre_change,
            pre_change_pct=pre_pct,
            pre_time=pre_time,
            post_price=post_price,
            post_change=post_change,
            post_change_pct=post_pct,
            post_time=post_time,
        )

    async def get_history(self, symbol: str, *, period: str = "1mo") -> HistoricalPrices:
        data = await self._get_json(
            f"v8/finance/chart/{urllib.parse.quote(symbol)}",
            {"range": period, "interval": "1d"},
        )
        res_list = (data.get("chart") or {}).get("result") or []
        if not res_list:
            raise SymbolNotFound(f"No history for {symbol}")
        res = res_list[0]
        timestamps = res.get("timestamp") or []
        quotes = (res.get("indicators") or {}).get("quote") or [{}]
        closes = quotes[0].get("close") or []
        points = []
        for ts, close in zip(timestamps, closes, strict=False):
            ts_f = to_finite_float(ts)
            if ts_f is not None:
                points.append(HistoryPoint(timestamp=int(ts_f), close=to_finite_float(close)))
        if not points:
            raise SymbolNotFound(f"No history points for {symbol}")
        return HistoricalPrices(symbol=symbol, period=period, points=tuple(points))

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        data = await self._get_json(
            "v1/finance/search",
            {"q": query, "quotesCount": str(max(max_results, 8)), "newsCount": "0"},
        )
        raw_quotes = data.get("quotes") or []
        if not isinstance(raw_quotes, list):
            raise InvalidProviderResponse("Search quotes must be a list")
        results: list[SearchResult] = []
        for item in raw_quotes:
            if not isinstance(item, dict):
                continue
            sym = str(item.get("symbol") or "").strip()
            if not sym:
                continue
            results.append(
                SearchResult(
                    symbol=sym,
                    name=str(item.get("shortname") or item.get("longname") or "N/A"),
                    exchange=item.get("exchDisp") or item.get("exchange"),
                    quote_type=item.get("typeDisp") or item.get("quoteType"),
                )
            )
        return results

    async def get_company_profile(self, symbol: str) -> CompanyProfile:
        company = await self._fetch_company_summary(symbol)
        market = company.get("price") or {}
        profile = company.get("assetProfile") or {}
        details = company.get("summaryDetail") or {}

        raw_currency = market.get("currency")
        _, currency = normalize_minor_unit(None, raw_currency)
        w52_low, _ = normalize_minor_unit(to_finite_float(_raw_val(details.get("fiftyTwoWeekLow"))), raw_currency)
        w52_high, _ = normalize_minor_unit(to_finite_float(_raw_val(details.get("fiftyTwoWeekHigh"))), raw_currency)
        website = profile.get("website")

        return CompanyProfile(
            symbol=symbol,
            name=str(market.get("shortName") or market.get("longName") or symbol),
            currency=currency,
            sector=profile.get("sector"),
            industry=profile.get("industry"),
            market_cap=to_finite_float(_raw_val(market.get("marketCap") or details.get("marketCap"))),
            pe_ratio=to_finite_float(_raw_val(details.get("trailingPE") or details.get("forwardPE"))),
            dividend_yield=to_finite_float(_raw_val(details.get("dividendYield"))),
            week52_low=w52_low,
            week52_high=w52_high,
            website=str(website) if validate_http_url(website) else None,
            summary=profile.get("longBusinessSummary"),
        )

    async def get_news(self, symbol: str, *, count: int = 5) -> list[NewsArticle]:
        data = await self._get_json(
            "v1/finance/search",
            {"q": symbol, "quotesCount": "0", "newsCount": str(count)},
        )
        raw_news = data.get("news") or []
        if not isinstance(raw_news, list):
            return []
        articles: list[NewsArticle] = []
        for item in raw_news[:count]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "No Title")
            link = item.get("link")
            articles.append(NewsArticle(title=title, url=str(link) if validate_http_url(link) else None))
        return articles
