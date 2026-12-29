from unittest.mock import patch

import pandas as pd

from api import alerts
from core import telegram, telegram_bot
from core.telegram_chart import render_candlestick_png


def test_topic_id_and_routing():
    assert telegram.topic_id({}, "alerts") is None
    assert telegram.topic_id({"topics": {"alerts": "123"}}, "alerts") == 123
    assert telegram.topic_id({"topics": {"alerts": "bad"}}, "alerts") is None

    creds = ("123:abc", "-100123")
    with patch.object(telegram, "call_telegram_api", return_value={"message_id": 1}) as mock_api:
        telegram.send_telegram(creds, "hello", message_thread_id=77)
        assert mock_api.call_args.args[2]["message_thread_id"] == 77


def test_render_candlestick_png_valid_signature():
    candles = [
        {"open": 100 + i, "high": 103 + i, "low": 99 + i, "close": 102 + i if i % 2 == 0 else 99.5 + i, "volume": 1000 + i * 50}
        for i in range(25)
    ]
    png = render_candlestick_png(candles, alert_levels=[110.0, 120.0])
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(png) > 500


def test_bot_chart_command_sends_photo(tmp_path):
    offset_file = tmp_path / "offset.json"
    df = pd.DataFrame({
        "Open": [250.0, 252.0, 255.0],
        "High": [254.0, 256.0, 260.0],
        "Low": [249.0, 251.0, 254.0],
        "Close": [252.0, 255.0, 259.7],
        "Volume": [10000, 12000, 15000],
    })
    updates = [{"update_id": 1, "message": {"chat": {"id": 42}, "text": "/chart KRISHANA"}}]
    with patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram, "call_telegram_api", return_value=updates), \
         patch("core.upstox_data.get_stock_data", return_value=df), \
         patch.object(alerts, "_load_json", return_value={"rules": [
             {"symbol": "KRISHANA", "type": "above", "price": 260.0, "rung": False, "paused": False},
         ]}), \
         patch.object(telegram, "send_photo") as mock_photo:
        handled = telegram_bot.poll_telegram_bot_once(offset_path=offset_file)

    assert handled == 1
    mock_photo.assert_called_once()
    png_bytes = mock_photo.call_args.args[1]
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    assert "KRISHANA" in mock_photo.call_args.kwargs["caption"]
    assert "₹260" in mock_photo.call_args.kwargs["caption"]


def test_bot_lab_inline_buttons_and_approve_callback(tmp_path):
    offset_file = tmp_path / "offset.json"
    fake_strategies = [
        {"id": "s1", "latest_version_id": "v1", "name": "EMA Breakout", "status": "draft"},
    ]
    with patch("core.strategy_lab.strategies.list_strategies", return_value=fake_strategies):
        text, markup = telegram_bot._render_lab_view(store="STORE")
    assert "EMA Breakout" in text
    assert markup["inline_keyboard"][0][0]["callback_data"] == "lab:approve:v1"
    assert markup["inline_keyboard"][0][1]["callback_data"] == "lab:discard:s1"

    cb_update = [{
        "update_id": 2,
        "callback_query": {
            "id": "cb-lab",
            "data": "lab:approve:v1",
            "message": {"message_id": 88, "chat": {"id": 42}},
        },
    }]
    with patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram, "call_telegram_api", return_value=cb_update), \
         patch("core.strategy_lab.strategies.approve_strategy_version") as mock_approve, \
         patch("core.strategy_lab.strategies.list_strategies", return_value=[]), \
         patch.object(telegram, "edit_message") as mock_edit, \
         patch.object(telegram, "answer_callback_query") as mock_answer:
        handled = telegram_bot.poll_telegram_bot_once(store="STORE", offset_path=offset_file)

    assert handled == 1
    mock_approve.assert_called_once()
    mock_edit.assert_called_once()
    mock_answer.assert_called_once()


def test_bot_plain_text_routes_to_ai_qa(tmp_path):
    offset_file = tmp_path / "offset.json"
    updates = [{"update_id": 3, "message": {"chat": {"id": 42}, "text": "Why is KRISHANA moving today?"}}]
    with patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram, "call_telegram_api", return_value=updates), \
         patch("core.strategy_lab.telegram_inbox.handle_media_or_reference_message", return_value=False), \
         patch.object(telegram_bot, "_ask_ai", return_value="Strong volume breakout.") as mock_ai, \
         patch.object(telegram, "send_telegram") as mock_send:
        handled = telegram_bot.poll_telegram_bot_once(offset_path=offset_file)

    assert handled == 1
    mock_ai.assert_called_once_with("Why is KRISHANA moving today?")
    mock_send.assert_called_once()
    assert "Strong volume breakout." in mock_send.call_args.args[1]


def test_bot_settopic_uses_current_thread_id(tmp_path):
    offset_file = tmp_path / "offset.json"
    updates = [{"update_id": 4, "message": {"chat": {"id": 42}, "message_thread_id": 555, "text": "/settopic alerts"}}]
    with patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram, "call_telegram_api", return_value=updates), \
         patch.object(telegram, "set_topic_id", return_value={"alerts": 555}) as mock_set, \
         patch.object(telegram, "send_telegram") as mock_send:
        handled = telegram_bot.poll_telegram_bot_once(offset_path=offset_file)

    assert handled == 1
    mock_set.assert_called_once_with("alerts", 555)
    assert "topic 555" in mock_send.call_args.args[1]
