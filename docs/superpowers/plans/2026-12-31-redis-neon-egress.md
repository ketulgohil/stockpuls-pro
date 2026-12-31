# Redis and Neon Egress Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make repeatable, safe reductions to redundant PostgreSQL traffic with optional Redis acceleration.

**Architecture:** Retain `core/cache.py` as the common cache; PostgreSQL remains authoritative. Add narrow cache-aside reads with explicit TTLs, domain/user isolation and invalidation, then validate trading and notification behavior against existing tests.

**Tech Stack:** Python, FastAPI, SQLAlchemy, redis-py 8.2.0, PostgreSQL, React Query.

**Spec:** `docs/superpowers/specs/2026-12-31-redis-egress-design.md`

## Global Constraints
- Preserve existing uncommitted user work, paper-only execution and approval gates.
- No production connections, deployments, infrastructure changes, destructive migrations, credentials in files, or Redis FLUSHDB/FLUSHALL.
- Never treat estimated query result bytes as provider-measured bandwidth.

## Progress (local branch, 2026-12-31)
- Cache foundation: focused cache and paper-trial persistence checks **21 passed**. Redis sync/async pool cleanup, fallback TTLs, prefix isolation, coalescing and `/metrics` auth are covered by regression tests. Production Redis was not contacted.
- Full backend suite: **764 passed, 23 failed**. Local PostgreSQL is missing and multiple trading, strategy, indicator and market-data tests remain red; see `docs/redis-operations.md`. Do not interpret the focused pass as release readiness.
- Frontend: Vitest, typecheck and build passed in the earlier run. Lint reported existing warnings and failed the zero-warning gate. No frontend query tuning has been implemented.
- Not measured: Neon egress or equivalent workload query/result bytes. No production deployment or migration.

## Review Focus
- Redis outages and invalid credentials do not block noncritical requests or leak secrets.
- Local fallback entries expire at the TTL actually supplied and cannot shadow invalidated Redis entries.
- Concurrent misses share a single fetch, but failures do not become cached.
- Database outages do not create empty trading accounts or certify stale snapshots.
- Telegram retries and restarts preserve durable idempotency.

---

### Task 1: Audit and baseline
**Files:** `core/cache.py`, `core/state_store.py`, `core/intraday/paper_trial.py`, `core/intraday/paper_telegram.py`, `main.py`, `frontend/src/**`, `docs/superpowers/specs/2026-12-31-redis-egress-design.md`
- [ ] Confirm current data flow, existing tests and overlap with user changes; capture baseline read/query and response-byte estimates where local execution permits.
- [ ] Identify unsafe cache targets and leave authoritative state uncached.

### Task 2: Cache foundation
**Files:** `core/cache.py`, `tests/test_cache_performance.py`, `tests/test_cache_integration.py`, environment documentation.
**Interfaces:** Keep `Cache.get/set/delete/clear/aget/aset/adelete/aclear` and decorators backward-compatible; add an async `get_or_set` helper for derived reads.
- [ ] Write failing tests for TTL, namespace, fallback, disconnected Redis, coalescing and invalidation.
- [ ] Run tests and verify failures.
- [ ] Implement bounded Redis pool/retry/breaker and safe local fallback while preserving existing sync call sites.
- [ ] Run cache tests and check secret-safe logs.

### Task 3: Targeted integration and observability
**Files:** derived-data endpoints, `main.py`, monitoring modules, matching tests.
- [ ] Write failing behavioral and workload tests for candidate read paths, user isolation and protected metrics.
- [ ] Add only evidence-backed cache-aside integrations, targeted invalidation and bounded cardinality counters.
- [ ] Run relevant tests; record before/after local measurements separately from Neon console usage.

### Task 4: Durable trading/notification review
**Files:** existing pending changes in `core/intraday/`, `core/paper_trading_repo.py`, `api/alerts.py`, relevant tests.
- [ ] Verify unchanged snapshots, execution-critical immediate persistence, restart reconciliation and outbox duplicate prevention.
- [ ] Fix only confirmed defects with failing regression tests; preserve position sizing, stops and kill switch.

### Task 5: Frontend/release evidence
**Files:** affected query options, docs, relevant tests.
- [ ] Avoid redundant offscreen/history requests without reducing live-price freshness.
- [ ] Run backend, frontend test/typecheck/lint/build where feasible, report unverified gates.
- [ ] Document keys, TTLs, environment setup, rollback, remaining risks and deployment checks.
