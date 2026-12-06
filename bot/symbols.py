"""Compatibility re-export of unified symbol logic from finance_core.domain.symbols."""

from finance_core.domain.symbols import (
    COMMON_CRYPTO_BASES,
    CRYPTO_RE,
    KNOWN_CRYPTO_QUOTES,
    STOCK_RE,
    _looks_like_crypto_input,
    crypto_display_symbol,
    is_crypto_symbol,
    resolve_market_symbol,
    to_yfinance_crypto,
    to_yfinance_stock,
    validate_crypto_symbol,
    validate_stock_ticker,
)

__all__ = [
    "COMMON_CRYPTO_BASES",
    "CRYPTO_RE",
    "KNOWN_CRYPTO_QUOTES",
    "STOCK_RE",
    "_looks_like_crypto_input",
    "crypto_display_symbol",
    "is_crypto_symbol",
    "resolve_market_symbol",
    "to_yfinance_crypto",
    "to_yfinance_stock",
    "validate_crypto_symbol",
    "validate_stock_ticker",
]
