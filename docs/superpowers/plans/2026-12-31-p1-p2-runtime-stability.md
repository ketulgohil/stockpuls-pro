# P1/P2 Runtime Stability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the five accepted P1/P2 findings without changing paper-only execution, PostgreSQL authority, or existing safety gates.

**Architecture:** Keep usage counters locally observable while making Redis/file reconciliation duplicate-safe, namespace Redis usage keys with the existing environment prefix, and keep Neon refreshes off request paths. Derive automated scan identity from stable session metadata. Treat alert-monitor persistence as a compensating transaction: restore in-memory/cache documents immediately and attempt to restore any earlier durable document if a later save fails.

**Tech Stack:** Python, pytest, Redis-compatible fakes, FastAPI alert monitor, existing paper-trading APIs.

**Spec:** User-approved five-finding scope in the active conversation.

## Global Constraints

- PostgreSQL remains authoritative for business state.
- Redis remains optional and must never be flushed or contacted unless explicitly configured.
- Preserve paper-only execution, approval gates, and all existing safety controls.
- Do not add unrelated features or change frontend behavior.
- Preserve the current 957 backend and 244 frontend test baselines.

## Review Focus

- A Redis write whose reply is lost must not double-count when file fallback and Redis recovery both occur.
- Redis usage keys must differ across configured environments while retaining the existing key shape.
- Provider refresh failures and slow fetchers must not block policy/request paths.
- Repeated scans without an explicit request ID must derive the same ID from stable session metadata.
- Alert monitor failures must not leave mutated cached documents or a partially persisted earlier document.

---

### Task 1: Idempotent usage reconciliation and environment isolation

**Files:**
- Modify: `core/db_usage.py`
- Test: `tests/test_db_usage_stabilization.py`

- [ ] Add regressions for reply-lost Redis writes followed by file fallback/recovery, and for `REDIS_KEY_PREFIX`-isolated keys.
- [ ] Verify those regressions fail or expose the missing key namespace behavior.
- [ ] Make reconciliation use the shared absolute checkpoint as the idempotency boundary and prefix usage keys from `REDIS_KEY_PREFIX` or the existing environment default.
- [ ] Run all DB-usage stabilization tests.

### Task 2: Non-blocking refresh and telemetry

**Files:**
- Modify: `core/db_usage.py`
- Modify: `main.py` only if worker lifecycle evidence identifies a gap.
- Test: `tests/test_db_usage_stabilization.py`

- [ ] Add a regression proving a slow provider fetch runs off the request/policy path and that telemetry remains locally recordable when persistence is unavailable.
- [ ] Verify the regression fails against any synchronous path.
- [ ] Keep provider refresh in the background worker via `asyncio.to_thread`, and ensure request policy reads only retained local state.
- [ ] Run the focused telemetry and quota tests.

### Task 3: Stable scan identity

**Files:**
- Modify: `core/intraday/paper_trading.py`
- Modify: `api/paper_trading.py`
- Test: `tests/test_paper_idempotency_stabilization.py`

- [ ] Add regressions for repeated scans without explicit `scan_id` using the same session metadata, and for API retries deriving the same scan ID.
- [ ] Verify the new assertions fail with wall-clock fallback.
- [ ] Add one stable scan-ID helper based on engine scan/session metadata and use it in both desk and API paths.
- [ ] Run paper idempotency and paper phase-2 tests.

### Task 4: Alert-monitor rollback

**Files:**
- Modify: `api/alerts.py`
- Test: `tests/test_alerts_cache_stabilization.py`

- [ ] Add a regression where rule persistence succeeds and state persistence fails, asserting documents and monitor caches return to their pre-check state.
- [ ] Verify the regression fails before the rollback implementation.
- [ ] Snapshot monitor documents before mutation, restore mutable objects/caches on failure, and attempt compensating durable restoration for an earlier successful save.
- [ ] Run all alert cache stabilization tests.

### Task 5: Full verification and documentation

**Files:**
- Modify: `docs/redis-operations.md`

- [ ] Run the complete disposable-PostgreSQL backend suite.
- [ ] Run frontend Vitest, typecheck, and lint.
- [ ] Run diff and secret-safety checks on changed files.
- [ ] Record exact results and unavailable live-Redis verification without claiming external acceptance.

