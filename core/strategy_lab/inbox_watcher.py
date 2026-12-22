"""Watched-folder auto-intake for Strategy Lab videos.

Drop .mp4 / .mov / .avi files into ~/.stockpulse/strategy-lab/inbox/ (or
STRATEGY_LAB_INBOX_DIR). Valid files are ingested into Strategy Lab, desktop
extraction starts automatically, and results wait for explicit user approval
("Approve & Add to Setup") before anything touches strategies, indicators, or
paper-trading watchlists.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Dict

from . import LabError, Store
from .desktop_extract import trigger_desktop_extraction

logger = logging.getLogger("strategy_lab_inbox")

VIDEO_EXTS = {".mp4", ".mov", ".avi"}
STABLE_SECONDS = 3.0
POLL_SECONDS = 10.0


def inbox_dir(store_root: Path | None = None) -> Path:
    override = os.getenv("STRATEGY_LAB_INBOX_DIR")
    if override:
        return Path(override).expanduser().absolute()
    root = store_root if store_root is not None else Store().path.parent
    return root / "inbox"


def _move_unique(src: Path, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / src.name
    if target.exists():
        stem, suffix = src.stem, src.suffix
        target = dest_dir / f"{stem}_{int(time.time())}{suffix}"
    shutil.move(str(src), str(target))
    return target


def scan_inbox_once(store: Store | None = None, seen_sizes: Dict[Path, tuple[int, float]] | None = None) -> int:
    """Process any stable video files in the watched inbox folder. Returns count ingested."""
    s = store or Store()
    folder = inbox_dir(s.path.parent)
    folder.mkdir(parents=True, exist_ok=True)
    processed_dir = folder / "processed"
    failed_dir = folder / "failed"
    sizes = seen_sizes if seen_sizes is not None else {}
    now = time.monotonic()
    ingested = 0

    for entry in sorted(folder.iterdir()):
        if not entry.is_file() or entry.suffix.lower() not in VIDEO_EXTS or entry.name.startswith("."):
            continue
        try:
            size = entry.stat().st_size
        except OSError:
            continue
        if size <= 0:
            continue

        prev = sizes.get(entry)
        if prev is None or prev[0] != size:
            sizes[entry] = (size, now)
            continue
        if now - prev[1] < STABLE_SECONDS:
            continue

        sizes.pop(entry, None)
        try:
            data = entry.read_bytes()
            result = s.add_upload(entry.name, data)
            if result.get("status") == "ready" and not result.get("duplicate"):
                trigger_desktop_extraction(result["id"], entry.name, data, s.path.parent)
                logger.info("Auto-ingested %s (%s) and started desktop extraction (pending approval)", entry.name, result["id"])
            else:
                logger.info("Skipped extraction for %s (status=%s duplicate=%s)", entry.name, result.get("status"), result.get("duplicate"))
            _move_unique(entry, processed_dir)
            ingested += 1
        except (LabError, OSError) as exc:
            logger.warning("Inbox file %s failed validation (%s); moved to failed/", entry.name, exc)
            try:
                _move_unique(entry, failed_dir)
            except OSError:
                pass
    return ingested


async def inbox_watcher_loop() -> None:
    """Background asyncio task polling the watched inbox folder."""
    store = Store()
    folder = inbox_dir(store.path.parent)
    folder.mkdir(parents=True, exist_ok=True)
    logger.info("Watching Strategy Lab inbox folder: %s", folder)
    seen_sizes: Dict[Path, tuple[int, float]] = {}
    while True:
        try:
            await asyncio.to_thread(scan_inbox_once, store, seen_sizes)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Strategy Lab inbox watcher error")
        await asyncio.sleep(POLL_SECONDS)
