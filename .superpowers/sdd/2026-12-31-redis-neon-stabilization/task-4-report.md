# Task 4 Report: Mandatory Atomic Outbox Claim Tokens

## Status

Implemented on `feat/redis-neon-phase2`. PostgreSQL outbox state transitions now require a non-empty claim token and use a single conditional SQL `UPDATE` guarded by row id, `CLAIMED` status, and the JSON claim token. A stale worker cannot update a row after lease reclaim has installed a replacement token. Updates inspect `rowcount`; no match returns `False`.

`mark_failed` now increments retry count in SQL and chooses `FAILED` versus `PENDING` with SQL `CASE`, retaining existing retry-limit behavior, including `max_retries=None`. Aliases and `mark()` claimed paths require/pass tokens. Telegram durable delivery/release and workflow dispatch now pass claim tokens. Workflow dispatch calls `claim(limit)` when supported and retains `fetch_pending` compatibility for SQLite/legacy fakes.

## TDD / Verification

- RED: ran new `tests/test_outbox_stabilization.py` against disposable PostgreSQL first; 6 expected failures exposed missing-token acceptance, while wrong-token and stale/concurrent conditions already passed.
- GREEN: focused suites passed:
  `PAPER_PHASE2_TEST_DATABASE_URL=postgresql://127.0.0.1:55439/paper_phase2 TESTING=1 venv/bin/python -m pytest -q tests/test_outbox_stabilization.py tests/test_paper_telegram_stabilization.py tests/test_paper_telegram.py tests/test_paper_telegram_phase2.py tests/test_workflow_outbox_phase2.py tests/test_redis_notifications.py`
  Result: **61 passed**.
- SQLite transition path also covered by the stabilization tests.
- `git diff --check`: passed.
- Pytest emitted the existing `pytest-asyncio` unset fixture-loop-scope deprecation warning.

## Safety / Scope

No migrations, production configuration, deployment, Redis flush, or live trading changes. PostgreSQL remains authoritative; Redis remains advisory. The stabilization plan file was already untracked and was left untouched.
