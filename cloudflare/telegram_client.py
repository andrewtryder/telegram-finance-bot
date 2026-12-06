"""Cloudflare Worker Telegram Bot API HTTP client."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from collections.abc import Callable
from typing import Any

from finance_core.domain import CommandResponse
from finance_core.security import redact_secrets, truncate_telegram_caption, truncate_telegram_text


class TelegramDeliveryError(RuntimeError):
    """Raised when Telegram Bot API delivery fails, preserving retryability."""

    def __init__(self, message: str, *, retryable: bool = False, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


def parse_retry_after(data: dict) -> float | None:
    params = data.get("parameters") if isinstance(data, dict) else None
    if isinstance(params, dict):
        raw = params.get("retry_after")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
            return float(raw)
    return None


def get_env_val(env: Any, key: str, default: str = "") -> str:
    if hasattr(env, key):
        val = getattr(env, key)
        return str(val) if val is not None else default
    if isinstance(env, dict):
        val = env.get(key)
        return str(val) if val is not None else default
    return default


async def timed_fetch(
    fetcher: Any,
    url: str,
    options: dict | None = None,
    timeout: float = 10.0,  # noqa: ASYNC109 -- bounded wrapper enforces timeout and redacts URLs on TimeoutError
    secrets_to_redact: tuple[str | None, ...] = (),
) -> Any:
    if fetcher is None:
        raise RuntimeError("No HTTP fetcher available in this runtime")
    opts = options or {}
    try:
        try:
            req = fetcher(url, **opts)
        except TypeError:
            req = fetcher(url, opts)
        return await asyncio.wait_for(req, timeout=timeout)
    except TimeoutError:
        safe_url = redact_secrets(url, secrets_to_redact)
        raise RuntimeError(f"HTTP fetch timed out after {timeout}s: {safe_url}") from None
    except Exception as exc:
        safe_err = redact_secrets(str(exc), secrets_to_redact)
        raise RuntimeError(f"HTTP fetch failed: {safe_err}") from None


async def telegram_call(
    env: Any,
    method: str,
    body: dict | None = None,
    *,
    fetcher: Any = None,
) -> Any:
    token = get_env_val(env, "TELEGRAM_BOT_TOKEN")
    url = f"https://api.telegram.org/bot{token}/{method}"
    req_body = dict(body or {})
    if method == "sendMessage" and isinstance(req_body.get("text"), str):
        req_body["text"] = truncate_telegram_text(req_body["text"])
    payload = json.dumps(req_body)
    response = await timed_fetch(
        fetcher,
        url,
        {
            "method": "POST",
            "headers": {"content-type": "application/json"},
            "body": payload,
        },
        secrets_to_redact=(token,),
    )
    text = await response.text()
    data = json.loads(text)
    status = getattr(response, "status", 200)
    if status >= 400 or not data.get("ok"):
        safe_data = redact_secrets(str(data), (token,))
        retry_after = parse_retry_after(data)
        retryable = status == 429 or status >= 500 or retry_after is not None
        raise TelegramDeliveryError(
            f"Telegram {method} failed: {safe_data}",
            retryable=retryable,
            retry_after=retry_after,
        )
    return data.get("result")


async def send_photo_call(
    env: Any,
    chat_id: int,
    photo: bytes,
    caption: str,
    *,
    fetcher: Any = None,
) -> None:
    token = get_env_val(env, "TELEGRAM_BOT_TOKEN")
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    safe_caption = truncate_telegram_caption(caption)
    boundary = f"----CloudflarePythonWorkerBoundary{secrets.token_hex(12)}"
    body = (
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="chat_id"\r\n\r\n{chat_id}\r\n'
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="caption"\r\n\r\n{safe_caption}\r\n'
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="photo"; filename="chart.png"\r\n'
            f"Content-Type: image/png\r\n\r\n"
        ).encode()
        + photo
        + f"\r\n--{boundary}--\r\n".encode()
    )

    response = await timed_fetch(
        fetcher,
        url,
        {
            "method": "POST",
            "headers": {"content-type": f"multipart/form-data; boundary={boundary}"},
            "body": body,
        },
        secrets_to_redact=(token,),
    )
    text = await response.text()
    data = json.loads(text)
    status = getattr(response, "status", 200)
    if status >= 400 or not data.get("ok"):
        safe_data = redact_secrets(str(data), (token,))
        retry_after = parse_retry_after(data)
        retryable = status == 429 or status >= 500 or retry_after is not None
        raise TelegramDeliveryError(
            f"Telegram sendPhoto failed: {safe_data}",
            retryable=retryable,
            retry_after=retry_after,
        )


async def deliver_telegram_response(
    env: Any,
    chat_id: int,
    resp: CommandResponse,
    *,
    send_message_fn: Callable[..., Any],
    send_photo_fn: Callable[..., Any],
    token: str,
) -> None:
    """Deliver a CommandResponse through Telegram Bot API with HTML/photo fallbacks."""
    if resp.image_png is not None:
        try:
            await send_photo_fn(env, chat_id, resp.image_png, resp.caption or "Chart generated.")
        except TelegramDeliveryError as pe:
            if pe.retryable:
                raise
            print(f"[WARN] Failed to send photo ({redact_secrets(str(pe), (token,))}). Retrying caption...")
            await send_message_fn(env, "sendMessage", {"chat_id": chat_id, "text": resp.caption or "Chart generated."})
        except Exception as pe:
            print(f"[WARN] Failed to send photo ({redact_secrets(str(pe), (token,))}). Retrying caption...")
            await send_message_fn(env, "sendMessage", {"chat_id": chat_id, "text": resp.caption or "Chart generated."})
        return

    if resp.text is None:
        return

    payload: dict[str, Any] = {"chat_id": chat_id, "text": resp.text, "parse_mode": resp.parse_mode}
    if resp.disable_web_page_preview:
        payload["disable_web_page_preview"] = True
    try:
        await send_message_fn(env, "sendMessage", payload)
    except TelegramDeliveryError as send_err:
        if send_err.retryable:
            raise
        print(f"[WARN] Failed to send HTML message ({redact_secrets(str(send_err), (token,))}). Retrying plain text...")
        clean_text = re.sub(r"<[^>]+>", "", resp.text)
        await send_message_fn(env, "sendMessage", {"chat_id": chat_id, "text": clean_text})
    except Exception as send_err:
        print(f"[WARN] Failed to send HTML message ({redact_secrets(str(send_err), (token,))}). Retrying plain text...")
        clean_text = re.sub(r"<[^>]+>", "", resp.text)
        await send_message_fn(env, "sendMessage", {"chat_id": chat_id, "text": clean_text})
