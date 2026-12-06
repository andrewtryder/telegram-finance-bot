"""Validated, immutable application settings with zero import-time side effects."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from finance_core.security.access import AccessPolicy

BotMode = Literal["webhook", "polling"]
LogFormat = Literal["json", "text"]

_VALID_LOG_LEVELS = frozenset({"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"})
_WEBHOOK_SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{1,256}$")


def _get_str(mapping: Any, key: str, default: str = "") -> str:
    if isinstance(mapping, Mapping):
        val = mapping.get(key)
    else:
        val = getattr(mapping, key, None)
    return str(val) if val is not None else default


def _parse_int(raw: str, *, field_name: str, min_val: int, max_val: int) -> int:
    try:
        val = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an integer.") from exc
    if not (min_val <= val <= max_val):
        raise ValueError(f"{field_name} must be between {min_val} and {max_val}.")
    return val


def _parse_float(raw: str, *, field_name: str, min_val: float, allow_zero: bool = False) -> float:
    try:
        val = float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a number.") from exc
    if (allow_zero and val < min_val) or (not allow_zero and val <= min_val):
        raise ValueError(f"{field_name} must be {'>=' if allow_zero else '>'} {min_val}.")
    return val


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings shared by polling, aiohttp webhook, and Cloudflare Worker."""

    telegram_bot_token: str | None
    telegram_webhook_secret: str
    bot_mode: BotMode
    drop_pending_updates: bool
    port: int
    access_policy: AccessPolicy
    provider_timeout: float
    initial_backoff: float
    max_attempts: int
    rate_limit_cooldown: float
    cache_maxsize: int
    cache_ttl_seconds: float
    log_level: str
    log_format: LogFormat
    honeybadger_api_key: str | None
    honeybadger_environment: str

    @classmethod
    def from_mapping(
        cls,
        env: Any,
        *,
        require_token: bool = True,
        require_webhook_secret: bool = False,
    ) -> Settings:
        bot_mode_raw = _get_str(env, "BOT_MODE", "webhook").strip().lower() or "webhook"
        if bot_mode_raw not in ("webhook", "polling"):
            raise ValueError("BOT_MODE must be polling or webhook")
        bot_mode: BotMode = "polling" if bot_mode_raw == "polling" else "webhook"

        token = _get_str(env, "TELEGRAM_BOT_TOKEN").strip() or None
        if require_token and not token:
            raise ValueError("TELEGRAM_BOT_TOKEN is required.")

        secret = _get_str(env, "TELEGRAM_WEBHOOK_SECRET").strip()
        if (require_webhook_secret or secret) and not _WEBHOOK_SECRET_RE.fullmatch(secret):
            raise ValueError("TELEGRAM_WEBHOOK_SECRET must be 1-256 characters of [A-Za-z0-9_-].")

        drop_pending = _get_str(env, "DROP_PENDING_UPDATES", "false").strip().lower() == "true"
        port = _parse_int(_get_str(env, "PORT", "8080") or "8080", field_name="PORT", min_val=1, max_val=65535)

        access_policy = AccessPolicy.from_values(
            _get_str(env, "ACCESS_MODE"),
            _get_str(env, "ALLOWED_CHAT_IDS"),
            _get_str(env, "ADMIN_USER_IDS"),
        )

        provider_timeout = _parse_float(
            _get_str(env, "PROVIDER_TIMEOUT", "10.0") or "10.0",
            field_name="PROVIDER_TIMEOUT",
            min_val=0.0,
        )
        initial_backoff = _parse_float(
            _get_str(env, "INITIAL_BACKOFF", "0.5") or "0.5",
            field_name="INITIAL_BACKOFF",
            min_val=0.0,
            allow_zero=True,
        )
        max_attempts = _parse_int(
            _get_str(env, "PROVIDER_MAX_ATTEMPTS", "2") or "2",
            field_name="PROVIDER_MAX_ATTEMPTS",
            min_val=1,
            max_val=5,
        )
        rate_cooldown = _parse_float(
            _get_str(env, "RATE_LIMIT_COOLDOWN", "2.0") or "2.0",
            field_name="RATE_LIMIT_COOLDOWN",
            min_val=0.0,
            allow_zero=True,
        )
        cache_maxsize = _parse_int(
            _get_str(env, "CACHE_MAXSIZE", "200") or "200",
            field_name="CACHE_MAXSIZE",
            min_val=1,
            max_val=50_000,
        )
        cache_ttl = _parse_float(
            _get_str(env, "CACHE_TTL_SECONDS", "45.0") or "45.0",
            field_name="CACHE_TTL_SECONDS",
            min_val=0.0,
            allow_zero=True,
        )

        log_level = (_get_str(env, "LOG_LEVEL", "INFO") or "INFO").strip().upper()
        if log_level not in _VALID_LOG_LEVELS:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(_VALID_LOG_LEVELS)}.")

        raw_fmt = _get_str(env, "LOG_FORMAT", "").strip().lower()
        if raw_fmt == "":
            log_format: LogFormat = "json" if _get_str(env, "RAILWAY_ENVIRONMENT").strip() else "text"
        elif raw_fmt in ("json", "text"):
            log_format = "json" if raw_fmt == "json" else "text"
        else:
            raise ValueError("LOG_FORMAT must be 'json' or 'text'.")

        hb_key = _get_str(env, "HONEYBADGER_API_KEY").strip() or None
        hb_env = (
            _get_str(env, "HONEYBADGER_ENVIRONMENT").strip()
            or _get_str(env, "RAILWAY_ENVIRONMENT").strip()
            or "development"
        )

        return cls(
            telegram_bot_token=token,
            telegram_webhook_secret=secret,
            bot_mode=bot_mode,
            drop_pending_updates=drop_pending,
            port=port,
            access_policy=access_policy,
            provider_timeout=provider_timeout,
            initial_backoff=initial_backoff,
            max_attempts=max_attempts,
            rate_limit_cooldown=rate_cooldown,
            cache_maxsize=cache_maxsize,
            cache_ttl_seconds=cache_ttl,
            log_level=log_level,
            log_format=log_format,
            honeybadger_api_key=hb_key,
            honeybadger_environment=hb_env,
        )
