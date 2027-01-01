# Production Foundation v3 — Architecture Overview

## Layered Architecture

- **Layer A — L1 In-Memory Cache (`MemoryCache`):** Bounded LRU+TTL process-local cache for live quotes (`_live_price_cache`, max 500 entries, 5s TTL), snapshots, and short-lived computations. Never treated as the authoritative trading ledger.
- **Layer B — L2 Shared Redis Cache (`core/cache.py` + `core/resources/redis_manager.py`):** Upstash Redis with TLS validation (`rediss://` required for `*.upstash.io`), shared sync connection pool, error classification, and exponential-backoff circuit breaker with jitter. Optional for read performance; never required for PostgreSQL transaction integrity.
- **Layer C — PostgreSQL Authority (Neon):** Authoritative store for paper-trading accounts, positions, orders, fills, strategy approvals, execution controls, and durable outbox (`outbox_events`). Default connection pools bounded to env-configurable `5+10` async and `3+5` sync with `pool_recycle=300` and `pool_timeout=10`.
- **Layer D — Persistent Local Volume (`/app/data`):** Atomic usage checkpoints (`data/db_usage.json`), worker lease SQLite DB (`data/runtime/worker_lease.sqlite`), deny-only execution suspension markers (`.execution-block`), and verified read-only snapshots.
- **Layer E — Selective Inngest Workflows (`core/workflows/`):** Durable async workflows for non-critical jobs only (reports, backtests, recommendations, strategy validation, maintenance). Latency-sensitive trading execution and stop-loss monitoring remain outside Inngest.

## Observability & Policy Modules

- `core/resources/usage_tracker.py` — bounded in-memory telemetry (fixed label sets).
- `core/resources/provider_metrics.py` — distinguishes `provider_reported` vs `app_estimated`.
- `core/resources/budget_manager.py` — decimal GB accounting, burn-rate & exhaustion projection.
- `core/resources/policy.py` — `healthy` / `conservation` / `restricted` / `critical` / `unavailable` / `unknown` with hysteresis, `P0`–`P3` workload classification, and audited operator overrides.
- `core/resources/health.py` — `EventLoopLagMonitor`, startup duration, and safe runtime snapshot.
- `GET /api/resources/status` — operator-only (`verify_api_key`) unified status payload.
