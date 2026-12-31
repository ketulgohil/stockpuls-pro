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

- [x] Add failing tests for cache keys/TTL/invalidation on market, indicator, scanner, dashboard, and backtest paths and for reduced frontend request cadence.
- [x] Run focused tests and verify failures.
- [x] Add bounded cache wrappers only around read-only, non-authoritative results; include symbol/period/interval/strategy parameters in keys.
- [x] Add query-count/result-byte instrumentation and configurable warning thresholds/conservation mode; conservation mode must degrade to fewer reads, not stale authoritative trading state.
- [x] Tune historical requests and React Query intervals/stale times while preserving visible freshness requirements and existing test contracts.
- [x] Run backend/frontend focused tests, typecheck, and lint; record any pre-existing warnings separately.

### Task 5: Failure/concurrency/restart tests and local benchmarks

**Files:**
- Create/modify: `tests/test_cache_phase2.py`
- Create/modify: `tests/test_paper_trading_phase2.py`
- Create/modify: `tests/test_paper_trial_phase2.py`
- Create/modify: `tests/test_paper_telegram_phase2.py`
- Create: `tests/benchmarks/bench_redis_neon_phase2.py`
- Modify: `docs/superpowers/plans/2026-12-31-redis-neon-phase2.md`
- Modify: `docs/redis-operations.md`

- [x] Add restart, Redis outage, concurrent invalidation, duplicate execution, and failed persistence regression cases using fakes or disposable local services.
- [x] Run the complete focused backend suite and frontend test/type/lint commands.
- [x] Run equivalent uncached/cached local benchmark workloads and capture query counts, bytes, Redis fallback rates, latency, and estimated transfer.
- [x] Update implementation summary, changed files, test results, benchmark results, remaining risks, rollback instructions, required environment variables, and cost estimate.
- [x] Perform final diff review and verify the branch contains no deployment or production configuration changes.

---

## Task 5 implementation summary

### Changed files (Task 5)

- `tests/test_cache_phase2.py` — added restart, Redis outage/reconnect, concurrent overflow, and multi-threaded sync invalidation regression coverage using in-process fakes.
- `tests/test_paper_trading_phase2.py` — reset process-local account locks per test (prevent cross-event-loop lock leakage), added concurrent duplicate buy/close, DB outage suspension, retry-after-reconcile, and restart suspension regressions on a disposable PostgreSQL schema.
- `tests/test_paper_trial_phase2.py` — added concurrent duplicate trial order, failed manual-order persistence rollback/receipt retry, and tampered JSON cache restart regressions.
- `tests/test_paper_telegram_phase2.py` — added failed-persistence no-outbox-event and concurrent worker single-delivery regressions.
- `tests/benchmarks/bench_redis_neon_phase2.py` (new) — standalone local benchmark comparing equivalent uncached/cached read workloads with local SQLite and simulated Redis (healthy, full outage, and ~33% failure modes).
- `docs/redis-operations.md` — documented Task 5 results, wake-up behavior, benchmark caveats, risks, rollback, environment variables, and cost basis.
- `docs/superpowers/plans/2026-12-31-redis-neon-phase2.md` — marked Task 5 complete and recorded this summary.

### Test results

- Phase 2 focused suite with disposable local PostgreSQL (`PAPER_PHASE2_TEST_DATABASE_URL`):
  `tests/test_cache_phase2.py tests/test_paper_trading_phase2.py tests/test_paper_trial_phase2.py tests/test_paper_telegram_phase2.py`
  → **60 passed**.
- Task 1–4 focused suite (adds `test_cache_task4.py`, `test_redis_notifications.py`, `test_workflow_outbox_phase2.py`)
  → **121 passed**.
- Related existing paper/cache/telegram/workflow tests
  → **96 passed**.
- Frontend: Vitest **237 passed (48 files)**, TypeScript `tsc --noEmit` pass, ESLint **0 warnings**.
- Full backend default local environment: **842 passed, 2 failed, 44 skipped**; failures are pre-existing `tests/test_upstox_api.py` paper endpoints returning 503 without the local `stockpulse` database/schema setup. With a disposable local PostgreSQL schema and neutralized external credentials: **885 passed, 3 failed** (the same two plus pre-existing `test_sentinel_api.py::test_trigger_routine_valid` 503 when external integrations are disabled).

### Local benchmark results

Environment: local SQLite (`:memory:`) + in-process simulated Redis; **local measurements only**, not Neon production wire bytes or latency. Payload sizes are UTF-8 JSON estimates; Redis byte totals include simulated key/command overhead (32 bytes/op). See `docs/redis-operations.md` for the full table.

Key outcomes (iterations per scenario; healthy Redis simulated at 0.2 ms/op, degraded at 0.5 ms/op):

| Workload | Mode | Queries | DB result bytes | Redis bytes | Fallback rate | p50 / p95 ms | Estimated total bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| paper_account_read (1,350 B) | uncached | 400 | 540,000 | 0 | 0% | 0.006 / 0.007 | 540,000 |
| paper_account_read | cached | 0 | 0 | 618,800 | 0% | 0.328 / 0.401 | 618,800 |
| market_overview_read (4,056 B) | uncached | 300 | 1,216,800 | 0 | 0% | 0.007 / 0.009 | 1,216,800 |
| market_overview_read | cached | 0 | 0 | 1,310,700 | 0% | 0.342 / 0.411 | 1,310,700 |
| dashboard_signals_read (20,130 B) | uncached | 200 | 4,026,000 | 0 | 0% | 0.010 / 0.011 | 4,026,000 |
| dashboard_signals_read | cached | 0 | 0 | 4,227,000 | 0% | 0.481 / 0.618 | 4,227,000 |
| market_overview_read | cached, simulated Redis outage | 0 | 0 | 29,700 | 100% | 0.672 / 0.764 | 29,700 |
| market_overview_read | cached, simulated ~33% Redis failures | 100 | 409,000 | 1,336,376 | 33.3% | 0.792 / 1.706 | 1,745,376 |

- Database query/result-byte reduction is **100%** on healthy cached reads (measured by the application counters). Combined "total bytes" including Redis traffic can be higher than DB-only bytes for small payloads because cached values cross Redis too; Neon egress specifically is the DB result bytes line.
- Latency in this local model is dominated by the simulated Redis latency versus near-zero in-memory SQLite; do not treat these p50/p95 numbers as production latency predictions. Redis outage mode falls back to local memory with zero DB queries after warm-up; degraded mode still reduces DB queries (100 vs 300) and DB bytes (409,000 vs 1,216,800).

### Remaining risks

- No live Redis server is installed locally; reconnect/outage tests use fakes and unreachable loopback checks. Verify reconnect and pub/sub behavior against an isolated staging Redis before rollout.
- Pending invalidations and local fallback cache entries are process-local. Execution-block markers written during a total PostgreSQL outage are persisted locally and retried in the background; if the process restarts before the shared suspension record can be written, explicit operator reconciliation/resume and authoritative checks are still required.
- Telegram/outbox at-least-once delivery retains its inherent crash window between Telegram acceptance and receipt persistence; concurrent worker tests verify single claim delivery but staging should verify provider behavior under rate limits.
- Authorization/user-specific cache invalidation and broader endpoint coverage remain unverified beyond the cached derived read paths from Task 4.
- Benchmark uses local SQLite and simulated Redis; provider-measured Neon egress and real network latency remain unverified.

### Rollback instructions

1. With operator approval set `REDIS_ENABLED=false` (or remove `REDIS_URL`/`CACHE_REDIS_URL`) and restart the backend; caches degrade to local process memory and wake-ups fall back to bounded polling.
2. Do not flush Redis (`FLUSHDB`/`FLUSHALL` are refused); let namespaced entries expire or delete only the target namespace/keys.
3. Leave PostgreSQL state, outbox rows, execution-control records, and `paper_*` tables untouched. If a persistence failure suspended paper execution, use the existing operator reconcile/resume endpoints after verifying authoritative state; do not bypass approval gates.
4. To revert the committed Task 5 patch itself, revert the test/docs/benchmark commit; no database migration is required for Tasks 1–5 (outbox uses existing `outbox_events` table).

### Required environment variables

Existing variables only (no production values changed): `REDIS_ENABLED`, `REDIS_URL` (legacy alias `CACHE_REDIS_URL`), `REDIS_KEY_PREFIX`, `REDIS_CONNECT_TIMEOUT`, `REDIS_SOCKET_TIMEOUT`, `REDIS_MAX_CONNECTIONS`, `CACHE_FALLBACK_ENABLED`, `CACHE_CONSERVATION_MODE`, `CACHE_CONSERVATION_TTL_MULTIPLIER`, `CACHE_QUERY_WARNING_THRESHOLD`, `CACHE_RESULT_BYTES_WARNING_THRESHOLD`, `STOCKPULSE_STATE_STORE`; database: `DATABASE_URL` (fallback `POSTGRES_URL`); tests: `PAPER_PHASE2_TEST_DATABASE_URL` for disposable PostgreSQL Phase 2 tests; optional workflow fallback `WORKFLOW_OUTBOX_FALLBACK_SECONDS`. No new secrets or deployment vars were added.

### Cost estimate

No paid service was provisioned and no production pricing was changed. Local benchmark evidence supports eliminating essentially all Neon result bytes on repeated cached derived reads (100% DB result-byte reduction in local healthy-cache runs). Example from the local model: 4,026,000 DB result bytes per 200 uncached dashboard-signal reads vs 0 DB bytes cached; at 1,000,000 equivalent requests this is roughly 20.1 GB uncached vs 0 GB DB result bytes (local estimate, before protocol/network overhead), with Redis read volume roughly equal to the cached payload size plus command overhead. Actual Neon transfer/cost must be confirmed with provider usage after staging rollout; the 2 GB egress target remains unverified in production.



---

## Final review fix pass (2026-12-31)

The final whole-branch review returned FAIL with seven Important findings; all seven were fixed with failing regression tests first, then implementation, then verification:

1. **Frontend polling tuning now has real changes and tests.** `chartHistoryOptions` uses 60s staleTime / 120s refetchInterval; `exchangeScheduleOptions` uses 1h staleTime with `refetchInterval: false` (date-keyed); `paperAutoTrialOptions` uses 10s staleTime with `retry: false`; the shared QueryClient config in `frontend/src/api/queryClient.ts` uses 10min staleTime, `refetchInterval: false`, and no retry on 4xx. Vitest tests assert these imported options directly (no absolute paths or source regexes).
2. **Conservation mode semantics fixed.** Derived caches are active by default. `CACHE_CONSERVATION_MODE=true` now extends TTLs via `CACHE_CONSERVATION_TTL_MULTIPLIER` (default 4x) instead of bypassing caches; authoritative paper/trading paths remain uncached and PostgreSQL-authoritative. Docs updated to match. Source-inspection tests were replaced with runtime tests.
3. **Scanner persistence restored.** `_save_scan(doc)` is called on daily and ORB cache misses; cache hits do not overwrite the persisted scan. Regression tests cover both endpoints.
4. **Task 4 tests replaced.** `tests/test_cache_task4.py` now contains assert-based runtime tests only (no `pass`-only placeholders, no source-text inspection, no hardcoded absolute paths); dead `_check_query_warning`/`_check_result_bytes_warning` helpers and dead `_backtest_key`/`_orb_scan_key` helpers were removed, and the stray root `task-4-report.md` was deleted.
5. **Workflow wake-up producer wiring added.** Post-commit producer publishes `workflow_outbox_wakeup_channel()` from `PostgresOutboxRepository.enqueue`/`enqueue_many` (repository-owned commits) and `state_store.save_state` for workflow outbox rows; `OutboxDispatcher.wake()` publishes local + Redis. A test proves prompt dispatch with a 30s fallback unchanged. Claim-token validation was added to outbox transition methods.
6. **DB telemetry narrowed to real DB work.** Removed `record_db_query` from market/dashboard/scanner/backtest/indicator external-fetch and computation paths. Tests assert non-DB work does not increment DB counters and `/metrics` still reports actual counts.
7. **Execution suspension strengthened.** Local deny markers are kept until explicit reconcile/resume; suspension attempts durable shared persistence immediately, retries in the background after PostgreSQL recovery, and keeps a process-wide deny latch for accounts with unpersisted suspensions. Regression test covers failure before reservation commit followed by DB recovery, ensuring another worker process stays blocked until reconcile.

Verification for this fix pass: Phase 2 focused backend suite with disposable local PostgreSQL **91 passed**; related backend tests **113 passed**; frontend Vitest **242 passed (49 files)**; TypeScript typecheck pass; ESLint **0 warnings**.
