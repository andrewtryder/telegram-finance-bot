"""Thin PTB transport adapter bridging Telegram updates to finance_core.commands.CommandDispatcher."""

from __future__ import annotations

from telegram import ReplyKeyboardRemove, Update
from telegram.constants import ChatAction
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from bot import config
from bot.config import logger
from bot.metrics import _REGISTRY as BOT_METRICS_REGISTRY
from bot.providers import YFinanceProvider
from bot.utils import RATE_LIMITER
from finance_core.commands import CommandDispatcher
from finance_core.domain import CommandRequest, CommandResponse
from finance_core.providers import MarketDataProvider

_DEFAULT_PROVIDER: MarketDataProvider = YFinanceProvider(timeout=config.PROVIDER_TIMEOUT)


def get_provider(context: ContextTypes.DEFAULT_TYPE) -> MarketDataProvider:
    bot_data = getattr(context, "bot_data", None)
    if isinstance(bot_data, dict) and "provider" in bot_data:
        return bot_data["provider"]
    return _DEFAULT_PROVIDER


async def dispatch_ptb_command(
    command: str,
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    *,
    chat_action: ChatAction | None = None,
    enforce_guards: bool = False,
) -> None:
    """Translate a PTB Update/Context into CommandRequest, dispatch, and deliver CommandResponse."""
    message = update.effective_message
    if message is None:
        logger.warning("Ignoring /%s update without an effective message", command)
        return

    logger.info("Command received: /%s", command)

    if chat_action is not None:
        try:
            await context.bot.send_chat_action(chat_id=message.chat_id, action=chat_action)
        except Exception as exc:
            logger.debug("Ignoring send_chat_action failure: %s", type(exc).__name__)

    user = update.effective_user
    chat = update.effective_chat
    req = CommandRequest(
        command=command,
        args=tuple(context.args or ()),
        chat_id=chat.id if chat else None,
        user_id=user.id if user else None,
        chat_type=str(chat.type) if chat and chat.type else None,
        user_first_name=user.first_name if user and user.first_name else "there",
    )

    bot_data = getattr(context, "bot_data", None)
    is_dict = isinstance(bot_data, dict)
    settings = bot_data.get("settings") if is_dict else None
    policy = settings.access_policy if settings is not None else config.get_access_policy()
    cache = bot_data.get("cache") if is_dict else None
    rate_limiter = bot_data.get("rate_limiter", RATE_LIMITER) if is_dict else RATE_LIMITER
    metrics = bot_data.get("metrics", BOT_METRICS_REGISTRY) if is_dict else BOT_METRICS_REGISTRY

    dispatcher = CommandDispatcher(
        provider=get_provider(context),
        access_policy=policy,
        rate_limiter=rate_limiter,
        metrics=metrics,
        runtime_label="Python",
        provider_name="yfinance",
        enforce_guards=enforce_guards,
        cache=cache,
    )
    resp: CommandResponse = await dispatcher.dispatch(req)
    await _deliver_ptb_response(message, resp)


async def _deliver_ptb_response(message, resp: CommandResponse) -> None:
    if resp.image_png is not None:
        caption = resp.caption or "Chart generated."
        try:
            await message.reply_photo(photo=resp.image_png, caption=resp.caption or "")
        except BadRequest as exc:
            logger.warning("Failed to send photo (%s). Falling back to text caption.", type(exc).__name__)
            await message.reply_text(caption)
        return
    if resp.text is None:
        return
    kwargs: dict = {"parse_mode": resp.parse_mode}
    if resp.disable_web_page_preview:
        kwargs["disable_web_page_preview"] = True
    if resp.remove_reply_keyboard:
        kwargs["reply_markup"] = ReplyKeyboardRemove()
    await message.reply_text(resp.text, **kwargs)
