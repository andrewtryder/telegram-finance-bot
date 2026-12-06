"""Shared command registry, parsing, and dispatcher."""

from .dispatcher import CommandDispatcher
from .parsing import ALLOWED_CHART_PERIODS, MAX_SEARCH_LEN, ParsedCommand, parse_command_text
from .registry import COMMAND_SPECS, CommandSpec, get_help_text, resolve_command_name

__all__ = [
    "ALLOWED_CHART_PERIODS",
    "COMMAND_SPECS",
    "CommandDispatcher",
    "CommandSpec",
    "MAX_SEARCH_LEN",
    "ParsedCommand",
    "get_help_text",
    "parse_command_text",
    "resolve_command_name",
]
