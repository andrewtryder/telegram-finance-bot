import json
import logging
import os
from datetime import datetime, timezone

from dotenv import load_dotenv

from finance_core.security import AccessConfigError, AccessPolicy, redact_secrets

# Load environment variables
load_dotenv()


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log line for Railway-friendly structured logs."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def _configure_logging() -> logging.Logger:
    level = getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO)
    log_format_env = os.getenv("LOG_FORMAT", "").lower().strip()
    use_json = log_format_env == "json" or (not log_format_env and bool(os.getenv("RAILWAY_ENVIRONMENT")))

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    handler = logging.StreamHandler()
    if use_json:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
    root.addHandler(handler)

    logging.getLogger("httpx").setLevel(logging.WARNING)
    return logging.getLogger("bot")


LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logger = _configure_logging()

# Constants
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
HONEYBADGER_API_KEY = os.getenv("HONEYBADGER_API_KEY")
HONEYBADGER_ENVIRONMENT = os.getenv("HONEYBADGER_ENVIRONMENT") or os.getenv("RAILWAY_ENVIRONMENT") or "development"
PROVIDER_TIMEOUT = float(os.getenv("PROVIDER_TIMEOUT", "10.0"))
INITIAL_BACKOFF = float(os.getenv("INITIAL_BACKOFF", "0.5"))
MAX_SEARCH_LEN = 64
DATA_DIR = os.getenv("DATA_DIR", "./data")


BOT_MODE = os.getenv("BOT_MODE", "webhook").strip().lower()
DROP_PENDING_UPDATES = os.getenv("DROP_PENDING_UPDATES", "false").strip().lower() == "true"

# Legacy feature warnings
if os.getenv("STORAGE_BACKEND"):
    backend_val = os.getenv("STORAGE_BACKEND", "").strip().lower()
    if backend_val not in ("none", ""):
        logger.warning(
            "STORAGE_BACKEND=%s is deprecated. The bot is now fully stateless and does not use a database.",
            backend_val,
        )
if os.getenv("WATCHLIST_ENABLED"):
    logger.warning("WATCHLIST_ENABLED is deprecated. Watchlists have been retired; the bot is now fully stateless.")
if os.getenv("ALERTS_ENABLED"):
    logger.warning("ALERTS_ENABLED is deprecated. Price alerts have been retired; the bot is now fully stateless.")


ACCESS_MODE = os.getenv("ACCESS_MODE", "").strip().lower()
ACCESS_CONFIG_ERROR: str | None = None

ALLOWED_CHAT_IDS: set[int] = set()
ADMIN_USER_IDS: set[int] = set()

ALLOWED_CHAT_IDS_ENV = os.getenv("ALLOWED_CHAT_IDS")
ADMIN_USER_IDS_ENV = os.getenv("ADMIN_USER_IDS")

try:
    _initial_policy = AccessPolicy.from_values(ACCESS_MODE, ALLOWED_CHAT_IDS_ENV, ADMIN_USER_IDS_ENV)
    for _warning in _initial_policy.warnings:
        logger.warning(_warning)
    ALLOWED_CHAT_IDS = set(_initial_policy.allowed_chat_ids)
    ADMIN_USER_IDS = set(_initial_policy.admin_user_ids)
    if (
        not ACCESS_MODE
        and ALLOWED_CHAT_IDS_ENV
        and "0" in [p.strip().strip("'\"") for p in ALLOWED_CHAT_IDS_ENV.split(",") if p.strip()]
    ):
        ALLOWED_CHAT_IDS.add(0)
except AccessConfigError as _exc:
    ACCESS_CONFIG_ERROR = str(_exc)
    logger.error("Invalid access configuration: %s", ACCESS_CONFIG_ERROR)


def get_access_policy(allowed_override: set[int] | None = None) -> AccessPolicy:
    """Build an AccessPolicy from current config state, failing closed on invalid settings."""
    if ACCESS_CONFIG_ERROR:
        raise AccessConfigError(ACCESS_CONFIG_ERROR)

    allowed = ALLOWED_CHAT_IDS if allowed_override is None else allowed_override
    mode = (ACCESS_MODE or "").strip().lower()

    if mode == "private":
        if not allowed or 0 in allowed:
            raise AccessConfigError("ACCESS_MODE=private requires non-empty non-zero ALLOWED_CHAT_IDS.")
        return AccessPolicy(
            mode="private",
            allowed_chat_ids=frozenset(allowed),
            admin_user_ids=frozenset(ADMIN_USER_IDS),
        )
    if mode == "public":
        return AccessPolicy(
            mode="public",
            allowed_chat_ids=frozenset(),
            admin_user_ids=frozenset(ADMIN_USER_IDS),
        )
    if mode == "":
        if not allowed or 0 in allowed:
            return AccessPolicy(
                mode="public",
                allowed_chat_ids=frozenset(),
                admin_user_ids=frozenset(ADMIN_USER_IDS),
            )
        return AccessPolicy(
            mode="private",
            allowed_chat_ids=frozenset(allowed),
            admin_user_ids=frozenset(ADMIN_USER_IDS),
        )
    raise AccessConfigError("ACCESS_MODE must be 'public' or 'private'.")


def validate_config() -> None:
    if BOT_MODE not in ("polling", "webhook"):
        raise ValueError("BOT_MODE must be polling or webhook")
    get_access_policy()


INDEX_MAPPING = {"^GSPC": "S&P 500", "^DJI": "Dow Jones", "^IXIC": "Nasdaq"}
FUTURES_MAPPING = {"ES=F": "S&P 500 Futures", "NQ=F": "Nasdaq 100 Futures", "YM=F": "Dow Futures"}


def init_honeybadger() -> bool:
    """Configure Honeybadger when an API key is present. Returns True if enabled."""
    if not HONEYBADGER_API_KEY:
        logger.info("HONEYBADGER_API_KEY not set; error reporting disabled.")
        return False

    from honeybadger import honeybadger

    honeybadger.configure(
        api_key=HONEYBADGER_API_KEY,
        environment=HONEYBADGER_ENVIRONMENT,
    )
    logger.info(f"Honeybadger enabled (environment={HONEYBADGER_ENVIRONMENT}).")
    return True


def is_network_timeout(error: BaseException | None) -> bool:
    """Return True if the error represents a transient network timeout."""
    if error is None:
        return False

    candidates = [error]
    if getattr(error, "__cause__", None):
        candidates.append(error.__cause__)
    if getattr(error, "__context__", None):
        candidates.append(error.__context__)

    for err in candidates:
        if err is None:
            continue
        err_type = type(err)
        name = err_type.__name__

        if isinstance(err, TimeoutError):
            return True
        if name in ("TimedOut", "NetworkTimeout") or "Timeout" in name:
            return True

        try:
            from telegram.error import NetworkError, TimedOut

            if isinstance(err, TimedOut):
                return True
            if isinstance(err, NetworkError) and ("timeout" in str(err).lower() or "timed out" in str(err).lower()):
                return True
        except ImportError:
            pass

        try:
            import httpx

            if isinstance(err, httpx.TimeoutException):
                return True
        except ImportError:
            pass

        msg = str(err).lower()
        if "timed out" in msg or "timeout" in msg:
            if any(k in msg for k in ("network", "connect", "read", "pool", "socket", "request")):
                return True

    return False


def notify_honeybadger(error: BaseException | None, **context) -> None:
    """Report an exception to Honeybadger when configured."""
    if not HONEYBADGER_API_KEY or error is None:
        return

    if is_network_timeout(error):
        logger.debug(f"Skipping Honeybadger notification for network timeout: {error}")
        return

    try:
        from honeybadger import honeybadger

        secrets = (TELEGRAM_BOT_TOKEN, HONEYBADGER_API_KEY)
        sanitized_context = {k: redact_secrets(v, secrets) if isinstance(v, str) else v for k, v in context.items()}
        honeybadger.notify(error, context=sanitized_context or None)
    except Exception as e:
        logger.error(
            "Failed to notify Honeybadger: %s", redact_secrets(str(e), (TELEGRAM_BOT_TOKEN, HONEYBADGER_API_KEY))
        )
