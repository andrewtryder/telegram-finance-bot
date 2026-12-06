"""yfinance implementation of the MarketDataProvider protocol."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import yfinance as yf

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
    ProviderUnavailable,
    SymbolNotFound,
)
from finance_core.infrastructure import retry_transient
from finance_core.security import validate_http_url


def _first_finite(info: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        val = to_finite_float(info.get(key))
        if val is not None:
            return val
    return None


def _first_int(info: dict[str, Any], *keys: str) -> int | None:
    val = _first_finite(info, *keys)
    return int(val) if val is not None and val > 0 else None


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


def _to_market_session(
    info: dict[str, Any],
    *,
    symbol: str,
    inst_type: InstrumentType,
    now_dt: datetime | None,
) -> MarketSession:
    if inst_type == InstrumentType.CRYPTO:
        return MarketSession.CONTINUOUS
    if inst_type == InstrumentType.INDEX:
        return MarketSession.REGULAR
    state = infer_market_session(
        info.get("marketState"),
        exchange_timezone=info.get("exchangeTimezoneName"),
        symbol=symbol,
        now_dt=now_dt,
    )
    try:
        return MarketSession(state)
    except ValueError:
        return MarketSession.UNKNOWN


class YFinanceProvider:
    """Async wrapper over yfinance normalizing outputs into finance_core domain models."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        total_deadline: float = 15.0,
        max_attempts: int = 2,
        initial_backoff: float = 0.5,
        max_concurrency: int = 8,
        ticker_factory: Callable[[str], Any] = yf.Ticker,
        search_factory: Callable[..., Any] = yf.Search,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.timeout = timeout
        self.total_deadline = total_deadline
        self.max_attempts = max_attempts
        self.initial_backoff = initial_backoff
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._in_flight_threads = 0
        self._ticker_factory = ticker_factory
        self._search_factory = search_factory
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    async def _run_once(self, fn: Callable[[], Any], remaining_budget: float) -> Any:
        await self._semaphore.acquire()
        self._in_flight_threads += 1
        task = asyncio.create_task(asyncio.to_thread(fn))

        def _release_on_finish(_done: asyncio.Future[Any]) -> None:
            self._in_flight_threads -= 1
            self._semaphore.release()

        task.add_done_callback(_release_on_finish)
        try:
            return await asyncio.wait_for(asyncio.shield(task), timeout=min(self.timeout, remaining_budget))
        except TimeoutError as exc:
            raise ProviderUnavailable("yfinance request timed out") from exc

    async def _run_blocking(self, fn: Callable[[], Any]) -> Any:
        return await retry_transient(
            lambda budget: self._run_once(fn, budget),
            max_attempts=self.max_attempts,
            initial_backoff=self.initial_backoff,
            total_deadline=self.total_deadline,
        )

    def _fetch_raw_info(self, symbol: str) -> dict[str, Any]:
        ticker = self._ticker_factory(symbol)
        merged: dict[str, Any] = {}
        try:
            info_data = ticker.info
            if isinstance(info_data, dict):
                merged.update(info_data)
        except Exception:
            pass

        try:
            fast = ticker.fast_info
            for key in fast.keys():
                val = fast[key]
                if val is not None and str(val).lower() != "nan":
                    merged[key] = val
        except Exception:
            pass

        return merged

    async def get_quote(
        self,
        symbol: str,
        *,
        display_symbol: str | None = None,
        is_crypto: bool = False,
    ) -> Quote:
        info = await self._run_blocking(lambda: self._fetch_raw_info(symbol))
        if not info:
            raise SymbolNotFound(f"No data found for {symbol}")

        raw_price = _first_finite(info, "lastPrice", "regularMarketPrice", "currentPrice")
        if raw_price is None:
            raise SymbolNotFound(f"No current price available for {symbol}")

        raw_currency = info.get("currency")
        price, currency = normalize_minor_unit(raw_price, raw_currency)
        assert price is not None

        prev_close, _ = normalize_minor_unit(
            _first_finite(info, "previousClose", "regularMarketPreviousClose"), raw_currency
        )
        open_price, _ = normalize_minor_unit(_first_finite(info, "open", "regularMarketOpen"), raw_currency)
        day_low, _ = normalize_minor_unit(_first_finite(info, "dayLow", "regularMarketDayLow"), raw_currency)
        day_high, _ = normalize_minor_unit(_first_finite(info, "dayHigh", "regularMarketDayHigh"), raw_currency)
        w52_low, _ = normalize_minor_unit(_first_finite(info, "yearLow", "fiftyTwoWeekLow"), raw_currency)
        w52_high, _ = normalize_minor_unit(_first_finite(info, "yearHigh", "fiftyTwoWeekHigh"), raw_currency)

        inst_type = _classify_instrument_type(
            symbol, info.get("quoteType") or info.get("instrumentType"), is_crypto=is_crypto
        )
        name = str(info.get("shortName") or info.get("longName") or display_symbol or symbol)
        inst = Instrument(
            symbol=symbol,
            display_symbol=(display_symbol or symbol).upper(),
            name=name,
            instrument_type=inst_type,
            exchange=info.get("exchange") or info.get("exchangeName"),
            exchange_timezone=info.get("exchangeTimezoneName"),
            currency=currency,
        )

        now_dt = self._clock()
        session = _to_market_session(info, symbol=symbol, inst_type=inst_type, now_dt=now_dt)
        reg_time = _first_int(info, "regularMarketTime")

        pre_raw, _ = normalize_minor_unit(to_finite_float(info.get("preMarketPrice")), raw_currency)
        pre_time = _first_int(info, "preMarketTime")
        post_raw, _ = normalize_minor_unit(to_finite_float(info.get("postMarketPrice")), raw_currency)
        post_time = _first_int(info, "postMarketTime")

        pre_price = None
        pre_change = None
        pre_pct = None
        if session == MarketSession.PRE and is_pre_market_fresh(pre_raw, pre_time, reg_time, now_dt=now_dt):
            pre_price = pre_raw
            ref = prev_close if prev_close is not None else price
            pre_change, pre_pct = compute_change(pre_price, ref)
        else:
            pre_time = None

        post_price = None
        post_change = None
        post_pct = None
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
            volume=_first_finite(info, "lastVolume", "regularMarketVolume", "volume"),
            avg_volume=_first_finite(info, "threeMonthAverageVolume", "averageVolume"),
            market_cap=to_finite_float(info.get("marketCap")),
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
        def _fetch_hist():
            t = self._ticker_factory(symbol)
            return t.history(period=period, interval="1d")

        hist = await self._run_blocking(_fetch_hist)
        if hist is None or getattr(hist, "empty", True) or "Close" not in hist.columns:
            raise SymbolNotFound(f"No historical prices found for {symbol}")

        points: list[HistoryPoint] = []
        for ts, close in zip(hist.index, hist["Close"], strict=False):
            epoch = int(ts.timestamp())
            points.append(HistoryPoint(timestamp=epoch, close=to_finite_float(close)))
        return HistoricalPrices(symbol=symbol, period=period, points=tuple(points))

    async def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        def _do_search():
            result = self._search_factory(
                query,
                max_results=max_results,
                news_count=0,
                lists_count=0,
                include_research=False,
                include_nav_links=False,
                raise_errors=False,
            )
            return getattr(result, "quotes", None) or []

        raw_quotes = await self._run_blocking(_do_search)
        if not isinstance(raw_quotes, list):
            raise InvalidProviderResponse("Search response quotes must be a list")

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
        info = await self._run_blocking(lambda: self._fetch_raw_info(symbol))
        if not info or not (info.get("longName") or info.get("shortName")):
            raise SymbolNotFound(f"No company info found for {symbol}")

        raw_currency = info.get("currency")
        _, currency = normalize_minor_unit(None, raw_currency)
        w52_low, _ = normalize_minor_unit(_first_finite(info, "yearLow", "fiftyTwoWeekLow"), raw_currency)
        w52_high, _ = normalize_minor_unit(_first_finite(info, "yearHigh", "fiftyTwoWeekHigh"), raw_currency)
        website = info.get("website")
        safe_website = str(website) if validate_http_url(website) else None

        return CompanyProfile(
            symbol=symbol,
            name=str(info.get("shortName") or info.get("longName") or symbol),
            currency=currency,
            sector=info.get("sector"),
            industry=info.get("industry"),
            market_cap=to_finite_float(info.get("marketCap")),
            pe_ratio=_first_finite(info, "trailingPE", "forwardPE"),
            dividend_yield=to_finite_float(info.get("dividendYield")),
            week52_low=w52_low,
            week52_high=w52_high,
            website=safe_website,
            summary=info.get("longBusinessSummary") or info.get("description"),
        )

    async def get_news(self, symbol: str, *, count: int = 5) -> list[NewsArticle]:
        def _fetch_news():
            t = self._ticker_factory(symbol)
            try:
                return t.get_news(count=max(count, 10))
            except AttributeError:
                return getattr(t, "news", [])

        items = await self._run_blocking(_fetch_news)
        if not isinstance(items, list):
            return []
        articles: list[NewsArticle] = []
        for item in items[:count]:
            if not isinstance(item, dict):
                continue
            content = item.get("content", {}) if isinstance(item.get("content"), dict) else item
            title = str(content.get("title") or "No Title")
            url = ""
            if isinstance(content.get("clickThroughUrl"), dict):
                url = str(content["clickThroughUrl"].get("url") or "")
            elif isinstance(item.get("link"), str):
                url = item["link"]
            articles.append(NewsArticle(title=title, url=url if validate_http_url(url) else None))
        return articles
