# Neon Usage, Alert Persistence, and Scan Idempotency Stabilization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stabilize provider quota refresh, cross-process usage accounting, alert persistence failures, and automated scan idempotency without changing the authoritative architecture.

**Architecture:** Extend `core.db_usage` with durable last-known provider state, an independent refresh loop, Redis atomic counters, and atomic checkpoints. Make `api.alerts` fail closed on authoritative save failures, and give `PaperTradingDesk.auto_trade_scan` deterministic keys derived from scan identity and order inputs. Keep PostgreSQL authoritative and Redis optional.

**Tech Stack:** Python, FastAPI, asyncio, Redis/Lua-compatible client, atomic JSON checkpoints, pytest, disposable PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-31-neon-usage-alert-idempotency-design.md`

## Global Constraints

- Do not redesign the architecture or add unrelated features.
- PostgreSQL remains the source of truth for authoritative business state.
- Preserve paper-only execution, approval gates, existing data, and credentials.
- Do not provision paid resources, change production environment variables, merge, deploy, or flush Redis.
- Provider failures preserve the last successful quota reading and never downgrade a 95% policy to normal.

## Review Focus

- Provider failure after a 95% sample: the policy remains conservative; test in Task 1.
- Provider sample expiry with no replacement: the last-known sample remains visible; test in Task 1.
- Two processes updating the same UTC day/month: no lost increments or duplicate checkpoint replay; test in Task 2.
- Alert mutation save returning `False` or raising: endpoint returns an error and cache is not invalidated; test in Task 3.
- Same scan order retried with a new process/request: the idempotency key is unchanged; test in Task 4.

---

### Task 1: Independent Neon quota refresh and conservative stale-state handling

**Files:**
- Modify: `core/db_usage.py`
- Modify: `main.py`
- Test: `tests/test_db_usage_stabilization.py`

**Interfaces:**
- Consumes: existing `NeonQuotaMonitor.snapshot(refresh=...)`, `provider_snapshot()`, and `conservation_policy()`.
- Produces: `NeonQuotaMonitor.refresh() -> dict[str, Any] | None` (or equivalent existing-style method), a background `neon_quota_refresh_loop()` coroutine, and provider snapshots that expose the last successful value plus freshness/error metadata without returning `None` after a failed refresh.

- [ ] **Step 1: Write failing provider-retention tests**

  Add tests that:
  - seed a successful provider value at 950/1000, force the fetcher to fail, and assert the next snapshot still reports 950 and the policy remains `suspend_optional`;
  - advance beyond `NEON_QUOTA_REFRESH_SECONDS`, fail the refresh, and assert expiry does not clear the last-known provider value;
  - verify a later successful refresh replaces the retained value and records the new observation.

- [ ] **Step 2: Run the focused tests and verify they fail**

  Run:
  `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py -k "provider or quota"`

  Expected: failure because failed/expired provider reads currently return no provider value and can make policy fall back to local usage.

- [ ] **Step 3: Implement retained provider state and independent refresh**

  In `NeonQuotaMonitor`, separate “last successful sample” from freshness. Persist the last successful provider bytes/timestamp in the existing durable usage checkpoint and update it only after a successful API parse. On failure or expiry, return the retained sample with stale/error metadata and let policy use it conservatively. Add `neon_quota_refresh_loop()` with a bounded interval from `NEON_QUOTA_REFRESH_SECONDS`; start it with the existing background workers and cancel it on shutdown. It must never make request handling depend on a provider HTTP call.

- [ ] **Step 4: Run the focused tests and verify they pass**

  Run the same command; expected: all selected tests pass.

- [ ] **Step 5: Commit**

  ```bash
  git add core/db_usage.py main.py tests/test_db_usage_stabilization.py
  git commit -m "fix(db-usage): retain Neon quota state across refresh failures"
  ```

### Task 2: Cross-process daily/monthly usage accounting

**Files:**
- Modify: `core/db_usage.py`
- Test: `tests/test_db_usage_stabilization.py`

**Interfaces:**
- Consumes: `UsageTracker.add`, `UsageTracker.add_request`, `flush`, `usage_snapshot`, and the optional Redis configuration already used by `core.cache`.
- Produces: atomic day/month counter increments and a checkpoint format that can be loaded after restart without replaying already-applied deltas.

- [ ] **Step 1: Write failing coordination and restart tests**

  Add tests with a shared Redis fake implementing atomic `INCRBY`/hash operations that:
  - run two `UsageTracker` instances against the same UTC day/month and assert combined queries, bytes, and requests are retained;
  - flush a checkpoint, construct a new tracker, and assert the checkpoint is loaded exactly once without doubling totals;
  - simulate Redis unavailable and assert the existing local atomic-file fallback still records all increments.

- [ ] **Step 2: Run the focused tests and verify they fail**

  Run:
  `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py -k "multi or process or restart or checkpoint"`

  Expected: failure because tracker state is process-local and each process replaces the shared JSON file from its own stale snapshot.

- [ ] **Step 3: Implement atomic Redis counters and checkpoint reconciliation**

  Add a small usage-counter adapter in `core/db_usage.py` using the existing Redis configuration/client conventions. Increment UTC day/month counters atomically for query, result-byte, and request deltas. Store a checkpoint containing the last observed counter totals and checkpoint version; merge/reload under the existing tracker lock and write with temp-file plus `os.replace`/fsync. Ensure a restart applies only the difference between the shared counter and the checkpoint, and ensure Redis failures fall back without losing local increments. Keep quota policy reads based on the reconciled tracker snapshot.

- [ ] **Step 4: Run focused usage tests**

  Run:
  `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py`

  Expected: all usage telemetry, provider, policy, coordination, and restart tests pass.

- [ ] **Step 5: Commit**

  ```bash
  git add core/db_usage.py tests/test_db_usage_stabilization.py
  git commit -m "fix(db-usage): coordinate durable counters across processes"
  ```

### Task 3: Fail-closed alert mutations

**Files:**
- Modify: `api/alerts.py`
- Test: `tests/test_alerts_cache_stabilization.py`

**Interfaces:**
- Consumes: `_save_json`, `save_state`, and the existing alert mutation endpoints.
- Produces: `_save_json(path, doc) -> None` on success and raises an HTTP/server error on authoritative persistence failure; all create/update/pause/delete endpoints must stop before returning success when the save fails.

- [ ] **Step 1: Write failing endpoint failure tests**

  Add direct endpoint tests for create, update/pause, and delete with `save_state` returning `False` and with it raising `OSError`. Assert each raises/returns HTTP 500 (or the project’s existing persistence error mapping), leaves the cache invalidation call list empty, and does not claim a committed rule.

- [ ] **Step 2: Run the focused tests and verify they fail**

  Run:
  `venv/bin/python -m pytest -q tests/test_alerts_cache_stabilization.py -k "failure or persistence"`

  Expected: create/update/delete currently return success when `_save_json` returns `False`.

- [ ] **Step 3: Make authoritative alert saves fail closed**

  Change `_save_json` to raise the existing application/database error (or `HTTPException(500, ...)` at the endpoint boundary) for false/exceptional authoritative saves. Check every mutation path, including auxiliary alert-state saves, and only invalidate caches after the authoritative rule document save succeeds. Preserve the current serialized mutation lock and successful response shapes.

- [ ] **Step 4: Run alert regressions**

  Run:
  `venv/bin/python -m pytest -q tests/test_alerts_cache_stabilization.py`

  Expected: all cache invalidation and fail-closed persistence tests pass.

- [ ] **Step 5: Commit**

  ```bash
  git add api/alerts.py tests/test_alerts_cache_stabilization.py
  git commit -m "fix(alerts): fail closed when authoritative save fails"
  ```

### Task 4: Deterministic automated scan-order idempotency

**Files:**
- Modify: `core/intraday/paper_trading.py`
- Modify: `api/paper_trading.py`
- Test: `tests/test_paper_idempotency_stabilization.py`

**Interfaces:**
- Consumes: `PaperTradingDesk.auto_trade_scan`, `_execute_auto_buy`, and the existing `execute_paper_order` request idempotency field.
- Produces: a deterministic helper such as `auto_trade_idempotency_key(scan_id: str, symbol: str, side: str, signal: dict) -> str`, used for every automated scan order and stable across retries/processes for the same scan identity.

- [ ] **Step 1: Write failing deterministic-key tests**

  Add tests that invoke the same scan signal twice with separate desk/process instances and assert the generated key is identical, while changing scan identity or symbol changes the key. Assert the endpoint executor receives the key and a repeated order replays rather than creating a second paper position.

- [ ] **Step 2: Run the focused tests and verify they fail**

  Run:
  `venv/bin/python -m pytest -q tests/test_paper_idempotency_stabilization.py -k "scan or auto"`

  Expected: failure because `_execute_auto_buy` currently sends no key and the API fallback uses a UUID.

- [ ] **Step 3: Implement stable scan keys**

  Add a stable scan identity to `auto_trade_scan` (explicit parameter with a deterministic default derived from the scan/session timestamp, not wall-clock UUIDs) and hash normalized symbol, side, signal identity, and scan identity. Include the key in the executor payload and preserve all existing risk, approval, and paper-only checks. Keep manual request keys unchanged.

- [ ] **Step 4: Run paper-trading regressions**

  Run:
  `venv/bin/python -m pytest -q tests/test_paper_idempotency_stabilization.py tests/test_paper_trading_phase2.py`

  Expected: all idempotency and paper-trading tests pass.

- [ ] **Step 5: Commit**

  ```bash
  git add core/intraday/paper_trading.py api/paper_trading.py tests/test_paper_idempotency_stabilization.py
  git commit -m "fix(paper): make scan order idempotency deterministic"
  ```

### Task 5: Consolidate documentation and verify isolated Redis availability

**Files:**
- Modify: `docs/redis-operations.md`
- Test: `tests/test_db_usage_stabilization.py` or a focused isolated Redis test module if the repository already has one.

- [ ] **Step 1: Run all focused regressions**

  Run:
  `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py tests/test_alerts_cache_stabilization.py tests/test_paper_idempotency_stabilization.py`

- [ ] **Step 2: Probe only an explicitly available isolated Redis**

  If an approved local/test `REDIS_URL` is available, run the targeted coordination tests against a unique key prefix and delete only that prefix's keys. Otherwise record “not verified: no isolated live Redis available.” Do not connect to production and do not use `FLUSHDB`/`FLUSHALL`.

- [ ] **Step 3: Consolidate operations evidence**

  Replace conflicting historical totals in `docs/redis-operations.md` with one current verification section. Record exact focused/full-suite counts, the retained-provider failure semantics, cross-process checkpoint behavior, alert fail-closed behavior, deterministic scan-key coverage, and whether live Redis was verified. Mark older results as superseded rather than presenting them as current.

- [ ] **Step 4: Run full verification**

  Run the project’s disposable-PostgreSQL backend suite, frontend Vitest, typecheck, and lint commands from `AGENTS.md`. Expected: backend and frontend checks pass with no new warnings; any unavailable external provider/live Redis limitation is documented explicitly.

- [ ] **Step 5: Review the final diff and commit documentation**

  ```bash
  git diff --check
  git status --short
  git add docs/redis-operations.md
  git commit -m "docs(redis): consolidate stabilization verification"
  ```
