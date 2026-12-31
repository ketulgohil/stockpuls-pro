# Redis and Neon Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce avoidable Neon reads/egress while preserving PostgreSQL authority, paper-only execution, approval gates, and restart-safe recovery.

**Architecture:** Harden the existing cache with thread-safe local state, Redis-aware invalidation, and metrics. Make paper-trading writes authoritative and idempotent before projecting derived JSON. Add a durable PostgreSQL outbox with Redis wake-ups, then apply bounded caching/polling improvements and measure isolated local workloads.

**Tech Stack:** Python, FastAPI, SQLAlchemy/Alembic, Redis, pytest/pytest-asyncio, React Query/Vitest.

**Spec:** `docs/superpowers/specs/2026-12-31-redis-egress-design.md`

## Global Constraints

- PostgreSQL remains authoritative; Redis and JSON files are temporary/derived only.
- Execution remains paper-only and all human strategy approval gates remain intact.
- Do not modify production environment variables, deploy, provision paid services, or merge.
- Never use `FLUSHDB` or `FLUSHALL`; invalidate only namespaced keys.
- Use isolated local/disposable databases for integration tests.
- Any DB persistence failure fails closed and suspends new paper execution until explicit reconciliation/resume.
- Report local benchmark measurements separately from unverified Neon production estimates.

## Review Focus

- Redis reconnect after invalidation must not resurrect a stale local value: `tests/test_cache_phase2.py::test_reconnect_does_not_resurrect_invalidated_memory`.
- Concurrent cache access must not corrupt LRU/flight state: `tests/test_cache_phase2.py::test_memory_cache_is_thread_safe`.
- A duplicate trade request must not move cash twice: `tests/test_paper_trading_phase2.py::test_trade_idempotency_replay_does_not_mutate_desk`.
- A failed authoritative save must block later execution and avoid stale cache: `tests/test_paper_trial_phase2.py::test_persistence_failure_suspends_execution`.
- Redis wake-up loss must leave a durable event for fallback delivery: `tests/test_paper_telegram_phase2.py::test_redis_failure_preserves_pending_event`.

---

### Task 1: Cache coherence, invalidation, and telemetry

**Files:**
- Modify: `core/cache.py`
- Modify: `main.py`
- Create: `tests/test_cache_phase2.py`
- Modify: `docs/redis-operations.md`

**Interfaces:**
- Produce `Cache.invalidate_sync(key)`, `Cache.invalidate_async(key)`, and namespaced wake/invalidation helpers.
- Produce thread-safe `MemoryCache` operations and counters for Redis hits, fallbacks, errors, DB query counts, and estimated result bytes.

- [ ] Write failing tests for thread-safe memory operations, invalidation versioning, Redis-connected miss behavior, and metrics snapshots.
- [ ] Run `venv/bin/python -m pytest -q tests/test_cache_phase2.py`; verify failures are feature failures.
- [ ] Add locking around memory and flight maps; ensure successful Redis writes do not create an unverified local copy while Redis is authoritative.
- [ ] Add bounded namespaced invalidation/version notifications; clear local entries on invalidation and prevent stale resurrection after reconnect.
- [ ] Make sync invalidation callable from async endpoints without attempting to run a coroutine in the active event loop.
- [ ] Expose cache/DB telemetry through the existing metrics endpoint without leaking values or credentials.
- [ ] Run focused cache tests and existing cache tests; record output.

### Task 2: Authoritative state persistence and paper execution control

**Files:**
- Modify: `core/state_store.py`
- Modify: `core/paper_trading_repo.py`
- Modify: `core/intraday/paper_trading.py`
- Modify: `core/intraday/paper_trial.py`
- Modify: `api/paper_trading.py`
- Modify: `api/upstox_trading.py`
- Create: `tests/test_paper_trading_phase2.py`
- Create: `tests/test_paper_trial_phase2.py`

**Interfaces:**
- Produce a typed persistence/suspension error and a durable execution-control record per paper account.
- Extend trade persistence with deterministic idempotency/fingerprint checks and fee-consistent cash movement.
- Make state JSON projection happen only after successful authoritative DB persistence.

- [ ] Write failing tests for duplicate buy/close requests, idempotency conflicts, fee-consistent cash, rollback on projection failure, and suspension after DB failure.
- [ ] Run the focused tests and confirm expected failures.
- [ ] Add state-store authoritative mode: no stale JSON fallback for execution, post-commit cache writes, and explicit load failure status.
- [ ] Add transactional trade application that locks the account/position, records the fee, updates cash/position/order together, and returns replay metadata.
- [ ] Add request idempotency keys/fingerprints to manual Upstox and auto-trial order models/endpoints; branch on replay without mutating the desk.
- [ ] Add snapshot/restore guards to close, mark-to-market, position-level, scan, and control mutations; trip a persisted suspension on authoritative save failure.
- [ ] Make worker loops and endpoints reject new execution while suspended; add explicit reconciliation/resume path without bypassing approval gates.
- [ ] Run focused paper tests plus existing accounting, Upstox, and trial tests; record failures that require isolated DB setup.

### Task 3: Durable PostgreSQL outbox and Redis wake-up

**Files:**
- Modify: `core/cache.py`
- Modify: `core/state_store.py`
- Modify: `core/intraday/paper_trial.py`
- Modify: `core/intraday/paper_telegram.py`
- Modify: `core/telegram.py`
- Modify: `core/workflows/outbox.py`
- Modify: `main.py`
- Create: `core/postgres_outbox.py`
- Create: `tests/test_redis_notifications.py`
- Create: `tests/test_paper_telegram_phase2.py`
- Create: `tests/test_workflow_outbox_phase2.py`

**Interfaces:**
- Produce `RedisWakeup.publish(channel, payload)` and `RedisWakeup.wait(channel, timeout)`.
- Produce PostgreSQL outbox enqueue/fetch/claim/mark methods using `OutboxEvent.idempotency_key`.
- Preserve at-least-once delivery and existing Telegram opt-in/rate-limit semantics.

- [ ] Write failing tests for wake-up success/failure, durable event deduplication, restart recovery, and fallback polling.
- [ ] Run them and verify failures are expected.
- [ ] Implement the Redis wake-up primitive with bounded fallback waits and no authority semantics.
- [ ] Implement the PostgreSQL outbox repository and transactional paper event insertion; publish wake-ups only after commit.
- [ ] Change Telegram delivery to drain durable pending events while retaining legacy bootstrap/reconciliation and receipts.
- [ ] Change workflow dispatch from one-second idle polling to wake-up plus long fallback timeout without changing retry/dead-letter behavior.
- [ ] Run focused outbox/Telegram tests and existing Telegram/workflow tests.

### Task 4: Domain cache coverage, query conservation, and frontend polling

**Files:**
- Modify: `api/market.py`
- Modify: `api/scanner.py`
- Modify: `api/dashboard.py`
- Modify: `api/backtest.py`
- Modify: `core/indicators.py`
- Modify: `core/backtest.py`
- Modify: `api/alerts.py`
- Modify: `frontend/src/features/chart/history.ts`
- Modify: `frontend/src/features/chart/sessions.ts`
- Modify: `frontend/src/features/trading/paperAutoTrial.ts`
- Modify: `frontend/src/main.tsx`
- Create/modify: targeted backend/frontend tests
- Modify: `docs/redis-operations.md`

- [ ] Add failing tests for cache keys/TTL/invalidation on market, indicator, scanner, dashboard, and backtest paths and for reduced frontend request cadence.
- [ ] Run focused tests and verify failures.
- [ ] Add bounded cache wrappers only around read-only, non-authoritative results; include symbol/period/interval/strategy parameters in keys.
- [ ] Add query-count/result-byte instrumentation and configurable warning thresholds/conservation mode; conservation mode must degrade to fewer reads, not stale authoritative trading state.
- [ ] Tune historical requests and React Query intervals/stale times while preserving visible freshness requirements and existing test contracts.
- [ ] Run backend/frontend focused tests, typecheck, and lint; record any pre-existing warnings separately.

### Task 5: Failure/concurrency/restart tests and local benchmarks

**Files:**
- Create/modify: `tests/test_cache_phase2.py`
- Create/modify: `tests/test_paper_trading_phase2.py`
- Create/modify: `tests/test_paper_trial_phase2.py`
- Create/modify: `tests/test_paper_telegram_phase2.py`
- Create: `tests/benchmarks/bench_redis_neon_phase2.py`
- Modify: `docs/superpowers/plans/2026-12-31-redis-neon-phase2.md`
- Modify: `docs/redis-operations.md`

- [ ] Add restart, Redis outage, concurrent invalidation, duplicate execution, and failed persistence regression cases using fakes or disposable local services.
- [ ] Run the complete focused backend suite and frontend test/type/lint commands.
- [ ] Run equivalent uncached/cached local benchmark workloads and capture query counts, bytes, Redis fallback rates, latency, and estimated transfer.
- [ ] Update implementation summary, changed files, test results, benchmark results, remaining risks, rollback instructions, required environment variables, and cost estimate.
- [ ] Perform final diff review and verify the branch contains no deployment or production configuration changes.

