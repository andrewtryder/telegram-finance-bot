"""Chart application service rendering aligned PNG price series."""

from __future__ import annotations

from finance_core.exceptions import SymbolNotFound
from finance_core.presentation.chart import render_chart
from finance_core.providers.base import HistoryProvider


class ChartService:
    def __init__(self, provider: HistoryProvider) -> None:
        self._provider = provider

    async def render_chart_png(
        self, symbol: str, display_symbol: str, *, period: str = "1mo"
    ) -> tuple[bytes, str] | None:
        try:
            history = await self._provider.get_history(symbol, period=period)
        except SymbolNotFound:
            return None

        closes = [pt.close for pt in history.points]
        timestamps = [pt.timestamp for pt in history.points]
        png = render_chart(closes, symbol.upper(), period.upper(), timestamps=timestamps)
        if not png:
            return None
        return png, f"📈 {display_symbol} · {period}"
