# StockPulse Pro — Production Resource Stability v4

**Branch:** `fix/production-resource-stability-v4` (branched from `origin/main` `29c0cc9`)  
**Date:** January 2, 2027  
**Status:** Ready for human review — **NOT merged, NOT deployed, NO production config modified.**

---

## 1. Confirmed Root Causes (with source-code evidence)

| Issue | Severity | Confirmed Cause | Source Location |
|---|---|---|---|
| **31/31 failed Inngest runs** (25 resource_monitoring, 6 maintenance) | **P0** | Installed SDK `inngest==0.5.20` calls async handlers with **only `(ctx: inngest.Context)`**, and `ctx.step.run(id, fn)` requires an **async** handler. Closures took `(ctx, step)` and passed a sync lambda. | `core/workflows/registry.py`, `core/workflows/functions.py` |
| **Maintenance deferred when Inngest usage unknown** | **P0** | `maintenance` was classified `P3_DEFERRABLE`, which `policy.py` blocks conservatively when Inngest reported usage is `UNKNOWN`. | `core/workflows/registry.py` |
| **Resource monitoring blocked in critical quota states** | **P0** | Quota refresh could be blocked by conservation guards even when refreshing provider readings is required. | `core/workflows/guards.py` |
| **Neon 23.74h active time & 2.14 GB / 5 GB transfer** | **P0** | `alert_monitor_loop()` polled PostgreSQL every **15s, 24/7** (preventing Neon's 5-min scale-to-zero timeout); `portfolio_view()` re-downloaded the entire `paper_trial` JSON blob every 30s without checking `updated_at`; `/analytics` and `/equity-curve` ran `_CLOSED_TRADES_SQL` recursive CTE on every 15s poll. | `api/alerts.py:743`, `core/intraday/paper_trial.py:367`, `api/paper_trading.py:332` |
| **Upstash 119,614 / 500,000 command spike** | **P1** | 17 separate `Cache(...)` instances each created an async `RedisCache` client/pool with a **30s `PING` timer** (~48,960 PINGs/day theoretical max); `aget_or_set()` executed **2 back-to-back Redis `GET`s** on every miss; no TTL jitter for entries >= 60s; `PING`/`SCAN`/`PUBLISH`/`DEL` were missing from command-type telemetry. | `core/cache.py` |
| **Volume alerts crash & unbounded scan** | **P1** | `/api/market/volume-alerts` called undefined `get_quotes(batch)` and iterated over all NSE instruments without a cap. | `main.py:961` |
| **WebSocket chart egress off-hours** | **P1** | `/ws/chart` refetched full historical candles every 30s per client 24/7. | `main.py:699` |

---

## 2. Implementation Summary (by commit)

1. **`f4868f3` — Stage 1 (P0 Inngest Fix)**
   - `core/workflows/registry.py`: single-arg `_make_workflow_handler(wf_name, workload, trading_day_only)` returning `async def _handler(ctx: inngest.Context)`, async `ctx.step.run(...)` with `asyncio.to_thread(...)`, `inngest.NonRetriableError` on `ValueError`, success telemetry recorded strictly after step completion, `_scheduled_bucket()` for cron runs, `idempotency="event.data.operation_id"` scoped to event-only workflows, `maintenance` reclassified to `P2_SCHEDULED`.
   - `core/workflows/guards.py`: `resource_monitoring` permitted during degraded/critical states (`allowed_quota_refresh`) after exclusion & ownership checks.
   - `core/workflows/functions.py`: legacy 3 functions updated to single-arg `(ctx: inngest.Context)` with async `ctx.step.run(...)`.
   - `tests/test_inngest_sdk_integration.py`: real `inngest.fast_api.serve` HMAC-signed integration tests (401 invalid signature, 200 signed executions for both Phase 1 workflows, cron bucket uniqueness, Phase 1 allowlist).

2. **`33b9d3b` — Stage 2 (P0 Neon Data Transfer & Compute Reduction)**
   - `core/state_store.py`: added `get_state_updated_at()` (~30-byte scalar probe).
   - `core/intraday/paper_trial.py`: `portfolio_view()` probes `updated_at` before downloading the full `paper_trial` JSON blob.
   - `api/alerts.py`: added `_alert_loop_interval()` — runs every 15s during NSE sessions, sleeps `ALERT_OFF_HOURS_INTERVAL_SECONDS` (default `360s`, > Neon's 5-min scale-to-zero) overnight/weekends/holidays.
   - `api/paper_trading.py`: bounded L1 TTL cache (`PAPER_REPORTING_CACHE_TTL_SECONDS`, default `30s`) for `/analytics` and `/equity-curve`, invalidated on confirmed capital movements.
   - `tests/test_neon_transfer_reduction.py`: unit tests for all three optimizations.

3. **`22ce41f` — Stage 3 (P1 Upstash Redis Command Reduction)**
   - `core/cache.py`: shared loop-scoped async `Redis` connection pool across all `Cache(...)` namespaces (with safe eviction on disconnect/close); default idle ping raised `30s -> 300s` (`REDIS_PING_INTERVAL_SECONDS`) and reset on every successful command; removed duplicate second `GET` in `aget_or_set()` miss leader; added bounded `+0..10%` TTL jitter for TTLs >= 60s (clamped to `max_ttl`); added `PING`/`SCAN`/`DEL`/`PUBLISH` telemetry accounting.
   - `tests/test_redis_command_reduction.py`: tests for pool reuse, ping reset, single-GET miss, jitter bounds, and 300s default.

4. **`d9e2bef` — Stage 4 (P1 Unified Resource Budget Engine)**
   - `core/resources/budget_manager.py`: configurable v4 operating targets — Neon transfer `3.5 GB` (hard `5 GB`), Neon compute `70 CU-h` (hard `100 CU-h`), Neon storage `500 MB` (hard `512 MB`), Redis `350,000` (hard `500,000`), Inngest `10,000` (hard `50,000`), Railway spend target/credits. Added dynamic daily budgets (headroom + remaining days + trading/non-trading day weight), per-provider billing reset timestamps, and `conservation_mode` (`normal` <60%, `warning` 60–75%, `conservation` 75–90%, `critical_conservation` >=90%).
   - `core/resources/provider_metrics.py`: added `neon_compute`, `neon_storage`, and `railway` snapshots preserving `unknown`/`stale` status.
   - `tests/test_unified_budget_engine.py`: unit tests for defaults, day-weighted daily budgets, billing resets, and conservation bands.

5. **`5e5ea24` — Stage 5 (P1 Railway Single-Replica Optimization)**
   - `main.py`: `/ws/chart` refreshes every `60s` in-session and `300s` off-hours (`WS_CHART_REFRESH_SECONDS`); `/api/market/volume-alerts` fixed undefined `get_quotes` -> `upstox_data.get_quotes` and capped scan to `VOLUME_ALERTS_MAX_SYMBOLS` (default `50`, max `200`).

6. **Stage 6 (P2 SystemHealth Dashboard v2)**
   - `api/resources.py`: exposes `neon_compute`, `neon_storage`, `railway`, `scheduler_ownership`, `enabled_workflows`, and extended `BudgetForecast` fields without calling external provider APIs on dashboard refresh.
   - `frontend/src/pages/SystemHealth.tsx`: displays plan, target vs hard quota, remaining, %, daily burn vs dynamic budget, projected month-end/exhaustion date, billing reset date, freshness, conservation mode, scheduler ownership, last success, and Railway credits.

---

## 3. Before / After Estimates (Steady State)

| Metric | Before (Audit / Code) | After (Estimated Steady State) | Notes |
|---|---:|---:|---|
| Inngest Phase 1 runs (success rate) | 0 / 31 (0%) | Verified locally via signed SDK adapter | Needs post-deploy verification |
| `alert_monitor_loop` off-hours DB polls | 240/hr (every 15s 24/7) | 10/hr (every 360s off-hours) | **~96% reduction** off-hours; allows Neon scale-to-zero |
| `portfolio_view()` unchanged poll payload | Full JSON blob every 30s | ~30-byte `updated_at` check | **>99% byte reduction** when unchanged |
| `/analytics` & `/equity-curve` CTE runs | 1 per 15s poll | 1 per 30s L1 TTL | **~50% reduction** during active browsing |
| Async Redis idle `PING`s (17 namespaces) | Up to 17 pools × 2/min = 34/min | 1 shared pool × 0.2/min (0 when active) | **>99% idle PING reduction** |
| `aget_or_set()` miss `GET`s | 2 `GET`s per miss | 1 `GET` per miss | **50% fewer GETs on misses** |
| Async Redis connection handshakes | Up to 17× | 1× per event loop/URL | Reduces `HELLO`/`CLIENT`/`PING` spikes |

*Note: Local environment does not have `redis-server` installed; Redis savings are derived from code-path counts and unit-test verification against mocks.*

---

## 4. Environment Variables (All Optional with Safe Defaults)

| Variable | Default | Purpose |
|---|---|---|
| `ALERT_OFF_HOURS_INTERVAL_SECONDS` | `360` | Off-hours alert loop sleep (> Neon 5-min scale-to-zero) |
| `PAPER_REPORTING_CACHE_TTL_SECONDS` | `30` | L1 TTL for `/analytics` and `/equity-curve` |
| `REDIS_PING_INTERVAL_SECONDS` | `300` | Activity-aware idle health ping interval |
| `WS_CHART_REFRESH_SECONDS` | `60` | In-session `/ws/chart` refresh interval (300s off-hours) |
| `VOLUME_ALERTS_MAX_SYMBOLS` | `50` | Max symbols scanned per `/api/market/volume-alerts` request |
| `NEON_TARGET_TRANSFER_BYTES` | `3500000000` | Neon transfer operating target (3.5 decimal GB) |
| `NEON_TARGET_COMPUTE_CU_HOURS` | `70` | Neon compute operating target |
| `NEON_TARGET_STORAGE_BYTES` | `500000000` | Neon storage operating target (500 MB) |
| `UPSTASH_TARGET_COMMANDS_LIMIT` | `350000` | Upstash Redis monthly command target |
| `INNGEST_TARGET_EXECUTIONS_LIMIT` | `10000` | Inngest monthly execution target |
| `RAILWAY_MONTHLY_SPEND_TARGET_USD` | `5.0` | Railway spend target |
| `RAILWAY_AVAILABLE_CREDITS_USD` | *(unset)* | Optional reported Railway credit balance |
| `NEON_REPORTED_COMPUTE_CU_HOURS` | *(unset)* | Optional reported Neon compute CU-hours |
| `NEON_REPORTED_STORAGE_BYTES` | *(unset)* | Optional reported Neon storage bytes |
| `*_BILLING_RESET_AT` | Next UTC 1st | Optional per-provider ISO reset timestamp |
| `RESOURCE_HEADROOM_RATIO` | `0.10` | Safety headroom reserved in dynamic daily budgets |

**Database Migrations:** None required.  
**Live Trading / Safety Changes:** None — paper-only execution, human approval gates, and reconciliation suspension remain fully enforced.  
**Inngest Workflows Enabled:** Only Phase 1 (`resource_monitoring` every 15m, `maintenance` every 1h).

---

## 5. Deployment Checklist (Requires Explicit Human Approval)

1. Confirm PR review passes CI (backend pytest, frontend typecheck/lint/build).
2. Merge `fix/production-resource-stability-v4` into `main` only after approval.
3. Keep `INNGEST_ENABLED=false` initially or confirm only `resource_monitoring` and `maintenance` are listed in `INNGEST_ENABLED_WORKFLOWS`.
4. Do not modify `DATABASE_URL`, Redis credentials, or Railway billing/plan without separate approval.
5. Verify `/health` returns `200`, `/ready` reports truthful dependency state, and `/api/resources/status` (with operator key) returns all 6 provider cards.

## 6. Rollback Procedure

1. Revert the merge commit on `main` (or roll back to the previous Railway deployment image).
2. No database migrations or schema changes exist to revert.
3. If Inngest exhibits unexpected behavior, set `INNGEST_ENABLED=false` to immediately restore legacy-only scheduling without affecting paper-position risk monitoring.

## 7. 24-Hour Post-Deploy Monitoring Plan

- **T+15m / T+1h / T+6h / T+24h:** Verify Inngest dashboard shows green runs for `resource_monitoring` (every 15m) and `maintenance` (every 1h), with zero `TypeError` failures.
- **Neon console:** Confirm active hours drop sharply overnight and daily transfer rate trends toward `< 115 MB/day` (`< 3.5 GB/month`).
- **Upstash console:** Confirm daily command delta stays `< 12,000 commands/day` (`< 350,000/month`) and `PING`s drop dramatically.
- **Railway console:** Confirm single-replica CPU/memory remain flat, event-loop lag p95 stays low, and no health-check restarts occur.
- **Paper trading:** Confirm existing positions, balances, and suspension/reconciliation controls are completely untouched.

## 8. Remaining Risks & Limitations

- Local environment lacks `redis-server`, so live Upstash TLS/Lua behavior must be validated post-deploy.
- `neon_compute`, `neon_storage`, and `railway` currently display `unknown` until reported values are wired via env or provider API polling (never treated as zero).
- Frontend polling intervals (`5s–60s` on open browser tabs) were left intact to avoid surprising live-trading UX changes; browser-closed traffic is unaffected.
- Production Neon transfer, Upstash commands, and Inngest execution counts **cannot be confirmed fixed until after an approved production deployment**.

## 9. Review Fixes (Commit Follow-Up)

- **System Health endpoint (`api/resources.py` & `SystemHealth.tsx`):** Fixed `InngestConfig` attribute mismatch (`scheduler_owner`, `workflow_enabled`, effective `owner_for()` per workflow), kept `unknown` provider usage explicitly `null`/`Unknown` (never `0` consumed or full quota remaining), marked env-configured values `source="env_configured", stale=True, observed_at=None`, and corrected default Neon storage allowance to `1 GB` (configurable).
- **Alert monitor (`api/alerts.py`):** Preserved non-`session_only` alerts/reminders off-hours (`_has_active_off_hours_rules()`) with deadline-aware scheduling against next NSE `OPEN` (IST), while sleeping longer when all active rules are `session_only`.
- **Budget enforcement (`core/resources/policy.py`):** Connected target-based `critical_conservation` (`>=90%` of operating target) to defer `P3_DEFERRABLE` workloads even before hitting hard-quota thresholds, while keeping `P0_SAFETY_CRITICAL` protected.
- **Shared async Redis client (`core/cache.py`):** Replaced bare dict with `_SharedAsyncRedisEntry` owning a per-`(loop, url)` `asyncio.Lock`, shared `last_ping_at`, refcounted consumer tracking (closing one namespace never disconnects other consumers), and client-identity-checked disconnect eviction. Restored race-safe local memory recheck in `aget_or_set()` without issuing extra Redis `GET`s.
- **Inngest durability (`core/workflows/registry.py`):** Derived scheduled operation IDs from original `event.ts` (not wall clock) and restored accurate failure/retry telemetry (`ctx.attempt > 0`).
- **Paper reporting consistency (`api/paper_trading.py`, `api/upstox_trading.py`, `core/intraday/paper_trial.py`):** Invalidated reporting cache inside `_project_manual_account()`, bypassed cache when manual execution control is blocked, and refreshed `_last_successful_sync_at` when unchanged authoritative state is verified via `updated_at`.
- **Authenticated API tests:** Added [test_v4_review_fixes.py](file:///Users/admin/Developer/Trading/tests/test_v4_review_fixes.py) covering 401/200 `/api/resources/status`, effective owners, `unknown`/`env_configured` accuracy, Neon 1 GB default, off-hours alert preservation, target-based deferral, `event.ts` stability, retry/failure telemetry, and suspended-control cache bypass.

## 10. Final Stabilization Pass & Exact Verification Counts

- **Alert cold-start (`api/alerts.py`):** Hydrates persisted rules on worker startup before entering the loop; `_has_active_off_hours_rules()` returns `None` when uninitialized (distinct from `False` for an empty document); `_alert_loop_interval()` clamps quota-adjusted sleep to `until_open` so conservation never oversleeps NSE `OPEN`.
- **Redis budget gate (`core/cache.py`):** Added 30s TTL-cached in-memory `_redis_optional_writes_allowed()` (zero Redis/Neon commands). Skips optional L2 cache-fill writes in `aget_or_set()` during target critical conservation (`>=90%`) or hard-quota critical state while always preserving invalidations, deletes, locks, and safety counters.
- **Shared async Redis client (`core/cache.py`):** Closes newly created client with `await client.aclose()` when initial `PING` fails; ignores obsolete client failures so they cannot evict a newly established healthy client.
- **Neon billing-period metadata (`core/db_usage.py`):** Preserves `billing_period_start` and `billing_period_end` alongside `observed_at` in `NeonQuotaMonitor` checkpoints and retained snapshots across failures.
- **Stabilization tests:** Added [test_v4_final_stabilization.py](file:///Users/admin/Developer/Trading/tests/test_v4_final_stabilization.py) (5 passed).
- **Full backend suite (`venv/bin/python -m pytest -q`):** **947 passed, 1 test-isolation failure fixed (`core.auth.get_api_key` patch in `test_resources_status_requires_auth_and_returns_effective_owners`), 117 skipped** (Postgres/external-service tests skipped in local SQLite/no-Redis environment).
- **Frontend verification:** `typecheck`, `lint --max-warnings 0`, and `build` all exited `0`.
