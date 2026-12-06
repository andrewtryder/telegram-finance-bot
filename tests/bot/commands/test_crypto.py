from unittest.mock import AsyncMock, MagicMock

import pytest
from telegram import Chat, Message, Update, User
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from bot import config
from bot.commands.crypto import crypto
from bot.utils import USER_COOLDOWNS
from finance_core.domain import InstrumentType, MarketSession
from tests.conftest import FakeMarketDataProvider, make_sample_quote


@pytest.fixture(autouse=True)
def reset_states():
    config.ALLOWED_CHAT_IDS.clear()
    USER_COOLDOWNS.clear()


@pytest.fixture
def mock_update():
    update = MagicMock(spec=Update)
    update.effective_user = MagicMock(spec=User)
    update.effective_user.first_name = "TestUser"
    update.effective_user.id = 11111
    update.message = AsyncMock(spec=Message)
    update.message.reply_text = AsyncMock()
    update.effective_message = update.message
    update.effective_message.chat_id = 12345
    update.effective_chat = MagicMock(spec=Chat)
    update.effective_chat.id = 12345
    update.effective_chat.type = ChatType.PRIVATE
    return update


@pytest.fixture
def mock_context():
    context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    context.args = []
    context.bot = MagicMock()
    context.bot.send_chat_action = AsyncMock()
    context.bot_data = {}
    return context


@pytest.mark.asyncio
async def test_crypto_command_with_args_no_usd(mock_update, mock_context):
    provider = FakeMarketDataProvider(
        quotes={
            "BTC-USD": make_sample_quote(
                "BTC-USD",
                display_symbol="BTC/USD",
                name="Bitcoin USD",
                price=50000.0,
                previous_close=49000.0,
                instrument_type=InstrumentType.CRYPTO,
                session=MarketSession.CONTINUOUS,
            )
        }
    )
    mock_context.bot_data = {"provider": provider}
    mock_context.args = ["BTC"]

    await crypto(mock_update, mock_context)

    assert ("get_quote", "BTC-USD") in provider.calls
    assert mock_update.message.reply_text.call_count == 1
    args, kwargs = mock_update.message.reply_text.call_args
    assert "BTC/USD" in args[0]
    assert "$50,000.00" in args[0]
    assert kwargs["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_crypto_command_without_args(mock_update, mock_context):
    mock_context.args = []

    await crypto(mock_update, mock_context)

    mock_update.message.reply_text.assert_called_once()
    assert "Please provide a crypto symbol" in mock_update.message.reply_text.call_args[0][0]
    assert mock_update.message.reply_text.call_args[1]["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_crypto_command_invalid_args(mock_update, mock_context):
    mock_context.args = ["BTC_invalid$"]

    await crypto(mock_update, mock_context)

    mock_update.message.reply_text.assert_called_once()
    assert "Invalid crypto symbol format" in mock_update.message.reply_text.call_args[0][0]
    assert mock_update.message.reply_text.call_args[1]["parse_mode"] == "HTML"
