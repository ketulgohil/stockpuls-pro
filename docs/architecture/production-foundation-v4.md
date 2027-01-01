# Production Foundation v4 — Summary & Environment Reference

Branch: `feat/production-foundation-v4` (branched from `feat/production-foundation-v3` at `bb45ece`).

## Key Additions (v4)

- **Phase 1 (Paper Safety & Recovery):**
  - `api/upstox_trading.py`: `marked_manual_portfolio()` is now strictly read-only (`for_execution=False`), never calls `close_paper_position()` on GET, and bootstraps a verified local snapshot on committed reads. Background SL/target monitoring moved to `monitor_manual_paper_risk()`.
  - `core/intraday/paper_trial.py`: revision monotonicity guard `(reset_generation, _revision)` prevents slow refreshes from overwriting newer committed state; bootstraps verified snapshots on authoritative reads.
- **Phase 2 & 3 (Policy Enforcement & Redis Hardening):**
  - `core/resources/redis_manager.py`: single-flight half-open `CircuitBreaker.allow_request()` recovery.
  - `core/resources/usage_tracker.py`: explicit `billing_period` (`YYYY-MM`) tracking and safe monthly rollover (`maybe_rollover()`).
  - `core/resources/policy.py`: `enforce_workload(resource, workload)` for live runtime gating.
  - `core/cache.py`: bounded async Redis command accounting (`GET`, `SET`, `DEL`, `EVAL`) without extra Redis writes.
- **Phase 4 (Inngest Foundation — Disabled by Default):**
  - `core/workflows/{config,events,guards,telemetry,registry}.py`
  - Feature-flagged (`INNGEST_ENABLED=false` by default), mutual exclusion (`SCHEDULER_OWNER_<WF>=legacy|inngest`), `Asia/Kolkata` market-calendar guard, deterministic operation IDs, excluded safety-critical workloads, and quota-aware deferral telemetry.
- **Phase 5 & 6 (Single-Flight `/ready` & System Health v2):**
  - `core/worker_runtime.py`: single-flight locking around TTL-cached DB readiness probe (8 concurrent callers = 1 DB query).
  - `api/resources.py` & `frontend/src/pages/SystemHealth.tsx`: added Inngest workflow telemetry and Paper Execution Safety status cards.

## Environment Variable Reference

| Variable | Default | Purpose |
|---|---|---|
| `DB_USAGE_FLUSH_INTERVAL_SECONDS` | `120` | Usage checkpoint flush interval (seconds) |
| `READY_DB_PROBE_TTL_SECONDS` | `15` | `/ready` single-flight DB probe cache TTL |
| `DB_ASYNC_POOL_SIZE` / `DB_ASYNC_MAX_OVERFLOW` | `5` / `10` | Bounded async PostgreSQL pool |
| `DB_SYNC_POOL_SIZE` / `DB_SYNC_MAX_OVERFLOW` | `3` / `5` | Bounded sync PostgreSQL pool |
| `DB_POOL_RECYCLE_SECONDS` / `DB_POOL_TIMEOUT_SECONDS` | `300` / `10` | Connection recycling and timeout |
| `NEON_MONTHLY_TRANSFER_QUOTA_BYTES` | `5000000000` | 5 decimal GB allowance |
| `NEON_TARGET_TRANSFER_BYTES` | `3000000000` | 3 decimal GB operating target |
| `UPSTASH_MONTHLY_COMMANDS_LIMIT` | `500000` | Monthly Redis commands allowance |
| `UPSTASH_TARGET_COMMANDS_LIMIT` | `250000` | Monthly Redis operating target |
| `INNGEST_ENABLED` | `false` | Master feature flag (disabled by default) |
| `INNGEST_WORKFLOW_<NAME>_ENABLED` | `false` | Per-workflow enablement flag |
| `SCHEDULER_OWNER_<NAME>` | `legacy` | Strict mutual exclusion (`legacy` or `inngest`) |
| `INNGEST_TARGET_EXECUTIONS_LIMIT` | `25000` | Monthly workflow execution budget |
| `INNGEST_GLOBAL_CONCURRENCY` | `2` | Global concurrency cap |
| `INNGEST_DEFAULT_RETRIES` | `2` | Default retry count |
