# Redis/Neon Phase 2 Stabilization Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Each task is dispatched to a fresh implementer, then reviewed for spec compliance and quality. Steps use `- [ ]` tracking.

**Goal:** Close the remaining Phase 2 review findings without redesigning the architecture: stable paper-order idempotency, cache-fill generation fencing, 60s Telegram idle polling with wake-ups and safe legacy migration, mandatory atomic outbox claim tokens, alert cache invalidation, accurate DB/Neon usage telemetry with automatic conservation thresholds, namespace max TTLs, real-endpoint benchmarks, and full regression coverage.

**Architecture:** Keep PostgreSQL authoritative and Redis/JSON derived. Capture cache write generations before source retrieval, clamp TTLs per namespace, use PostgreSQL conditional updates for outbox claims, track DB usage per request and per UTC day/month in a durable local tracker with optional Neon consumption polling, and derive automatic conservation levels (60% warning, 80% conservation, 90% aggressive noncritical reduction, 95% suspend optional background DB workloads) without touching risk checks, paper execution safety, authoritative persistence, or approval gates.

**Tech Stack:** Python/FastAPI/SQLAlchemy/Alembic, Redis (optional), pytest/pytest-asyncio, React/Vitest.

**Spec:** `docs/superpowers/specs/2026-12-31-redis-egress-design.md` and the stabilization request findings 1–10.

## Global Constraints

- PostgreSQL authoritative; Redis and JSON are derived/optional only.
- Paper-only execution; human strategy approval gates preserved.
- Preserve existing data, migrations, credentials; no paid provisioning, production env changes, deployment, or merge.
- No `FLUSHDB`/`FLUSHALL`; namespaced invalidation only.
- Isolated local/disposable PostgreSQL for integration tests (`PAPER_PHASE2_TEST_DATABASE_URL`).
- Any DB persistence failure remains fail-closed for paper execution until explicit reconciliation.
- Automatic conservation must never bypass risk checks, paper execution safety, authoritative persistence, or approval gates.
- Report local benchmark measurements separately from unverified Neon production numbers.

## Review Focus

- Missing/duplicate idempotency key on paper-order creation cannot create two orders/cash movements: `tests/test_paper_idempotency_stabilization.py`.
- Cache fill started before invalidation cannot overwrite a newer value across sync/async/instances: `tests/test_cache_stabilization.py::test_captured_generation_prevents_stale_fill`.
- Telegram idle loop waits 60s and wakes immediately via Redis without continuous legacy polling: `tests/test_paper_telegram_stabilization.py`.
- Expired outbox worker token cannot mark another claim: `tests/test_outbox_stabilization.py`.
- Alert rule mutation invalidates cache across instances: `tests/test_alerts_cache_stabilization.py`.
- Usage policy levels trigger at 60/80/90/95% and never suspend paper execution/risk/approvals: `tests/test_db_usage_stabilization.py`.

---

### Task 1: Stable idempotency keys for paper orders (P0)

**Files:**
- Modify: `api/upstox_trading.py`, `api/paper_trading.py`
- Modify: `frontend/src/components/paper-trading/OrderTerminal.tsx`, `frontend/src/api/endpoints.ts` (if needed)
- Create: `tests/test_paper_idempotency_stabilization.py`
- Create/modify: `frontend/src/components/paper-trading/OrderTerminal.test.tsx` or targeted frontend test

- [ ] RED tests: missing key rejected with 422; repeated/concurrent requests with same key produce one order/cash movement; same key different params → 409; frontend retries reuse the key and a successful order resets it.
- [ ] Implement required `idempotency_key` on manual paper order/close and manual auto-trial order request models (non-empty, bounded).
- [ ] Frontend: generate a stable key per order submission attempt and send it; ensure api-client retries reuse the same body/key; reset after success or form change.
- [ ] Verify backend focused tests + frontend tests/typecheck/lint.

### Task 2: Cache fill generation fencing and namespace max TTLs (P1-2, P1-8)

**Files:**
- Modify: `core/cache.py`
- Create/modify: `tests/test_cache_stabilization.py`

- [ ] RED tests: a fill started before invalidation cannot write stale data (sync/async, same and separate cache instances sharing a fake Redis with eval), cross-process-style epoch check; namespace max TTL clamps normal/conservation/aggressive TTLs; defaults cover all Cache namespaces.
- [ ] Add a fill-generation token captured before source retrieval (local version + Redis write epoch) used by `aget_or_set`, `cached`, and `async_cached`; writes verify epoch atomically in the fenced SET script.
- [ ] Add `max_ttl_seconds` to `Cache` with per-namespace defaults + `CACHE_MAX_TTL_<NAMESPACE>` env override; clamp `_effective_ttl` to namespace max even under conservation/aggressive multipliers.
- [ ] Verify cache tests + existing cache suites.

### Task 3: Telegram 60s idle polling, wake-ups, safe legacy migration (P1-3)

**Files:**
- Modify: `core/intraday/paper_telegram.py`, `main.py` (if wake wiring needs update), tests
- Modify/Create: `tests/test_paper_telegram_stabilization.py`, update existing Telegram tests that assert old idle delay

- [ ] RED tests: idle delay is 60s (`PAPER_TELEGRAM_IDLE_POLL_SECONDS` default 60), rate-limit/error delays preserved; Redis wake-up yields immediate delivery; legacy outbox/ledger events are migrated once into durable PostgreSQL outbox (deduplicated) and subsequent idle cycles do not repeatedly read legacy files/ledger.
- [ ] Implement safe migration marker + one-time import; fallback remains safe if durable store unavailable.
- [ ] Verify focused Telegram/outbox tests.

### Task 4: Mandatory atomic outbox claim tokens (P1-4)

**Files:**
- Modify: `core/postgres_outbox.py`, `core/intraday/paper_telegram.py`, `core/workflows/outbox.py`, tests
- Create/modify: `tests/test_outbox_stabilization.py`, update existing outbox/Telegram/flow tests

- [ ] RED tests: claimed transitions without token rejected; wrong/expired token rejected; expired worker cannot overwrite a new claim after lease reclaim; atomic conditional SQL update returns False when status/token condition fails; token is enforced on dispatched/failed/pending transitions.
- [ ] Implement conditional UPDATE … WHERE id AND status='CLAIMED' AND claim token match for PostgreSQL (dialect-safe fallback for SQLite tests), rowcount checked inside transaction.
- [ ] Update Telegram durable drain/release and workflow dispatcher to pass tokens from `claim`.
- [ ] Verify outbox/Telegram/workflow tests.

### Task 5: Alert rule cache invalidation across instances (P1-5)

**Files:**
- Modify: `api/alerts.py`
- Create/modify: `tests/test_alerts_cache_stabilization.py`

- [ ] RED tests: add/update/pause/delete rule and check_alerts mutation remove cached rules; shared Redis backend + second Cache instance reads fresh rules after mutation; Redis unavailable local fallback is invalidated on the mutating instance; failed save does not invalidate.
- [ ] Implement invalidation after successful `_save_json(ALERTS_FILE, ...)` in all rule-mutation paths; ensure invalidation publishes namespaced notification/wake and clears local memory; avoid stale cross-instance reads.
- [ ] Verify alerts tests.

### Task 6: Per-request DB metrics, durable daily/monthly usage, Neon quota provider (P1-6)

**Files:**
- Create: `core/db_usage.py`
- Modify: `core/cache.py`, `main.py`, tests
- Create: `tests/test_db_usage_stabilization.py`

- [ ] RED tests: engine/listener and explicit record_db_query update per-request ContextVar counts; middleware records per-request query/bytes metrics visible at `/metrics`; durable JSON tracker persists daily/monthly totals across reload, handles UTC day/month rollover, thread-safe; Neon provider monitor parses consumption response via injected fetcher and fails over to local quota env values when unavailable/unconfigured.
- [ ] Implement ContextVar-based per-request tracking, durable usage file with atomic writes + throttled flush, provider monitor (Neon API `/consumption_history/v2/projects` when `NEON_API_KEY`/`NEON_PROJECT_ID` set, injectable HTTP), `/metrics` gauges/counters for per-request and daily/monthly usage, accurate DB-only accounting (no non-DB calls).
- [ ] Verify focused metrics/usage tests and existing cache tests.

### Task 7: Automatic conservation thresholds (P1-7)

**Files:**
- Modify: `core/db_usage.py`, `core/cache.py`, `api/paper_trading.py`, `api/alerts.py`, `core/telegram_digest.py`, `main.py` (background loops as needed)
- Create/modify: `tests/test_db_usage_stabilization.py`

- [ ] RED tests: 60% logs warning; 80% enables conservation TTL behavior automatically; 90% applies aggressive noncritical reduction (e.g., longer optional background intervals / skip optional recomputation); 95% suspends optional background DB workloads; paper trial execution, risk checks, authoritative persistence, approval gates remain active at all levels; manual env override still works.
- [ ] Implement policy evaluation from provider or local quota usage (env configurable daily/monthly quotas, never bypassing authoritative work) and wire to cache multiplier + optional background loops (discovery, alerts monitor, telegram digest; keep paper trial/backfill/telegram event delivery running).
- [ ] Verify focused tests + existing paper/alert/telegram tests.

### Task 8: Real-endpoint benchmark, regression consolidation, docs, full suites (P1-9, P1-10)

**Files:**
- Create: `tests/benchmarks/bench_app_endpoints_phase2.py` (or extend existing benchmark with real-endpoint mode)
- Create/modify: regression tests for any remaining findings
- Modify: `docs/redis-operations.md`, `docs/superpowers/plans/2026-12-31-redis-neon-stabilization.md`

- [x] Benchmark actual FastAPI endpoints through ASGI/TestClient with real route/decorator/cache code: cold cache, warm cache, expiration simulation, concurrent users, isolated active paper trading, and background usage flush. `tests/benchmarks/bench_app_endpoints_phase2.py`; local figures and scope caveats recorded in `docs/redis-operations.md`.
- [x] Ensure each plan review-focus finding has named regression coverage: stabilization tests for idempotency, cache fencing, Telegram, outbox, alerts, and DB usage/conservation; benchmark smoke in `tests/test_phase2_endpoint_benchmark.py`.
- [x] Run backend and frontend suites and record exact outcomes in `docs/redis-operations.md`. Backend: 921 passed, 4 failed (three legacy Telegram expectations and one environment-dependent Sentinel failure); frontend: 244 passed, typecheck/lint pass.
- [x] Update `docs/redis-operations.md` with evidence, settings/defaults, thresholds, benchmark results, limitations, and rollback instructions.
- [x] Final diff check: no production env/config/deploy/migration changes, no Redis flush, PostgreSQL authority preserved.
