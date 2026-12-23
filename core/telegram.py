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


def send_telegram(credentials, text):
    token, chat = credentials
    request = Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=urlencode({"chat_id": chat, "text": text}).encode(),
    )
    try:
        with urlopen(request, timeout=8) as response:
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
