"""Thin Cloudflare Python Worker HTTP webhook transport adapter."""

from __future__ import annotations

import hmac
import json
import re
import urllib.parse
from typing import Any

from cloudflare.providers import YahooHTTPProvider
from cloudflare.telegram_client import (
    TelegramDeliveryError,
    deliver_telegram_response,
    get_env_val,
    send_photo_call,
    telegram_call,
)
from cloudflare.telegram_client import timed_fetch as _client_timed_fetch
from finance_core.commands import CommandDispatcher, parse_command_text
from finance_core.domain import CommandRequest, CommandResponse
from finance_core.infrastructure import AcquireResult, AsyncTTLCache, MetricsRegistry, UpdateDeduplicator
from finance_core.security import AccessConfigError, AccessPolicy, RateLimiter, redact_secrets, redact_url

try:
    from workers import Response  # type: ignore
    from workers import fetch as cf_fetch
except ImportError:
    cf_fetch = None

    class Response:  # type: ignore
        def __init__(self, body="", status=200, headers=None):
            self.body = body
            self.status = status
            self.headers = headers or {}

        @classmethod
        def json(cls, data, status=200, headers=None):
            h = {"content-type": "application/json"}
            if headers:
                h.update(headers)
            return cls(json.dumps(data), status=status, headers=h)

        async def text(self):
            if isinstance(self.body, bytes):
                return self.body.decode("utf-8")
            return str(self.body)


METRICS_REGISTRY = MetricsRegistry(scope="isolate-local")
CACHE = AsyncTTLCache(maxsize=200, default_ttl=45.0, metrics=METRICS_REGISTRY)
UPDATE_DEDUPLICATOR = UpdateDeduplicator(max_completed=1000, wait_timeout=10.0)
recent_updates = UPDATE_DEDUPLICATOR.completed
# Isolate-local rate limiter (independent of authorization; does not span isolates)
RATE_LIMITER = RateLimiter(user_cooldown=2.0)


async def timed_fetch(
    url: str,
    options: dict | None = None,
    timeout: float = 10.0,  # noqa: ASYNC109 -- Fetcher protocol adapter forwarding explicit timeout
    secrets: tuple[str | None, ...] = (),
) -> Any:
    return await _client_timed_fetch(cf_fetch, url, options=options, timeout=timeout, secrets_to_redact=secrets)


PROVIDER = YahooHTTPProvider(fetcher=timed_fetch)


def sanitize_url(url: str) -> str:
    """Strip sensitive bot tokens from Telegram API URLs."""
    return redact_url(url)


def same_secret(actual: str, expected: str) -> bool:
    return hmac.compare_digest(actual.encode("utf-8"), expected.encode("utf-8"))


async def telegram(env: Any, method: str, body: dict | None = None) -> Any:
    return await telegram_call(env, method, body, fetcher=cf_fetch)


async def send_photo(env: Any, chat_id: int, photo: bytes, caption: str) -> None:
    await send_photo_call(env, chat_id, photo, caption, fetcher=cf_fetch)


def validate_webhook_config(env: Any) -> AccessPolicy:
    mode = get_env_val(env, "BOT_MODE", "webhook")
    if mode != "webhook":
        raise ValueError("BOT_MODE must be webhook")
    token = get_env_val(env, "TELEGRAM_BOT_TOKEN")
    secret = get_env_val(env, "TELEGRAM_WEBHOOK_SECRET")
    if not token or not re.match(r"^[A-Za-z0-9_-]{1,256}$", secret):
        raise ValueError("Telegram token and valid webhook secret are required")
    return AccessPolicy.from_values(
        get_env_val(env, "ACCESS_MODE"),
        get_env_val(env, "ALLOWED_CHAT_IDS"),
        get_env_val(env, "ADMIN_USER_IDS"),
    )


def _build_dispatcher(policy: AccessPolicy, *, enforce_guards: bool = False) -> CommandDispatcher:
    return CommandDispatcher(
        provider=PROVIDER,
        access_policy=policy,
        rate_limiter=RATE_LIMITER,
        metrics=METRICS_REGISTRY,
        runtime_label="Cloudflare Python Worker",
        provider_name="yahoo",
        enforce_guards=enforce_guards,
        cache=CACHE,
    )


async def reply_for(command: str, args: list[str], message: dict, env: Any) -> Any:
    """Execute a command via shared CommandDispatcher and return text or {'image', 'caption'}."""
    policy = AccessPolicy.from_values(
        get_env_val(env, "ACCESS_MODE"),
        get_env_val(env, "ALLOWED_CHAT_IDS"),
        get_env_val(env, "ADMIN_USER_IDS"),
    )
    chat_obj = message.get("chat") or {}
    from_obj = message.get("from") or {}
    req = CommandRequest(
        command=command,
        args=tuple(args),
        chat_id=chat_obj.get("id") if isinstance(chat_obj.get("id"), int) else None,
        user_id=from_obj.get("id") if isinstance(from_obj.get("id"), int) else None,
        chat_type=str(chat_obj.get("type") or ""),
        user_first_name=str(from_obj.get("first_name") or "there"),
    )
    resp = await _build_dispatcher(policy, enforce_guards=False).dispatch(req)
    if resp.image_png is not None:
        return {"image": resp.image_png, "caption": resp.caption or "Chart generated."}
    return resp.text


async def handle_request(request: Any, env: Any) -> Response:
    req_url = str(getattr(request, "url", ""))
    path = urllib.parse.urlparse(req_url).path
    method = str(getattr(request, "method", "GET")).upper()

    if method == "GET" and path == "/health":
        return Response.json({"ok": True})
    if method != "POST" or path != "/webhook":
        return Response("Not found", status=404)

    try:
        policy = validate_webhook_config(env)
    except (ValueError, AccessConfigError) as e:
        print(f"[ERROR] validate_webhook_config failed: {type(e).__name__}")
        return Response("Service unavailable", status=503)

    req_headers = getattr(request, "headers", {})
    if hasattr(req_headers, "get"):
        supplied = req_headers.get("X-Telegram-Bot-Api-Secret-Token", "") or req_headers.get(
            "x-telegram-bot-api-secret-token", ""
        )
        raw_content_len = req_headers.get("content-length")
    else:
        supplied, raw_content_len = "", None

    if not same_secret(supplied, get_env_val(env, "TELEGRAM_WEBHOOK_SECRET")):
        return Response("Forbidden", status=403)

    if raw_content_len is not None and str(raw_content_len).strip() != "":
        try:
            content_len = int(str(raw_content_len).strip())
        except ValueError:
            return Response("Bad request", status=400)
        if content_len < 0:
            return Response("Bad request", status=400)
        if content_len > 1048576:
            return Response("Too large", status=413)

    try:
        if hasattr(request, "text"):
            raw_body = await request.text()
        elif hasattr(request, "body"):
            raw_body = request.body.decode("utf-8") if isinstance(request.body, bytes) else request.body
        else:
            raw_body = ""
        if len(raw_body.encode("utf-8")) > 1048576:
            return Response("Too large", status=413)
        update = json.loads(raw_body)
        update_id = update.get("update_id")
        if not isinstance(update_id, int) or isinstance(update_id, bool) or update_id < 0:
            raise ValueError
    except Exception:
        return Response("Bad request", status=400)

    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict) or not isinstance(message.get("text"), str):
        return Response.json({"ok": True})
    chat_obj = message.get("chat")
    chat_id = chat_obj.get("id") if isinstance(chat_obj, dict) else None
    if not isinstance(chat_id, int) or isinstance(chat_id, bool):
        return Response.json({"ok": True})

    parsed = parse_command_text(message["text"])
    if parsed is None:
        return Response.json({"ok": True})

    outcome = await UPDATE_DEDUPLICATOR.acquire(update_id)
    if outcome == AcquireResult.DUPLICATE_COMPLETED:
        METRICS_REGISTRY.record_duplicate()
        return Response.json({"ok": True, "duplicate": True})
    if outcome in (AcquireResult.DUPLICATE_FAILED, AcquireResult.DUPLICATE_TIMEOUT):
        return Response("Service unavailable", status=503)

    chat_type = str(chat_obj.get("type") or "unknown")
    raw_uid = (message.get("from") or {}).get("id")
    user_id = raw_uid if isinstance(raw_uid, int) and not isinstance(raw_uid, bool) else None
    print(f"[INFO] Processing update {update_id}: command=/{parsed.command}, chat_type={chat_type}")

    token = get_env_val(env, "TELEGRAM_BOT_TOKEN")
    succeeded = False
    try:
        if not policy.is_chat_authorized(chat_id):
            print(f"[WARN] Unauthorized chat attempt (chat_type={chat_type})")
            resp = CommandResponse(text="Access denied. This bot is private.")
        else:
            if parsed.mention:
                me = await telegram(env, "getMe")
                my_username = str((me or {}).get("username") or "").lower()
                if parsed.mention.lower() != my_username:
                    succeeded = True
                    await UPDATE_DEDUPLICATOR.complete(update_id)
                    return Response.json({"ok": True})

            rate_result = RATE_LIMITER.check(chat_id, user_id, command=parsed.command)
            if not rate_result.allowed:
                print(f"[WARN] Rate limit hit in chat_type={chat_type} ({rate_result.reason})")
                METRICS_REGISTRY.record_rate_limited()
                resp = CommandResponse(text="Too many requests. Please wait a moment.")
            else:
                METRICS_REGISTRY.record_command(parsed.command)
                raw_reply = await reply_for(parsed.command, list(parsed.args), message, env)
                if isinstance(raw_reply, dict) and "image" in raw_reply:
                    resp = CommandResponse(image_png=raw_reply["image"], caption=raw_reply.get("caption"))
                else:
                    resp = CommandResponse(text=raw_reply)

        await deliver_telegram_response(
            env,
            chat_id,
            resp,
            send_message_fn=telegram,
            send_photo_fn=send_photo,
            token=token,
        )
        succeeded = True
        await UPDATE_DEDUPLICATOR.complete(update_id)
        return Response.json({"ok": True})
    except TelegramDeliveryError as de:
        print(f"[ERROR] Telegram delivery error on update {update_id}: {redact_secrets(str(de), (token,))}")
        METRICS_REGISTRY.record_delivery_error()
        METRICS_REGISTRY.record_error()
        if de.retryable:
            headers = {"Retry-After": str(int(de.retry_after))} if de.retry_after else None
            return Response("Service unavailable", status=503, headers=headers)
        succeeded = True
        await UPDATE_DEDUPLICATOR.complete(update_id)
        return Response.json({"ok": True, "error": "delivery_error"})
    except Exception as e:
        print(f"[ERROR] Exception processing update {update_id}: {redact_secrets(str(e), (token,))}")
        METRICS_REGISTRY.record_error()
        succeeded = True
        await UPDATE_DEDUPLICATOR.complete(update_id)
        return Response.json({"ok": True, "error": "internal_error"})
    finally:
        if not succeeded:
            await UPDATE_DEDUPLICATOR.fail(update_id)
