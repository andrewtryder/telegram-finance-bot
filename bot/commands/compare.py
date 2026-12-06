"""Thin PTB adapter for /compare command."""

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from bot.commands._adapter import dispatch_ptb_command
from bot.utils import command_guard


@command_guard
async def compare(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await dispatch_ptb_command("compare", update, context, chat_action=ChatAction.TYPING)
