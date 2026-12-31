# Task 3 Report — Telegram idle polling and legacy migration

## Status

Implemented on `feat/redis-neon-phase2`.

## Changes

- Paper Telegram idle delay is now `PAPER_TELEGRAM_IDLE_POLL_SECONDS` (default 60 seconds; invalid values fall back to 60 and values are clamped to at least 1 second).
- Existing wake-up waiting remains in place, so Redis wake-ups trigger an immediate next drain. Rate-limit retry delays and the 30-second worker error fallback are unchanged.
- When PostgreSQL is authoritative and available, legacy outbox/ledger events are imported with `state_store.save_state(..., authoritative=True, outbox_events=...)`, which commits the migration marker and idempotent outbox entries together.
- The marker is scoped by ledger and opt-in `since` value. After it exists, the worker drains durable outbox rows without rereading legacy outbox or ledger files.
- If the durable store or migration fails, the existing legacy delivery path remains available.
- Added `tests/test_paper_telegram_stabilization.py` and updated old idle-delay expectations.

## RED/GREEN evidence

- RED: the first run of the new stabilization tests produced 3 expected failures (default idle delay was 5 instead of 60, configurable delay was ignored, and migrated-path idle delay was 5); 2 fallback/dedupe tests passed against pre-existing fallback behavior.
- GREEN: combined Telegram, workflow outbox, and cache stabilization run: **33 passed, 20 skipped**.
- The skips are PostgreSQL integration cases gated on `PAPER_PHASE2_TEST_DATABASE_URL`. No disposable PostgreSQL URL was available in this run.
- `pytest` emitted the existing `pytest-asyncio` unset fixture-loop-scope deprecation warning.
- Round 1 follow-up: updated the remaining default-idle-delay expectations in `tests/test_paper_telegram_phase2.py` from 5 to 60 seconds (including the concurrent-worker assertion). Verification with `PAPER_PHASE2_TEST_DATABASE_URL=postgresql://127.0.0.1:55439/paper_phase2 TESTING=1` across `test_paper_telegram_stabilization.py`, `test_paper_telegram.py`, `test_paper_telegram_phase2.py`, `test_workflow_outbox_phase2.py`, and `test_redis_notifications.py`: **50 passed**.

## Concerns / limits

- PostgreSQL-backed marker/outbox atomicity and existing Phase 2 integration cases were not exercised against a disposable PostgreSQL database in this environment; unit tests cover migration state, idempotent entry keys, fallback, no repeated legacy reads, and wake-up behavior.
- No production configuration or deployment settings were changed.
