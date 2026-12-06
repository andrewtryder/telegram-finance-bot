"""Thin PTB adapters for /stock, /stockinfo, /stocknews, and /marketcap commands."""

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from bot.commands._adapter import dispatch_ptb_command
from bot.utils import command_guard


@command_guard
async def stock(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await dispatch_ptb_command("stock", update, context, chat_action=ChatAction.TYPING)


@command_guard
async def stockinfo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await dispatch_ptb_command("stockinfo", update, context, chat_action=ChatAction.TYPING)


@command_guard
async def stocknews(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await dispatch_ptb_command("stocknews", update, context, chat_action=ChatAction.TYPING)


@command_guard
async def marketcap(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await dispatch_ptb_command("marketcap", update, context, chat_action=ChatAction.TYPING)
