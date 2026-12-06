"""Thin PTB adapter for /admin command."""

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from bot import config
from bot.commands._adapter import dispatch_ptb_command
from bot.config import logger
from bot.utils import command_guard


def _is_admin(user_id: int | None) -> bool:
    return config.get_access_policy().is_admin(user_id)


@command_guard
async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if message is None:
        logger.warning("Ignoring /admin update without an effective message")
        return

    user = update.effective_user
    chat = update.effective_chat
    bot_data = getattr(context, "bot_data", None)
    settings = bot_data.get("settings") if isinstance(bot_data, dict) else None
    policy = settings.access_policy if settings is not None else config.get_access_policy()
    allowed, denial = policy.can_view_admin_stats(
        user.id if user else None,
        str(chat.type) if chat and chat.type else None,
    )
    if not allowed:
        logger.info("Command received: /admin")
        await message.reply_text(denial or "Access denied.", parse_mode="HTML")
        return

    await dispatch_ptb_command("admin", update, context, chat_action=ChatAction.TYPING)
