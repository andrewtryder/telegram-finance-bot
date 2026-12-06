"""Thin PTB adapter for /chart command."""

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from bot.commands._adapter import dispatch_ptb_command
from bot.utils import command_guard


@command_guard
async def chart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await dispatch_ptb_command("chart", update, context, chat_action=ChatAction.UPLOAD_PHOTO)
