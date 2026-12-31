"""Shared Telegram settings and Bot API delivery."""

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


CONFIG_PATH = Path("data/telegram_config.json")
_CONFIG_LOCK = Lock()


class TelegramError(Exception):
    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after = retry_after


def read_json(path):
    try:
        with Path(path).open(encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return {}


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def telegram_credentials(config):
    token = str(os.getenv("TELEGRAM_BOT_TOKEN") or config.get("bot_token") or "").strip()
    chat = str(os.getenv("TELEGRAM_CHAT_ID") or config.get("chat_id") or "").strip()
    return (token, chat) if re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) and chat else None


def topic_id(config, channel):
    """Return optional Telegram Forum Topic message_thread_id for a channel name."""
    topics = config.get("topics") if isinstance(config, dict) else None
    if not isinstance(topics, dict):
        return None
    raw = topics.get(channel)
    if raw is None or raw == "":
        return None
    try:
        tid = int(raw)
    except (TypeError, ValueError):
        return None
    return tid if tid > 0 else None


def set_topic_id(channel, thread_id):
    """Persist or clear a Forum Topic message_thread_id for a channel."""
    channel = str(channel or "").strip().lower()
    if channel not in {"alerts", "paper", "sentinel", "strategy_lab", "digests"}:
        raise ValueError("Channel must be one of: alerts, paper, sentinel, strategy_lab, digests.")
    with _CONFIG_LOCK:
        config = read_json(CONFIG_PATH)
        topics = dict(config.get("topics") or {})
        if thread_id is None:
            topics.pop(channel, None)
        else:
            tid = int(thread_id)
            if tid <= 0:
                raise ValueError("Topic ID must be a positive integer.")
            topics[channel] = tid
        config["topics"] = topics
        write_json(CONFIG_PATH, config)
        return dict(topics)


def telegram_status(config):
    return {
        "configured": telegram_credentials(config) is not None,
        "paper_trades_enabled": bool(config.get("paper_trades_since")),
    }


def update_telegram_credentials(token, chat):
    token, chat = token.strip(), chat.strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"-?[0-9]+|@[A-Za-z0-9_]+", chat):
        raise ValueError("Enter a valid bot token and numeric chat ID or @channel username.")
    with _CONFIG_LOCK:
        config = read_json(CONFIG_PATH)
        if telegram_credentials(config) != (token, chat):
            # Confirm the new destination before enabling another stream of alerts.
            config.pop("paper_trades_since", None)
        config.update(bot_token=token, chat_id=chat)
        write_json(CONFIG_PATH, config)
        return telegram_status(config)


def set_paper_telegram(enabled):
    with _CONFIG_LOCK:
        config = read_json(CONFIG_PATH)
        if enabled:
            if not telegram_credentials(config):
                raise ValueError("Configure Telegram before enabling paper alerts.")
            if not config.get("paper_trades_since"):
                config["paper_trades_since"] = datetime.now(timezone.utc).isoformat()
        else:
            config.pop("paper_trades_since", None)
        write_json(CONFIG_PATH, config)
        return telegram_status(config)


def call_telegram_api(token, method, params=None, timeout=10):
    """Call a Telegram Bot API method with form-encoded parameters."""
    encoded = None
    if params is not None:
        cleaned = {}
        for key, value in params.items():
            if value is None:
                continue
            if isinstance(value, (dict, list)):
                cleaned[key] = json.dumps(value)
            elif isinstance(value, bool):
                cleaned[key] = "true" if value else "false"
            else:
                cleaned[key] = str(value)
        encoded = urlencode(cleaned).encode()
    request = Request(f"https://api.telegram.org/bot{token}/{method}", data=encoded)
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except HTTPError as exc:
        with exc:
            try:
                retry_after = int(json.load(exc).get("parameters", {}).get("retry_after", 0))
            except (ValueError, TypeError, AttributeError):
                retry_after = 0
        if exc.code in (400, 401, 403, 404):
            raise TelegramError("Telegram rejected the request. Check the bot token, chat ID, and chat permissions.") from None
        raise TelegramError(f"Telegram delivery failed (HTTP {exc.code}).", retry_after) from None
    except (OSError, URLError, ValueError):
        raise TelegramError("Could not reach Telegram or read its response.") from None
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise TelegramError("Telegram did not confirm delivery.")
    return payload.get("result")


def send_telegram(credentials, text, *, parse_mode=None, reply_markup=None, disable_web_page_preview=False, message_thread_id=None):
    token, chat = credentials
    return call_telegram_api(
        token,
        "sendMessage",
        {
            "chat_id": chat,
            "text": text,
            "parse_mode": parse_mode,
            "reply_markup": reply_markup,
            "disable_web_page_preview": disable_web_page_preview or None,
            "message_thread_id": int(message_thread_id) if message_thread_id else None,
        },
        timeout=8,
    )


def send_paper_message(credentials, config, text):
    """Deliver a paper-trade Telegram message honoring the configured paper topic."""
    thread_id = topic_id(config, "paper")
    if thread_id:
        return send_telegram(credentials, text, message_thread_id=thread_id)
    return send_telegram(credentials, text)


def retry_after_delay(error, minimum=30):
    """Return the retry delay honoring Telegram's ``retry_after`` hint."""
    retry_after = getattr(error, "retry_after", 0) or 0
    return max(minimum, retry_after)


def edit_message(credentials, message_id, text, *, parse_mode=None, reply_markup=None, disable_web_page_preview=False):
    token, chat = credentials
    return call_telegram_api(
        token,
        "editMessageText",
        {
            "chat_id": chat,
            "message_id": int(message_id),
            "text": text,
            "parse_mode": parse_mode,
            "reply_markup": reply_markup,
            "disable_web_page_preview": disable_web_page_preview or None,
        },
        timeout=8,
    )


def answer_callback_query(token, callback_query_id, text=None, show_alert=False):
    return call_telegram_api(
        token,
        "answerCallbackQuery",
        {
            "callback_query_id": callback_query_id,
            "text": text,
            "show_alert": show_alert or None,
        },
        timeout=8,
    )


def send_photo(credentials, photo_bytes, *, caption=None, filename="chart.png", parse_mode=None, reply_markup=None, message_thread_id=None):
    token, chat = credentials
    boundary = "----StockPulseTelegramBoundary"
    parts = []

    def _add_field(name, value):
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        parts.append(f"{value}\r\n".encode("utf-8"))

    _add_field("chat_id", str(chat))
    if message_thread_id:
        _add_field("message_thread_id", str(int(message_thread_id)))
    if caption is not None:
        _add_field("caption", str(caption))
    if parse_mode is not None:
        _add_field("parse_mode", str(parse_mode))
    if reply_markup is not None:
        _add_field("reply_markup", json.dumps(reply_markup))

    parts.append(f"--{boundary}\r\n".encode())
    parts.append(f'Content-Disposition: form-data; name="photo"; filename="{filename}"\r\n'.encode("utf-8"))
    parts.append(b"Content-Type: image/png\r\n\r\n")
    parts.append(photo_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode())

    request = Request(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.load(response)
    except HTTPError as exc:
        with exc:
            try:
                retry_after = int(json.load(exc).get("parameters", {}).get("retry_after", 0))
            except (ValueError, TypeError, AttributeError):
                retry_after = 0
        if exc.code in (400, 401, 403, 404):
            raise TelegramError("Telegram rejected the photo. Check the bot token, chat ID, and chat permissions.") from None
        raise TelegramError(f"Telegram photo delivery failed (HTTP {exc.code}).", retry_after) from None
    except (OSError, URLError, ValueError):
        raise TelegramError("Could not reach Telegram or read its response.") from None
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise TelegramError("Telegram did not confirm photo delivery.")
    return payload.get("result")
