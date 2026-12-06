"""Thin PTB adapter for /start, /help, retired commands, and bot command setup."""

from telegram import (
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    Update,
)
from telegram.ext import Application, ContextTypes

from bot.commands._adapter import dispatch_ptb_command
from bot.utils import command_guard
from finance_core.commands.registry import get_help_text as get_help_text


async def setup_commands(application: Application) -> None:
    await application.bot.delete_my_commands(scope=BotCommandScopeAllPrivateChats())
    await application.bot.delete_my_commands(scope=BotCommandScopeAllGroupChats())
    await application.bot.delete_my_commands()


async def _ignore_non_command_group_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pass


@command_guard
async def retired_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await dispatch_ptb_command("alert", update, context)


@command_guard
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await dispatch_ptb_command("start", update, context)
