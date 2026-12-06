"""Shared HTML message renderers consuming typed finance_core domain models."""

from __future__ import annotations

import html

from finance_core.domain.calculations import compute_change
from finance_core.domain.models import (
    CompanyProfile,
    InstrumentType,
    MarketSession,
    NewsArticle,
    Quote,
    SearchResult,
)
from finance_core.domain.sessions import format_et_time
from finance_core.presentation.formatting import (
    DIVIDER,
    format_currency_price,
    format_market_cap,
    format_market_time_utc,
    format_volume,
    trend_arrow,
    truncate_text,
)


def _fmt_price(value: float | None, quote: Quote) -> str:
    is_crypto = quote.instrument.instrument_type == InstrumentType.CRYPTO
    is_index = quote.instrument.instrument_type == InstrumentType.INDEX
    formatted = format_currency_price(
        value,
        quote.instrument.currency,
        is_crypto=is_crypto,
        is_index=is_index,
        sub_dollar_precision=is_crypto,
    )
    return formatted if formatted is not None else "N/A"


def _fmt_signed_change(change: float | None, pct: float | None, quote: Quote, *, include_currency: bool = True) -> str:
    if change is None or pct is None:
        return ""
    sign = "+" if change >= 0 else "-"
    arrow = trend_arrow(change)
    is_crypto = quote.instrument.instrument_type == InstrumentType.CRYPTO
    is_index = quote.instrument.instrument_type == InstrumentType.INDEX
    if include_currency and not is_index:
        amt_str = format_currency_price(
            abs(change),
            quote.instrument.currency,
            is_crypto=is_crypto,
            sub_dollar_precision=is_crypto,
        )
    else:
        decimals = 4 if is_crypto and abs(change) < 1 else 2
        amt_str = f"{abs(change):,.{decimals}f}"
    return f"{arrow} {sign}{amt_str} ({sign}{abs(pct):.2f}%)"


def render_quote(quote: Quote) -> str:
    """Render full quote snapshot with session state, extended hours, ranges, and freshness."""
    inst = quote.instrument
    is_crypto = inst.instrument_type == InstrumentType.CRYPTO
    is_index = inst.instrument_type == InstrumentType.INDEX
    icon = "🪙" if is_crypto else "📈"

    lines = [
        f"{icon} <b>{html.escape(inst.name)} ({html.escape(inst.display_symbol)})</b>",
        DIVIDER,
    ]
    if quote.stale_on_error:
        reason = f" ({html.escape(quote.stale_reason)})" if quote.stale_reason else ""
        lines.append(f"⚠️ <i>Showing cached quote due to temporary provider error{reason}.</i>")

    reg_change, reg_pct = compute_change(quote.price, quote.previous_close)
    p_str = _fmt_price(quote.price, quote)
    chg_str = _fmt_signed_change(reg_change, reg_pct, quote)

    if is_crypto or is_index:
        today_part = f"  <b>Today:</b> {chg_str}" if chg_str else ""
        lines.append(f"<b>Price:</b> {p_str}{today_part}")
        lines.append("<b>Session:</b> 24/7 continuous trading" if is_crypto else "<b>Session:</b> Regular cash index")
    elif quote.session == MarketSession.PRE and quote.pre_price is not None:
        lines.append(f"<b>Regular Price:</b> {p_str}")
        if quote.previous_close is not None:
            lines.append(f"<b>Previous Close:</b> {_fmt_price(quote.previous_close, quote)}")
        lines.append("")
        lines.append(f"🌅 <b>Pre-Market:</b> {_fmt_price(quote.pre_price, quote)}")
        pre_chg = _fmt_signed_change(quote.pre_change, quote.pre_change_pct, quote)
        if pre_chg:
            lines.append(f"<b>Change:</b> {pre_chg}")
        as_of = format_et_time(quote.pre_time)
        if as_of:
            lines.append(f"<b>As of:</b> {as_of}")
        lines.append("<b>Session:</b> Pre-market")
    elif quote.session == MarketSession.POST and quote.post_price is not None:
        lines.append(f"<b>Regular Close:</b> {p_str}")
        lines.append("")
        lines.append(f"🌙 <b>After-Hours:</b> {_fmt_price(quote.post_price, quote)}")
        post_chg = _fmt_signed_change(quote.post_change, quote.post_change_pct, quote)
        if post_chg:
            lines.append(f"<b>Change:</b> {post_chg}")
        as_of = format_et_time(quote.post_time)
        if as_of:
            lines.append(f"<b>As of:</b> {as_of}")
        lines.append("<b>Session:</b> After-hours")
    elif quote.session == MarketSession.REGULAR:
        today_part = f"  <b>Today:</b> {chg_str}" if chg_str else ""
        lines.append(f"<b>Price:</b> {p_str}{today_part}")
        opening = []
        if quote.previous_close is not None:
            opening.append(f"Prev Close {_fmt_price(quote.previous_close, quote)}")
        if quote.open_price is not None:
            opening.append(f"Open {_fmt_price(quote.open_price, quote)}")
        if opening:
            lines.append(" · ".join(opening))
        lines.append("<b>Session:</b> Regular market")
    else:
        today_part = f"  <b>Today:</b> {chg_str}" if chg_str else ""
        label = "Price" if quote.session == MarketSession.UNKNOWN else "Regular Close"
        lines.append(f"<b>{label}:</b> {p_str}{today_part}")
        if quote.post_price is not None and quote.post_change_pct is not None:
            sign = "+" if (quote.post_change or 0.0) >= 0 else "-"
            as_of = format_et_time(quote.post_time)
            suffix = f" as of {as_of}" if as_of else ""
            lines.append(
                f"🌙 <b>After-Hours Close:</b> {_fmt_price(quote.post_price, quote)} "
                f"({sign}{abs(quote.post_change_pct):.2f}%){suffix}"
            )
        session_label = "Unavailable (exchange hours)" if quote.session == MarketSession.UNKNOWN else "Closed"
        lines.append(f"<b>Session:</b> {session_label}")

    range_bits = []
    if quote.day_low is not None and quote.day_high is not None:
        range_bits.append(f"Day {_fmt_price(quote.day_low, quote)}–{_fmt_price(quote.day_high, quote)}")
    if quote.week52_low is not None and quote.week52_high is not None:
        range_bits.append(f"52W {_fmt_price(quote.week52_low, quote)}–{_fmt_price(quote.week52_high, quote)}")
    if range_bits:
        lines.append(f"📊 <b>Range:</b> {' · '.join(range_bits)}")

    stat_bits = []
    if quote.volume is not None:
        stat_bits.append(f"Vol {format_volume(quote.volume)}")
    if not is_crypto and quote.avg_volume is not None:
        stat_bits.append(f"Avg Vol {format_volume(quote.avg_volume)}")
    if not is_crypto and quote.market_cap is not None:
        stat_bits.append(f"Cap {format_market_cap(quote.market_cap, inst.currency)}")
    if stat_bits:
        lines.append(f"📦 {' · '.join(stat_bits)}")

    meta_bits = []
    if inst.exchange and not is_crypto:
        meta_bits.append(html.escape(inst.exchange))
    if inst.currency:
        meta_bits.append(html.escape(inst.currency))
    market_time = format_market_time_utc(quote.market_time)
    if market_time:
        meta_bits.append(f"as of {html.escape(market_time)}")
    elif inst.exchange_timezone:
        meta_bits.append(html.escape(inst.exchange_timezone))
    if meta_bits:
        lines.append(f"<i>{' · '.join(meta_bits)}</i>")

    return "\n".join(lines)


def render_compact_quote(quote: Quote, *, label: str | None = None) -> str:
    """Render one-line quote for /compare or /indices."""
    lbl = label or quote.instrument.display_symbol
    change, pct = compute_change(quote.price, quote.previous_close)
    chg_str = _fmt_signed_change(change, pct, quote, include_currency=False)
    chg_part = f"  {chg_str}" if chg_str else ""
    return f"<b>{html.escape(lbl)}</b>: {_fmt_price(quote.price, quote)}{chg_part}"


def render_indices(cash: list[tuple[str, Quote | None]], futures: list[tuple[str, Quote | None]]) -> str:
    """Render /indices response for major cash indices and U.S. futures."""
    blocks = [f"📊 <b>Major Market Indices (Cash)</b>\n{DIVIDER}"]
    for name, q in cash:
        if q is None:
            blocks.append(f"🔸 <b>{html.escape(name)}</b>\nData unavailable")
            continue
        line = f"🔸 {render_compact_quote(q, label=name)}"
        rng = []
        if q.day_low is not None and q.day_high is not None:
            rng.append(f"Day {_fmt_price(q.day_low, q)}–{_fmt_price(q.day_high, q)}")
        if q.week52_low is not None and q.week52_high is not None:
            rng.append(f"52W {_fmt_price(q.week52_low, q)}–{_fmt_price(q.week52_high, q)}")
        if rng:
            line += f"\n<i>{' · '.join(rng)}</i>"
        blocks.append(line)

    future_lines = [f"⚡ {render_compact_quote(q, label=name)}" for name, q in futures if q is not None]
    if future_lines:
        blocks.append("⚡ <b>U.S. Market Futures</b>\n" + "\n".join(future_lines))

    return f"\n{DIVIDER}\n".join(blocks)


def render_compare(items: list[tuple[str, Quote | None]]) -> str:
    """Render /compare response."""
    lines = ["⚖️ <b>Compare</b>", DIVIDER]
    for display, q in items:
        if q is None:
            lines.append(f"<b>{html.escape(display)}</b>: Data unavailable")
        else:
            lines.append(render_compact_quote(q, label=display))
    return "\n".join(lines)


def render_company_info(profile: CompanyProfile) -> str:
    """Render /stockinfo response."""
    cap = format_market_cap(profile.market_cap, profile.currency)
    pe = f"{profile.pe_ratio:.2f}" if profile.pe_ratio is not None else "N/A"
    div = f"{profile.dividend_yield * 100:.2f}%" if profile.dividend_yield is not None else "N/A"
    low52 = (
        format_currency_price(profile.week52_low, profile.currency) if profile.week52_low is not None else "N/A"
    ) or "N/A"
    high52 = (
        format_currency_price(profile.week52_high, profile.currency) if profile.week52_high is not None else "N/A"
    ) or "N/A"

    lines = [
        f"ℹ️ <b>{html.escape(profile.name)} ({html.escape(profile.symbol)})</b>",
        DIVIDER,
        f"<b>Sector:</b> {html.escape(profile.sector or 'N/A')} · "
        f"<b>Industry:</b> {html.escape(profile.industry or 'N/A')}",
        f"📦 Cap {html.escape(cap)} · P/E {html.escape(pe)} · Div {html.escape(div)} · 52W {low52}–{high52}",
    ]
    if profile.website:
        w_esc = html.escape(profile.website)
        lines.append(f'<b>Website:</b> <a href="{w_esc}">{w_esc}</a>')

    summary = truncate_text(profile.summary or "No summary available.")
    lines.extend(["", "📝 <b>Summary</b>", f"<i>{html.escape(summary)}</i>"])
    return "\n".join(lines)


def render_market_cap(profile: CompanyProfile) -> str:
    """Render /marketcap response."""
    cap = format_market_cap(profile.market_cap, profile.currency)
    return (
        f"💰 <b>{html.escape(profile.name)} ({html.escape(profile.symbol)})</b>\n"
        f"{DIVIDER}\n"
        f"Market Cap: <b>{html.escape(cap)}</b>"
    )


def render_news(symbol: str, articles: list[NewsArticle]) -> str:
    """Render /stocknews response."""
    if not articles:
        return f"No recent news found for {html.escape(symbol)}."
    lines = [f"📰 <b>Recent news for {html.escape(symbol)}</b>", DIVIDER]
    for idx, article in enumerate(articles, start=1):
        title = html.escape(article.title)
        if article.url:
            lines.append(f'<b>{idx}.</b> <a href="{html.escape(article.url)}">{title}</a>')
        else:
            lines.append(f"<b>{idx}.</b> {title}")
    return "\n".join(lines)


def render_search(query: str, results: list[SearchResult]) -> str:
    """Render /search response."""
    esc_query = html.escape(query)
    if not results:
        return f"No results found for '{esc_query}'."
    lines = [f"🔍 <b>Search results for '{esc_query}'</b>", DIVIDER]
    for idx, item in enumerate(results, start=1):
        sym = html.escape(item.symbol)
        name = html.escape(item.name)
        exch = html.escape(item.exchange or "N/A")
        qtype = html.escape(item.quote_type or "N/A")
        lines.append(f"<b>{idx}.</b> <code>{sym}</code> — {name} <i>({exch}, {qtype})</i>")
    lines.extend(["", f"💡 Try <code>/stock {html.escape(results[0].symbol)}</code> for a quote."])
    return "\n".join(lines)


def render_retired_notice(command: str | None = None) -> str:
    """Render notice for retired /alert and /watchlist commands."""
    header = f"<b>/{html.escape(command)}</b>\n{DIVIDER}\n" if command else ""
    return (
        f"{header}⚠️ <b>Notice:</b> Watchlists and price alerts have been retired.\n"
        "The bot is now a stateless financial market quote service."
    )
