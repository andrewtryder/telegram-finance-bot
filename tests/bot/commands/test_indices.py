from unittest.mock import AsyncMock, MagicMock

import pytest
from telegram import Chat, Message, Update, User
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from bot import config
from bot.commands.indices import indices
from bot.utils import USER_COOLDOWNS
from finance_core.domain import InstrumentType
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
async def test_indices_command(mock_update, mock_context):
    provider = FakeMarketDataProvider(
        quotes={
            "^GSPC": make_sample_quote(
                "^GSPC", price=5432.10, previous_close=5407.77, instrument_type=InstrumentType.INDEX
            ),
            "^DJI": make_sample_quote(
                "^DJI", price=42100.50, previous_close=42151.08, instrument_type=InstrumentType.INDEX
            ),
            "^IXIC": make_sample_quote(
                "^IXIC", price=17800.25, previous_close=17644.97, instrument_type=InstrumentType.INDEX
            ),
        }
    )
    mock_context.bot_data = {"provider": provider}

    await indices(mock_update, mock_context)

    mock_update.message.reply_text.assert_called_once()
    args, kwargs = mock_update.message.reply_text.call_args
    assert "Major Market Indices" in args[0]
    assert "S&amp;P 500" in args[0]
    assert "5,432.10" in args[0]
    assert "+0.45%" in args[0]
    assert "Dow Jones" in args[0]
    assert "Nasdaq" in args[0]
    assert kwargs["parse_mode"] == "HTML"
