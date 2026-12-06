from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from bot import config
from bot.config import logger
from bot.metrics import format_stats_html
from bot.utils import command_guard


def _is_admin(user_id: int | None) -> bool:
    return config.get_access_policy().is_admin(user_id)


@command_guard
async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if message is None:
        logger.warning("Ignoring /admin update without an effective message")
        return

    logger.info("Command received: /admin")

    user = update.effective_user
    chat = update.effective_chat
    policy = config.get_access_policy()
    allowed, denial_reason = policy.can_view_admin_stats(
        user.id if user else None,
        str(chat.type) if chat and chat.type else None,
    )
    if not allowed:
        await message.reply_text(denial_reason or "Access denied.", parse_mode="HTML")
        return

    try:
        await context.bot.send_chat_action(chat_id=message.chat_id, action=ChatAction.TYPING)
    except Exception:
        pass

    args = [a.lower() for a in (context.args or [])]
    action = args[0] if args else "stats"

    if action in ("stats", "status", "metrics"):
        await message.reply_text(format_stats_html(), parse_mode="HTML")
        return

    await message.reply_text(
        "Usage: <code>/admin stats</code>",
        parse_mode="HTML",
    )
