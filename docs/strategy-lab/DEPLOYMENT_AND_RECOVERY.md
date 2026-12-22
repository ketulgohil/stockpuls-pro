# Strategy Lab — Deployment and Recovery

[Master plan](MASTER_PLAN.md) · [Architecture](ARCHITECTURE.md) · [Tracker](IMPLEMENTATION_TRACKER.md)

## Overview

Strategy Lab stores all state in an isolated private SQLite database at `$STRATEGY_LAB_DIR/imports.sqlite3` (default `~/.stockpulse/strategy-lab/imports.sqlite3`). Production trading stores and live broker paths are never accessed (`LIVE_EXECUTION_ENABLED = False`).

Schema version: **7** (`_meta.schema_version = '7'`).

## Native macOS & headless Linux setup

1. **Environment variables**
   - `APP_API_KEY`: required API key for all Strategy Lab endpoints (`X-API-Key` or `Authorization: Bearer <key>`).
   - `STRATEGY_LAB_DIR`: absolute path outside any git repository with mode `0700` owned by the service user.
   - `STRATEGY_LAB_MODEL_DIR`: optional path to offline Whisper/OCR model cache (only needed for Phase 0/2 extraction).
   - `HF_HUB_OFFLINE=1`: prevents outbound Hugging Face downloads in headless/offline runs.

2. **Dependency check (zero heavy deps for Phases 1–8 core)**
   ```sh
   python -S -c "import core.strategy_lab, core.strategy_lab.indicators, core.strategy_lab.strategies, core.strategy_lab.paper, core.strategy_lab.reporting"
   ```
   Optional extraction dependencies (`faster-whisper`, `imageio-ffmpeg`, `opencv-python-headless`, `rapidocr-onnxruntime`, `onnxruntime`) are isolated to Phase 0/2 media processing.

3. **Schema & integrity check**
   ```sh
   python -c "import sqlite3, os; db=sqlite3.connect(os.path.expanduser('~/.stockpulse/strategy-lab/imports.sqlite3')); print(db.execute('PRAGMA integrity_check').fetchone(), db.execute(\"SELECT value FROM _meta WHERE key='schema_version'\").fetchone())"
   ```

## Storage limits & permissions

- Directory must be non-symlink, outside `.git`, owned by the current UID, and mode `0700`.
- Database and sidecar files (`-journal`, `-wal`, `-shm`) must be regular single-link files with mode `0600`.
- Run `POST /api/creator-monitoring/creators/cleanup` periodically to prune stale check history without affecting active profiles.
- Temporary uploaded media should be expired once evidence extraction is verified.

## Backup and restore

Use SQLite's online backup API so backups are consistent even under concurrent reads/writes:

```sh
python -c "
import sqlite3, pathlib
src = sqlite3.connect(pathlib.Path.home()/'.stockpulse/strategy-lab/imports.sqlite3')
dst = sqlite3.connect(pathlib.Path.home()/'.stockpulse/strategy-lab-backups/imports.backup.sqlite3')
with dst:
    src.backup(dst)
print(dst.execute('PRAGMA integrity_check').fetchone())
"
```

To restore:
1. Stop the backend and any scheduled workers.
2. Verify `PRAGMA integrity_check` returns `('ok',)` on the backup file.
3. Move the backup into `$STRATEGY_LAB_DIR/imports.sqlite3` with mode `0600`.
4. Restart the service and call `GET /api/strategy-lab/paper/accounts/{slug}/reconcile` to confirm balances, positions, and order counts match.

## Failure modes & recovery guarantees

| Scenario | Behavior |
|---|---|
| Simultaneous workers / duplicate signals | Serialized via SQLite `BEGIN IMMEDIATE`; `UNIQUE(account_id, execution_key)` returns the existing order (`duplicate: true`) with no double fill. |
| Duplicate daily report run | `UNIQUE(delivery_key)` returns the existing report (`duplicate: true`) with no duplicate delivery. |
| Worker restart mid-session | Durable SQLite state preserves positions, cash, orders, and call history; replaying prior execution keys is idempotent. |
| Network / Meta auth unavailable | Creator checks return `status: "unavailable"`, `error: "authorization_unavailable"`, `manual_fallback: true` without crashing or altering trades. |
| Unavailable ML models | Media validation/extraction fails explicitly with retryable errors; Phases 1–8 core APIs require no ML model. |
| Stale market quotes | Orders older than `max_quote_age_seconds` are rejected as `stale_quote`. |
| Unapproved strategy / open questions | Orders rejected with `approval_required`; indicator verification blocked with `open_questions_unresolved`. |
| Emergency stop | `POST /api/strategy-lab/paper/accounts/{slug}/pause` blocks new buys while preserving reconciliation and exit ability. |
