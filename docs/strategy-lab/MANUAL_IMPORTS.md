# Strategy Lab manual imports

Use the StockPulse React app at `/strategy-lab` with the existing server API key. Access is shared by holders of that key. Deploy on a trusted single host, restrict access to the server and use HTTPS outside local development. The legacy static homepage does not provide this inbox.

## Setup

1. Install the existing backend dependencies. For video validation, run `venv/bin/python -m pip install -r requirements-strategy-lab.txt` from the repository root. The macOS checks use the bundled FFmpeg. No OCR or speech models are needed for imports.
2. The default location is `~/.stockpulse/strategy-lab`. To override it, set `STRATEGY_LAB_DIR` in the backend environment before starting. Use an absolute path under a trusted, private directory outside any Git checkout. Avoid symlinks, including macOS `/tmp` and `/var` aliases. Use a local disk with space for video and transaction files.
3. Start the backend and frontend separately (`npm run dev:backend`, `npm run dev:frontend`). Open **AI & Signals → Strategy Lab** on port 5173. The inbox first uses existing StockPulse authentication. If prompted, enter the server API key. Keys entered here stay in page memory and must be reentered after reload. The server key authenticates access to all inbox records; this is a single shared workspace.

## What is saved

- **Reference:** paste an HTTPS `instagram.com` or `www.instagram.com` permalink with `/reel/` or `/p/` and a shortcode. Common `igsh`, `igshid` and UTM fields are stripped. Redirect links, other hosts, fragments and unknown parameters are rejected. Nothing fetches the URL, checks availability or grants permission to use its media.
- **Upload:** submit only videos you have permission to use. MP4, MOV and AVI are supported up to 64 MiB each. Use a plain filename starting with a letter or digit. A supported container signature and one decodable video frame are required. Some unusual variants, including older MOV files without a brand header, are rejected. Later corruption can go undetected. The original bytes are retained privately; only metadata appears in API responses.
- **Duplicates:** a canonical permalink or identical file digest returns the existing source. A link and an upload are separate sources. A successful import means evidence was saved. It does not establish which instrument appears in a video, produce trading rules or authorize a trade.

## Recovery and retention

The six authenticated endpoints under `/api/strategy-lab` are `GET /sources`, `GET /sources/{id}`, `POST /references` (JSON `{"url":"…"}` up to 16 KiB), `POST /uploads?filename=clip.mp4` (raw bytes), `POST /sources/{id}/retry` and `POST /cleanup`. Filenames can appear in server access logs; use non-sensitive names. The server buffers each bounded upload in memory, so limit simultaneous uploads at the reverse proxy. Check the returned `status`, `retryable` and `duplicate` fields even on HTTP 200.

Validation runs during submission. A transaction commits the source, original evidence and job together. If the request is interrupted, refresh and resubmit if needed. The unique identity prevents a second active record. Validation runs sequentially; other requests may wait. A decoder timeout or unavailable validator leaves a failed record with the input retained. Fix the environment if needed and retry from the inbox. Invalid media requires a corrected upload.

Explicit cleanup removes evidence for failed jobs whose last update was at least 30 days ago, preserves history as `cleaned`, and allows fresh submission. Ready sources are retained indefinitely. Cleanup does not scan folders, remove original local files or guarantee a smaller database file. Monitor disk use. The old experimental `.jobs` trees and `imports/` files are never adopted or removed; review them separately before any manual disposal.

## Storage and rollback

`core.strategy_lab.Store` initializes schema v1 in `imports.sqlite3` on first use (directory 0700, file 0600). SQLite holds separate `sources`, `jobs` and `evidence` tables. The application ID `0x53504C42`, version and schema are checked on each transaction. A foreign, unmarked v1 or manually altered database is refused. No trading database migration or portfolio backfill is involved. Protect this database and backups as private media; file permissions do not provide encryption.

Stop writers and back up the entire private directory before upgrades. Verify recovery against a disposable copy. For an empty store only, `Store(root).rollback()` reverses schema creation; reopening initializes v1 again. For a populated store, preserve the directory, revert the application release and restore the matching backup to a different private path if needed. Never point a downgrade test at live data.

The isolated checks are in `tests/strategy_lab/test_inbox.py`, `test_jobs.py`, `test_import.py` and `test_api.py`. The full Strategy Lab suite also exercises the standalone Phase 0 tools, which have additional dependencies documented in the [tracker](IMPLEMENTATION_TRACKER.md).
