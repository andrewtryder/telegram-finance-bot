from unittest.mock import AsyncMock, MagicMock

import pytest
from telegram import Chat, Message, Update, User
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from bot import config
from bot.commands import stocks as main
from bot.utils import USER_COOLDOWNS
from finance_core.domain import CompanyProfile, NewsArticle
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
async def test_stock_command_with_args(mock_update, mock_context):
    provider = FakeMarketDataProvider(quotes={"AAPL": make_sample_quote("AAPL", price=150.50)})
    mock_context.bot_data = {"provider": provider}
    mock_context.args = ["AAPL"]

    await main.stock(mock_update, mock_context)

    assert ("get_quote", "AAPL") in provider.calls
    assert mock_update.message.reply_text.call_count == 1
    args, kwargs = mock_update.message.reply_text.call_args
    assert "AAPL" in args[0]
    assert "$150.50" in args[0]
    assert kwargs["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_stock_command_handles_edited_message(mock_update, mock_context):
    provider = FakeMarketDataProvider(quotes={"TSLA": make_sample_quote("TSLA", name="Tesla, Inc.", price=250.0)})
    mock_context.bot_data = {"provider": provider}
    edited_message = mock_update.effective_message
    edited_message.text = "/stock tsla"
    mock_update.edited_message = edited_message
    mock_update.message = None
    mock_context.args = ["tsla"]

    await main.stock(mock_update, mock_context)

    assert ("get_quote", "TSLA") in provider.calls
    args, kwargs = edited_message.reply_text.await_args
    assert "TSLA" in args[0]
    assert "$250.00" in args[0]
    assert kwargs["parse_mode"] == "HTML"
    mock_context.bot.send_chat_action.assert_awaited_once()


@pytest.mark.asyncio
async def test_stock_command_without_args(mock_update, mock_context):
    mock_context.args = []

    await main.stock(mock_update, mock_context)

    mock_update.message.reply_text.assert_called_once()
    assert "Please provide a stock ticker" in mock_update.message.reply_text.call_args[0][0]
    assert mock_update.message.reply_text.call_args[1]["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_stock_command_invalid_ticker(mock_update, mock_context):
    mock_context.args = ["AAPL_invalid$"]

    await main.stock(mock_update, mock_context)

    mock_update.message.reply_text.assert_called_once()
    assert "Invalid stock ticker format" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_stockinfo_command(mock_update, mock_context):
    mock_context.args = ["AAPL"]
    mock_context.bot_data = {
        "provider": FakeMarketDataProvider(
            profiles={
                "AAPL": CompanyProfile(
                    symbol="AAPL",
                    name="Apple Inc.",
                    currency="USD",
                    sector="Technology",
                    industry="Consumer Electronics",
                    market_cap=3_200_000_000_000,
                    website="https://www.apple.com",
                    summary="Designs electronics.",
                )
            }
        )
    }

    await main.stockinfo(mock_update, mock_context)

    mock_update.message.reply_text.assert_called_once()
    args, kwargs = mock_update.message.reply_text.call_args
    assert "Apple Inc. (AAPL)" in args[0]
    assert "<b>Sector:</b> Technology" in args[0]
    assert '<b>Website:</b> <a href="https://www.apple.com">https://www.apple.com</a>' in args[0]
    assert kwargs["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_stocknews_command(mock_update, mock_context):
    mock_context.args = ["AAPL"]
    mock_context.bot_data = {
        "provider": FakeMarketDataProvider(
            news={
                "AAPL": [
                    NewsArticle(title="News 1", url="https://news1.com"),
                    NewsArticle(title="News 2", url=None),
                ]
            }
        )
    }

    await main.stocknews(mock_update, mock_context)

    mock_update.message.reply_text.assert_called_once()
    args, _kwargs = mock_update.message.reply_text.call_args
    assert "Recent news for AAPL" in args[0]
    assert '<a href="https://news1.com">News 1</a>' in args[0]
    assert "News 2" in args[0]


@pytest.mark.asyncio
async def test_marketcap_command(mock_update, mock_context):
    mock_context.args = ["AAPL"]
    mock_context.bot_data = {
        "provider": FakeMarketDataProvider(
            profiles={
                "AAPL": CompanyProfile(symbol="AAPL", name="Apple Inc.", currency="USD", market_cap=3_200_000_000_000)
            }
        )
    }

    await main.marketcap(mock_update, mock_context)

    mock_update.message.reply_text.assert_called_once()
    args, kwargs = mock_update.message.reply_text.call_args
    assert "Apple Inc. (AAPL)" in args[0]
    assert "Market Cap: <b>$3.20T</b>" in args[0]
    assert kwargs["parse_mode"] == "HTML"
