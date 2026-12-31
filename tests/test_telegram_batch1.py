import asyncio
import datetime
import json
from unittest.mock import patch

from api import alerts
from core import telegram, telegram_bot, telegram_digest
from core.sentinel.dispatcher import SentinelDispatcher, format_digest_telegram
from core.sentinel.types import MarketDigest
from core.trader_core import IST


def test_telegram_helpers_use_call_api():
    creds = ("123456:ABCDEF", "99999")
    with patch.object(telegram, "call_telegram_api", return_value={"message_id": 1}) as mock_api:
        telegram.send_telegram(creds, "hi", reply_markup={"inline_keyboard": []}, parse_mode="Markdown")
        method, params = mock_api.call_args.args[1], mock_api.call_args.args[2]
        assert method == "sendMessage"
        assert params["reply_markup"] == {"inline_keyboard": []}
        assert params["parse_mode"] == "Markdown"

        telegram.edit_message(creds, 42, "updated", reply_markup=None)
        assert mock_api.call_args.args[1] == "editMessageText"
        assert mock_api.call_args.args[2]["message_id"] == 42

        telegram.answer_callback_query(creds[0], "cb-1", text="Paused")
        assert mock_api.call_args.args[1] == "answerCallbackQuery"
        assert mock_api.call_args.args[2]["callback_query_id"] == "cb-1"


def test_sentinel_dispatch_digest_sends_telegram():
    d = SentinelDispatcher()
    d.telegram_alerts_enabled = True
    digest = MarketDigest(
        id="d1",
        routine_type="PRE_MARKET",
        title="Flat Open Expected",
        summary="Gift Nifty flat, watching IT and banks.",
        macro_cues=["US yields steady"],
        top_stocks_in_focus=["RELIANCE", "TCS"],
        sector_leaders=["IT"],
        sector_laggards=["PSU Bank"],
        timestamp="2026-12-29T08:45:00+05:30",
        data_as_of="2026-12-28",
    )
    text = format_digest_telegram(digest)
    assert "Pre Market" in text
    assert "RELIANCE" in text

    with patch.object(d, "save_digest"), \
         patch.object(d, "broadcast_ws"), \
         patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram, "send_telegram") as mock_send:
        asyncio.run(d.dispatch_digest(digest))
        mock_send.assert_called_once()
        assert "Flat Open Expected" in mock_send.call_args.args[1]


def test_bot_ignores_unauthorized_chat_and_handles_commands(tmp_path):
    offset_file = tmp_path / "offset.json"
    updates = [
        {"update_id": 10, "message": {"chat": {"id": 111}, "text": "/q RELIANCE"}},
        {"update_id": 11, "message": {"chat": {"id": 42}, "text": "/q KRISHANA"}},
        {"update_id": 12, "message": {"chat": {"id": 42}, "text": "/alert KRISHANA > 259.67"}},
    ]

    with patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram, "call_telegram_api", return_value=updates), \
         patch.object(telegram, "send_telegram") as mock_send, \
         patch("core.upstox_data.get_quote", return_value={
             "price": 259.7, "change": 9.34, "changePercent": 3.73,
             "dayHigh": 259.89, "dayLow": 249.1, "vwap": 255.6, "volume": 120000,
         }), \
         patch.object(alerts, "add_alert_rule", return_value={"rule": {"price": 260.0}}) as mock_add:
        handled = telegram_bot.poll_telegram_bot_once(offset_path=offset_file)

    assert handled == 2
    assert mock_send.call_count == 2
    quote_reply = mock_send.call_args_list[0].args[1]
    assert "KRISHANA" in quote_reply and "259.70" in quote_reply
    alert_reply = mock_send.call_args_list[1].args[1]
    assert "₹260" in alert_reply
    assert mock_add.call_args.args[0].price == 260.0
    assert json.loads(offset_file.read_text())["offset"] == 13


def test_bot_alerts_inline_buttons_and_callbacks(tmp_path):
    offset_file = tmp_path / "offset.json"
    rules_doc = {"rules": [
        {"id": "a1", "symbol": "TCS", "type": "above", "price": 4000.0, "paused": False, "rung": False},
    ]}

    text, markup = telegram_bot._render_alerts_view() if False else (None, None)
    with patch.object(alerts, "_load_json", return_value=rules_doc):
        text, markup = telegram_bot._render_alerts_view()
    assert "TCS" in text
    assert markup["inline_keyboard"][0][0]["callback_data"] == "alert:pause:a1"
    assert markup["inline_keyboard"][0][1]["callback_data"] == "alert:del:a1"

    cb_update = [{
        "update_id": 20,
        "callback_query": {
            "id": "cb99",
            "data": "alert:pause:a1",
            "message": {"message_id": 77, "chat": {"id": 42}},
        },
    }]
    with patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram, "call_telegram_api", return_value=cb_update), \
         patch.object(alerts, "_load_json", return_value=rules_doc), \
         patch.object(alerts, "set_alert_rule_state") as mock_pause, \
         patch.object(telegram, "edit_message") as mock_edit, \
         patch.object(telegram, "answer_callback_query") as mock_answer:
        handled = telegram_bot.poll_telegram_bot_once(offset_path=offset_file)

    assert handled == 1
    mock_pause.assert_called_once()
    mock_edit.assert_called_once()
    mock_answer.assert_called_once()


def test_bot_delegates_instagram_link_to_strategy_lab(tmp_path):
    offset_file = tmp_path / "offset.json"
    updates = [{
        "update_id": 30,
        "message": {"chat": {"id": 42}, "text": "https://www.instagram.com/reel/AbCd123/"},
    }]
    with patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram, "call_telegram_api", return_value=updates), \
         patch("core.strategy_lab.telegram_inbox.handle_media_or_reference_message", return_value=True) as mock_lab:
        handled = telegram_bot.poll_telegram_bot_once(store="STORE", offset_path=offset_file)

    assert handled == 1
    mock_lab.assert_called_once()


def test_digest_schedule_and_dedupe(tmp_path):
    receipts = tmp_path / "digest_receipts.json"
    # Tuesday 2026-12-29 at 08:46 IST
    now_pre = datetime.datetime(2026, 12, 29, 8, 46, tzinfo=IST)
    with patch.object(telegram, "read_json", return_value={"bot_token": "123:abc", "chat_id": "42"}), \
         patch.object(telegram_digest, "is_trading_day", return_value=True), \
         patch.object(telegram_digest, "build_pre_market_digest", return_value="Pre-market brief"), \
         patch.object(telegram, "send_telegram") as mock_send:
        first = telegram_digest.run_digest_tick(now=now_pre, receipts_path=receipts)
        second = telegram_digest.run_digest_tick(now=now_pre, receipts_path=receipts)

    assert first == ["pre_market"]
    assert second == []
    assert mock_send.call_count == 1
