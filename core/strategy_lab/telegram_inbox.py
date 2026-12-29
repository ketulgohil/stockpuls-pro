"""Telegram Bot API listener that forwards reels/videos from the configured chat into Strategy Lab inbox."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from core import telegram
from . import LabError, Store
from .inbox_watcher import VIDEO_EXTS, inbox_dir

logger = logging.getLogger("strategy_lab_telegram_inbox")

POLL_SECONDS = 15.0
OFFSET_FILE_NAME = "telegram_inbox_offset.json"
IG_URL_RE = re.compile(r"https://(?:www\.)?instagram\.com/(?:reel|p)/[A-Za-z0-9_-]{1,64}/?(?:\?[^\s]*)?")
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def _api_json(token: str, method: str, params: dict | None = None, timeout: int = 20) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    if params:
        url = f"{url}?{urlencode(params)}"
    with urlopen(Request(url), timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_file(token: str, file_path: str, timeout: int = 60) -> bytes:
    url = f"https://api.telegram.org/file/bot{token}/{file_path}"
    with urlopen(Request(url), timeout=timeout) as resp:
        return resp.read()


def _read_offset(path: Path) -> int:
    try:
        return int(json.loads(path.read_text(encoding="utf-8")).get("offset") or 0)
    except (OSError, ValueError):
        return 0


def _write_offset(path: Path, offset: int) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"offset": offset}), encoding="utf-8")
    except OSError:
        pass


def handle_media_or_reference_message(
    token: str,
    creds: tuple[str, str],
    msg: dict,
    update_id: int,
    store: Store | None = None,
) -> bool:
    """Save a video/document or Instagram reel link from a single Telegram message."""
    s = store or Store()
    folder = inbox_dir(s.path.parent)
    folder.mkdir(parents=True, exist_ok=True)

    video = msg.get("video")
    doc = msg.get("document")
    media_obj = video if isinstance(video, dict) else (
        doc if isinstance(doc, dict) and str(doc.get("mime_type") or "").startswith("video/") else None
    )
    if media_obj and media_obj.get("file_id"):
        try:
            file_info = _api_json(token, "getFile", {"file_id": media_obj["file_id"]})
            remote_path = (file_info.get("result") or {}).get("file_path") or ""
            if not remote_path:
                return False
            raw_name = media_obj.get("file_name") or Path(remote_path).name or f"tg_{update_id}.mp4"
            safe_name = _SAFE_NAME.sub("_", Path(raw_name).name).lstrip(".") or f"tg_{update_id}.mp4"
            if Path(safe_name).suffix.lower() not in VIDEO_EXTS:
                safe_name = f"{Path(safe_name).stem}.mp4"
            data = _download_file(token, remote_path)
            dest = folder / safe_name
            if dest.exists():
                dest = folder / f"{dest.stem}_{update_id}{dest.suffix}"
            dest.write_bytes(data)
            logger.info("Downloaded Telegram video %s (%d bytes) into inbox", dest.name, len(data))
            try:
                telegram.send_telegram(creds, f"Queued {dest.name} for Strategy Lab extraction (will wait for your approval).")
            except Exception:
                pass
            return True
        except Exception as exc:
            logger.warning("Failed to download Telegram video for update %s: %s", update_id, exc)
            return False

    text = str(msg.get("text") or msg.get("caption") or "").strip()
    match = IG_URL_RE.search(text)
    if match:
        url = match.group(0)
        try:
            res = s.add_reference(url)
            logger.info("Saved Telegram Instagram reference %s (%s)", url, res.get("id"))
            try:
                telegram.send_telegram(creds, f"Saved Instagram reference link to Strategy Lab: {url}")
            except Exception:
                pass
            return True
        except LabError as exc:
            logger.info("Ignored invalid Instagram link from Telegram (%s): %s", exc.code, url)
    return False


def poll_telegram_inbox_once(store: Store | None = None) -> int:
    """Poll Telegram getUpdates once and save matching video/reel messages into Strategy Lab inbox."""
    config = telegram.read_json(telegram.CONFIG_PATH)
    creds = telegram.telegram_credentials(config)
    if not creds:
        return 0
    token, allowed_chat = creds
    s = store or Store()
    offset_path = s.path.parent / OFFSET_FILE_NAME
    offset = _read_offset(offset_path)

    params = {"timeout": 1, "limit": 20}
    if offset:
        params["offset"] = offset
    try:
        resp = _api_json(token, "getUpdates", params)
    except Exception as exc:
        logger.warning("Telegram getUpdates failed: %s", exc)
        return 0
    if not resp.get("ok"):
        return 0

    handled = 0
    next_offset = offset

    for update in resp.get("result") or []:
        update_id = int(update.get("update_id") or 0)
        if update_id >= next_offset:
            next_offset = update_id + 1

        msg = update.get("message") or update.get("channel_post") or {}
        chat_id = str((msg.get("chat") or {}).get("id") or "")
        if chat_id != str(allowed_chat):
            continue

        if handle_media_or_reference_message(token, creds, msg, update_id, s):
            handled += 1

    if next_offset != offset:
        _write_offset(offset_path, next_offset)
    return handled


async def telegram_inbox_loop() -> None:
    """Background asyncio task polling Telegram bot for forwarded reels/videos."""
    store = Store()
    logger.info("Starting Strategy Lab Telegram inbox listener")
    while True:
        try:
            await asyncio.to_thread(poll_telegram_inbox_once, store)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Strategy Lab Telegram inbox error")
        await asyncio.sleep(POLL_SECONDS)
