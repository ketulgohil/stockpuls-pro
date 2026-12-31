# Redis cache: configuration and release notes

Redis accelerates **derived, non-authoritative** reads. PostgreSQL remains the source of truth for paper accounts, orders, approvals, risk controls, alert delivery receipts and durable events. Phase 2 includes bounded domain caching, PostgreSQL outbox delivery with optional Redis wake-ups, and targeted frontend polling changes. Production Neon egress reduction still requires staging measurement.

## Upstash setup
1. Rotate the credential shared in the original request. Do not paste a replacement into issues, source, logs or commits.
2. In Upstash, open the database's **Connect → TCP** tab and copy its TLS connection URL. The application URL must start with `rediss://` (the `redis-cli --tls -u redis://...` form relies on the CLI's separate TLS flag). A Railway or standard Redis instance can use `redis://` for a trusted internal plaintext connection or `rediss://` for TLS.
3. Set the following in your private local environment or, **after approval**, Railway's secret configuration. Do not test against production just to verify connectivity.

```dotenv
REDIS_ENABLED=true
REDIS_URL=rediss://default:REPLACE_WITH_ROTATED_TOKEN@YOUR_HOST:6379
REDIS_KEY_PREFIX=stockpulse:production
REDIS_CONNECT_TIMEOUT=3
REDIS_SOCKET_TIMEOUT=3
REDIS_MAX_CONNECTIONS=10
CACHE_FALLBACK_ENABLED=true
```

`CACHE_REDIS_URL` is a legacy alias for `REDIS_URL`. `REDIS_ENABLED=false` disables Redis connections. Without a URL, the existing cache remains in-process. **Use a different `REDIS_KEY_PREFIX` for each environment**; never share a prefix between staging and production. If Redis is configured without an explicit prefix, the default is `stockpulse:<ENVIRONMENT or APP_ENV or development>`. Set an explicit prefix for shared providers. No credentials are printed in cache log messages.

## Task 4: Domain cache coverage, query conservation, and frontend polling

### New cache namespaces and TTLs (Task 4)

| Namespace | TTL | Scope | Key parameters |
|-----------|-----|-------|----------------|
| `market-sessions` | 300s | Exchange schedules | `day` |
| `market-overview` | 30s | Index quotes | — |
| `market-movers` | 30s | Top gainers/losers | `limit` |
| `market-pulse` | 30s | Market sentiment score | — |
| `market-breadth` | 30s | Advance/decline | — |
| `scanner-universe` | 3600s | Instrument universe | `full` |
| `scanner-daily` | 300s | Daily setups | `min_price`, `min_volume`, `limit`, symbol set |
| `scanner-orb` | 60s | Intraday ORB | `or_minutes`, `min_price`, `min_volume`, range ratios, `at`, `until`, symbol set |
| `dashboard-macro` | 30s | Macro overview | — |
| `dashboard-signals` | 60s | Confluence signals | — |
| `dashboard-stock-detail` | 60s | Stock deep-dive | `symbol` |
| `backtest-results` | 3600s | Backtest results | `strategy`, `symbol`, `period`, all params |
| `alert-rules` | 30s | Alert rule list | — |
| `alert-clock` | 10s | Market clock | — |

All keys follow the pattern `<REDIS_KEY_PREFIX>:<namespace>:<key>` with identity-bearing parameters (symbol, period, interval, strategy, filters) encoded in the key. This ensures cache isolation across different query configurations.

### Conservation mode

Caching is **active by default** for the derived read endpoints in Task 4. `CACHE_CONSERVATION_MODE` defaults to `false`; setting it to `true` extends cache TTLs further (default multiplier `4`, configurable with `CACHE_CONSERVATION_TTL_MULTIPLIER`) so repeated non-authoritative reads generate fewer backend/Neon reads. Conservation mode never disables caching by default and never serves authoritative paper accounts, orders, risk controls, approvals, or execution state from cache. Authoritative endpoints remain uncached and PostgreSQL-authoritative.

- Warning thresholds: `CACHE_QUERY_WARNING_THRESHOLD` (default 50 queries/request) and `CACHE_RESULT_BYTES_WARNING_THRESHOLD` (default 512KB) log warnings when exceeded.
- Scanner daily/ORB results still persist through `_save_scan(doc)` on cache misses; cache hits reuse the persisted result without overwriting it.

### Query/result instrumentation

- `db_queries_total` / `db_result_bytes_total` count only actual database work: completed cursor executions observed by the SQLAlchemy listeners, explicit DB-query callers, and estimated bytes for materialized `app_state_records` payloads via the row-load listener.
- External market-data fetches and CPU computation (market overview, dashboard aggregation, indicators, backtests, scanners) do **not** increment DB query/byte counters. They use no DB counter or a separate metric if added later.
- Metrics exposed at `/metrics`: `db_queries_total`, `db_result_bytes_total`, `cache_redis_hits_total`, `cache_hits_total`, `cache_misses_total`, `cache_fallbacks_total`, `cache_redis_errors_total`.

### Frontend React Query tuning (preserves visible freshness)

| Query | staleTime | refetchInterval | Rationale |
|-------|-----------|-----------------|-----------|
| Chart history (intraday) | 60s | 120s | Visible candle freshness via live quotes; fewer full history refetches |
| Exchange schedule | 60min | `false` | Date-keyed; changes once per day, so no background polling is needed |
| Paper auto-trial | 10s | component-specific (5-15s) | Trading execution freshness, retry=false, fewer redundant fetches |
| Global default | 10min | `false` | General queries avoid unnecessary background polling |

## Task 5: Failure/concurrency/restart tests and local benchmarks

### Regression coverage

Task 5 adds regression coverage with in-process fakes and disposable local PostgreSQL schemas:

| Area | Regression case |
|------|-----------------|
| Cache restart | New process-local cache does not reuse a previous process's fallback value (`test_restart_does_not_reuse_previous_process_local_fallback`). |
| Redis outage | Outage reads use local fallback, invalidation keeps a tombstone, reconnect retries the delete before serving, and a connected miss discards local fallback (`test_redis_outage_fallback_and_reconnect_invalidation`). |
| Concurrent invalidation | Overflow tombstones block shared access until clear; concurrent `invalidate_sync`/set/get threads leave no stale keys or pending tombstones (`test_concurrent_invalidation_overflow_blocks_shared_access_until_clear`, `test_concurrent_sync_invalidation_does_not_corrupt_cache_state`). |
| Duplicate execution | Concurrent duplicate manual buy/close and trial orders execute once and replay the original position; persisted idempotency receipts survive restart. |
| Failed persistence | DB outage during manual execution suspends and blocks new orders until reconcile/resume; failed trial manual order rolls back its receipt and can be retried with the same key; failed trial persistence enqueues no Telegram outbox event. |
| Durable delivery/restart | Concurrent Telegram workers claim/deliver one durable event; crashed claims remain reclaimable after lease expiry; Redis wake-up failure leaves the durable row pending for fallback delivery. |

`tests/benchmarks/bench_redis_neon_phase2.py` is a standalone local benchmark (no production services). It measures application query counts (`record_db_query`), estimated UTF-8 result bytes, simulated Redis fallback rates, latency percentiles, and estimated transfer bytes using in-memory SQLite plus a simulated Redis fake.

### Local benchmark results (2026-12-31)

Local measurement only — **not** Neon production wire bytes or production latency. Healthy simulated Redis latency is 0.2 ms/op and degraded is 0.5 ms/op; Redis bytes include 32 bytes simulated command overhead per operation.

| Workload | Iterations | Mode | DB queries | DB result bytes | Redis bytes | Fallback rate | p50 / p95 ms | Est. total bytes |
|----------|-----------:|------|-----------:|----------------:|------------:|--------------:|-------------:|-----------------:|
| `paper_account_read` (1,350 B) | 400 | uncached | 400 | 540,000 | 0 | 0% | 0.006 / 0.007 | 540,000 |
| `paper_account_read` | 400 | cached | 0 | 0 | 618,800 | 0% | 0.328 / 0.401 | 618,800 |
| `market_overview_read` (4,056 B) | 300 | uncached | 300 | 1,216,800 | 0 | 0% | 0.007 / 0.009 | 1,216,800 |
| `market_overview_read` | 300 | cached | 0 | 0 | 1,310,700 | 0% | 0.342 / 0.411 | 1,310,700 |
| `dashboard_signals_read` (20,130 B) | 200 | uncached | 200 | 4,026,000 | 0 | 0% | 0.010 / 0.011 | 4,026,000 |
| `dashboard_signals_read` | 200 | cached | 0 | 0 | 4,227,000 | 0% | 0.481 / 0.618 | 4,227,000 |
| `market_overview_read` | 300 | cached, simulated Redis outage | 0 | 0 | 29,700 | 100% | 0.672 / 0.764 | 29,700 |
| `market_overview_read` | 300 | cached, simulated ~33% Redis failures | 100 | 409,000 | 1,336,376 | 33.3% | 0.792 / 1.706 | 1,745,376 |

Interpretation:
- Healthy cached reads cut measured DB queries and DB result bytes by **100%**; Redis outage mode serves local fallback with zero DB queries after warm-up; degraded mode still cuts DB queries/bytes roughly in proportion to Redis failures.
- Combined estimated bytes include Redis traffic and can exceed DB-only bytes for small payloads because the cached value crosses Redis too; Neon egress is the DB result-byte column.
- Local p50/p95 latency is dominated by simulated Redis latency versus in-memory SQLite and is not a production latency prediction.

### Required environment variables and cost basis

No new production variables or paid services were added. Cache/release variables remain `REDIS_ENABLED`, `REDIS_URL` (or legacy `CACHE_REDIS_URL`), `REDIS_KEY_PREFIX`, `REDIS_CONNECT_TIMEOUT`, `REDIS_SOCKET_TIMEOUT`, `REDIS_MAX_CONNECTIONS`, `CACHE_FALLBACK_ENABLED`, `CACHE_CONSERVATION_MODE`, `CACHE_CONSERVATION_TTL_MULTIPLIER`, `CACHE_QUERY_WARNING_THRESHOLD`, `CACHE_RESULT_BYTES_WARNING_THRESHOLD`; state storage uses `DATABASE_URL` (fallback `POSTGRES_URL`) and `STOCKPULSE_STATE_STORE`; Phase 2 integration tests need a disposable `PAPER_PHASE2_TEST_DATABASE_URL`; workflow polling can tune `WORKFLOW_OUTBOX_FALLBACK_SECONDS`.

Local cost estimate from the benchmark: repeated cached reads eliminate the DB result-byte component (for example 4,026,000 DB result bytes per 200 uncached dashboard-signal reads → 0 cached; ~20.1 GB per million requests saved locally before network overhead). Redis read traffic of roughly the payload size plus command overhead moves to the Redis provider. No production cost claim is verified; confirm with provider billing/usage after staging.

## Keys, TTLs and invalidation

Keys are `<REDIS_KEY_PREFIX>:<namespace>:<key>`. Existing `stock`, `indicator`, `price`, `market-sessions` and `market-breadth` caches have TTLs of 300, 600, 30, 300 and 30 seconds respectively. The existing synchronous cache decorators now use Redis from worker threads without requiring an earlier async cache call. New async callers can use `Cache.aget_or_set(key, fetch, ttl=...)` for process-local request coalescing; per-entry fallback TTLs honor `ttl`. Select a namespace and identity-bearing key before caching **any** authenticated/user-specific read. Never put a token or credential in the value or key. Only prefix-scoped SCAN/DELETE is supported; global flush is refused.

After committing a source-of-truth update, derived-cache writers can call `await cache.invalidate_async(key)` or `cache.invalidate_sync(key)`. Both evict local memory and target the exact Redis key. The sync method uses the native sync Redis client and can be called with an event loop running; prefer the async method in async handlers to avoid blocking on Redis. Invalidation detaches older `aget_or_set` fills so results from those fetches are discarded for caching.

Redis writes use an expiring, namespace-scoped generation. Redis checks the generation atomically with each cache SET; a successful invalidation removes the generation and the target entry atomically. A namespaced clear removes the generation before scanning the data keys. A write already using the old generation is rejected, including when its Redis command arrives after invalidation. Other in-flight writes in that namespace may also be dropped and refilled. Redis must support Lua `EVAL` on both the entry and its namespace generation key.

`cache.notification_channel("invalidate")` identifies the namespace's best-effort invalidation channel. Messages are fixed-size key fingerprints and unique notification versions, with no raw cache keys or values. `await cache.publish_wake_async()` sends a fixed wake signal to `cache.notification_channel("wake")` and returns the Redis subscriber count. The `RedisWakeup` primitive (`core.cache`) provides synchronous/async publish (`publish`/`apublish`) and bounded waits (`wait`/`wait_async`) with a process-local queue fallback and circuit breaker; paper Telegram and workflow outbox workers use it with long fallback polling timeouts. Notifications are advisory: `RedisWakeup` subscribers do not replay missed messages, so durable PostgreSQL outbox rows and periodic fallback polling remain the delivery authority. The Redis write fence does not cover a source fetch in another process that has yet to obtain a Redis generation. Do not rely on notifications or cached values to authorize trades or deliver durable events.

## Failure, rollback and verification

When Redis fails, the cache circuit breaker backs off reconnect attempts and noncritical reads may use local memory. Successful Redis writes and authoritative reads (including misses) discard any local copy of that key. If an exact-key deletion fails, that cache instance retries the deletion before trusting Redis for the key again. Pending deletions are process-local and capped at the memory cache's configured size. If that cap is exceeded, or a namespaced clear cannot complete, the instance bypasses Redis until a successful namespaced `clear()` or `aclear()`. This does not preserve invalidations across restarts or protect other processes during an outage. If PostgreSQL is unavailable, paper execution must not rely on a cached balance. In particular, a failed paper-trial authoritative checkpoint now raises instead of marking itself durable. On any persistence failure, execution remains locally denied with a marker that is cleared only by explicit reconcile/resume; the control also attempts to persist the shared suspension immediately and retries in the background once PostgreSQL is available. A process-wide deny latch keeps other workers in the same process blocked until the durable suspension is persisted or explicit reconcile/resume occurs.

The existing operator-authenticated `/metrics` endpoint includes `cache_redis_hits_total` in addition to total hits, misses, local fallbacks and Redis errors. `db_queries_total` counts completed cursor executions through the application's SQLAlchemy engines and explicitly recorded DB queries. `db_result_bytes_total` counts estimated bytes separately: for example, the application estimates the compact UTF-8 JSON size of payloads materialized from `app_state_records`. External market calls, indicator computation, scanners, dashboard aggregation, and backtests no longer call `record_db_query`, so these counters only reflect database work. These process-local counters expose no SQL, cache keys, payloads, or credentials. They cover instrumented results only and do not measure database wire bytes or Neon transfer.

Workflow outbox wake-up producer wiring: committing workflow events through `PostgresOutboxRepository.enqueue` / `enqueue_many` (when the repository owns the transaction) or through `state_store.save_state(outbox_events=...)` publishes a best-effort `workflow-outbox` wake-up after commit. `OutboxDispatcher.wake()` also publishes to local listeners and Redis. Redis failure never affects the durable PostgreSQL row; the 30-second fallback timeout and retry/dead-letter semantics are unchanged. Paper Telegram rows use their existing dedicated wake-up channel. Outbox transition methods accept an optional `claim_token` and reject updates with a mismatched token.

Rollback: with operator approval, set `REDIS_ENABLED=false` (or remove `REDIS_URL`) and restart the backend. Leave PostgreSQL records untouched; let cache entries expire, and do not flush the shared Redis instance. Before enabling in production, test an isolated staging namespace, verify backend tests and trade invariants, compare equivalent API workloads and provider-measured Neon usage, verify the Redis error/fallback counters at `/metrics` using the operator `X-API-Key` header, and have an operator confirm the provider credential rotation. No database migration is required for the cache foundation.

## Outstanding production gates
- Local paper-trial accounting, restart-exit, confirmation and approval-gate tests now pass. Unapproved strategies are shadow-only, including saved live modes on restart. Do not enable automated trading until staging verifies existing approvals and exit behavior.
- Manual paper-order endpoints now validate a fresh quote before committing cash and record the same slippage-adjusted fill in the ledger and position snapshot. The database commit and JSON snapshot write are still separate: a snapshot write failure after commit requires authoritative reconciliation. Verify this crash window before release.
- Conservation-mode TTL multiplier effects and workload-level proof of the 2 GB Neon egress target remain unverified in production; local benchmark measurements only.
- At-least-once notification delivery can still resend once if the process crashes after Telegram accepts a message but before the receipt is committed; concurrent worker tests verify single-claim delivery in normal operation, but live multi-instance fencing, live Redis reconnect/pubsub, user-cache invalidation, and the broader requested endpoint coverage remain unverified.
- No live Redis server is available in this development environment; outage/reconnect tests use fakes plus unreachable loopback checks. Verify against an isolated staging Redis before rollout.
- Historical verification counts below are superseded by the single current verification record at the end of this document.

## Rollback and release checklist
- Rollback: with operator approval, set `REDIS_ENABLED=false` (or remove `REDIS_URL`/`CACHE_REDIS_URL`) and restart the backend. Redis cache falls back to process-local memory and wake-ups fall back to bounded polling; do not flush the shared Redis instance. Leave PostgreSQL state, outbox rows, execution-control records, and paper tables untouched. No database migration is required (the durable outbox uses the existing `outbox_events` table).
- If an authoritative PostgreSQL persistence failure suspended paper execution, verify the authoritative account/ledger and use the existing operator reconcile/resume endpoints (`POST /api/upstox/paper/reconcile-resume` or `POST /api/paper/auto-trial/reconcile-resume`); do not bypass approval gates or trade from JSON cache.
- Before production: test an isolated staging namespace/open Redis, verify backend tests and trade invariants, compare equivalent API workloads and provider-measured Neon usage, verify Redis error/fallback counters at `/metrics` using the operator `X-API-Key` header, and have an operator confirm the provider credential rotation.
- Cost basis: no paid services were provisioned or pricing changed. Local benchmark evidence shows 100% reduction in measured DB result bytes on healthy cached derived reads (e.g., 4,026,000 → 0 DB bytes per 200 dashboard-signal reads); Redis traffic moves roughly the cached payload size plus command overhead to Redis. This is a local estimate only; confirm production Neon egress/cost from provider billing after staging.

## Redis/Neon stabilization — historical Task 8 evidence (superseded)

### Ten-finding regression map

| Finding | Concrete regression evidence |
|---|---|
| Stable paper-order idempotency | `tests/test_paper_idempotency_stabilization.py::test_missing_or_invalid_idempotency_keys_rejected_with_422`, `::test_auto_trade_scan_supplies_required_idempotency_key`; endpoint replay is also exercised by `tests/test_phase2_endpoint_benchmark.py::test_real_endpoint_benchmark_smoke_checks_concurrent_order_replay`. |
| Cache generation fencing across invalidation and instances | `tests/test_cache_stabilization.py::test_captured_generation_prevents_stale_fill`, `::test_failed_shared_write_does_not_fallback_after_cross_instance_invalidation`, `::test_sync_cached_decorator_stale_fill_is_fenced_across_instances`. |
| Telegram 60s idle, immediate wake and one-time legacy migration | `tests/test_paper_telegram_stabilization.py::test_idle_delay_defaults_to_60_seconds`, `::test_wakeup_rechecks_durable_outbox_without_waiting_for_idle_timeout`, `::test_legacy_events_migrate_once_and_are_delivered`, `::test_migration_marker_is_scoped_to_resolved_ledger_path`; `tests/test_paper_telegram.py::test_worker_idle_polls_use_outbox_not_full_ledger` covers the migrated legacy polling contract. |
| Atomic outbox claim-token ownership and expiry fencing | `tests/test_outbox_stabilization.py::test_claimed_transition_rejects_missing_or_empty_token`, `::test_wrong_token_leaves_claim_unchanged`, `::test_expired_worker_cannot_overwrite_reclaimed_claim`, `::test_atomic_conditional_claim_transition_allows_only_one_racer`. |
| Alert-rule cache invalidation | `tests/test_alerts_cache_stabilization.py::test_successful_alert_document_save_invalidates_rule_cache_and_monitor_copy`, `::test_replacing_existing_alert_rule_invalidates_cache`, `::test_failed_alert_document_save_does_not_invalidate`. |
| Per-request metrics, durable usage and Neon monitor | `tests/test_db_usage_stabilization.py::test_context_request_usage_propagates_into_threadpool_and_isolated_between_requests`, `::test_durable_usage_reloads_and_rolls_over_utc_day_and_month`, `::test_neon_provider_parsing_and_safe_fallbacks`, `::test_metrics_endpoint_exposes_request_and_durable_usage`. |
| Automatic 60/80/90/95% policy and paper safety | `tests/test_db_usage_stabilization.py::test_conservation_policy_thresholds_and_warning_once_per_level_day`, `::test_automatic_cache_conservation_and_namespace_clamp`, `::test_optional_background_policy_reduces_and_suspends_then_recovers`, `::test_95_percent_conservation_keeps_isolated_paper_execution_available`. |
| Namespace max TTL enforcement | `tests/test_cache_stabilization.py::test_namespace_max_ttl_defaults_cover_all_cache_namespaces`, `::test_namespace_max_ttl_clamps_normal_and_conservation`, `::test_ttl_clamp_applies_to_redis_and_memory_fallback`, `::test_namespace_max_ttl_env_override_and_constructor`. |
| Real endpoint benchmark, true expiry and side-effect assertions | `tests/test_phase2_endpoint_benchmark.py::test_real_endpoint_benchmark_smoke_emits_all_scenarios`, `::test_real_endpoint_benchmark_smoke_checks_concurrent_order_replay`; runner: `tests/benchmarks/bench_app_endpoints_phase2.py`. |
| Full regression suites | Focused stabilization command below plus full backend pytest suite and frontend Vitest/typecheck/lint commands recorded below; these are suite-level evidence, not one synthetic test. |

The benchmark drives actual FastAPI routes via `TestClient` with deterministic
patched market quotes. It lowers the market cache's real TTL to one second,
waits 1.05 seconds, and verifies a subsequent miss/refill. Paper activity uses
the real `POST /api/paper/auto-trial/order` route with a temporary file-backed
`PaperTrialDesk` (no DB key), a local API key, one stable idempotency key, and
concurrent replays; the original module desk is restored after that scenario.
The background cohort runs the actual `OutboxDispatcher.dispatch_pending`
worker iteration concurrently with `/api/market`; its fake repository contains
one in-memory event and its `urlopen` fake returns HTTP 202. No production
paper ledger, PostgreSQL outbox, external network, provider, or scheduler is
read or modified. Redis is not contacted; absent Redis URLs exercise the
application's local fallback. Run
`venv/bin/python tests/benchmarks/bench_app_endpoints_phase2.py --iterations 20
--json-out /path/to/report.json`.

Local run (`--iterations 5`, 2026-12-31; p50/p95 are computed from individual
request durations, including each request in concurrent cohorts; all HTTP
responses were 200):

| Scenario | requests | p50 ms | p95 ms | DB queries / result bytes | cache hits / misses / fallbacks | response bytes |
|---|---:|---:|---:|---:|---:|---:|
| cold cache fill | 1 | 70.759 | 70.759 | 0 / 0 | 0 / 1 / 1 | 784 |
| warm cache hits | 5 | 5.632 | 5.892 | 0 / 0 | 4 / 0 / 4 | 19,600 |
| actual TTL expiration/refill | 1 | 6.784 | 6.784 | 0 / 0 | 0 / 1 / 1 | 784 |
| degraded Redis unconfigured fallback | 5 | 5.492 | 6.185 | 0 / 0 | 4 / 1 / 5 | 19,600 |
| concurrent users (5 requests) | 5 | 26.939 | 28.933 | 0 / 0 | 5 / 0 / 5 | 3,920 |
| paper order route and concurrent idempotent replay | 5 | 352.788 | 355.217 | 0 / 0 | 0 / 0 / 0 | 51,156 |
| outbox worker plus concurrent endpoint load | 5 | 29.361 | 30.697 | 0 / 0 | 5 / 0 / 5 | 3,920 |

The run recorded one paper position created and four duplicate replays; the
fake outbox worker claimed and marked exactly one event dispatched. Cache
fallback counters indicate local process memory, not Redis hits. The market
route's deterministic external-provider source does not query PostgreSQL, so
DB query/result-byte totals are zero. ASGI body sizes and timings are local
measurements, not Neon wire bytes, production latency, or billing evidence.
The earlier clear/refill and cohort-divided concurrent latency table is
superseded by these true-expiry and per-request measurements.

### Phase 2 settings and defaults

| Setting | Default / behavior |
|---|---|
| `PAPER_TELEGRAM_IDLE_POLL_SECONDS` | `60`; minimum 1 second. Redis wakeups can trigger immediate work. |
| `CACHE_MAX_TTL_<NAMESPACE>` | Optional per-namespace max TTL override in seconds; namespace defaults are set in `core/cache.py` and clamp normal and multiplied TTLs. Use uppercase namespace spelling with non-alphanumeric separators normalized to `_`. |
| `CACHE_CONSERVATION_MODE` | `false`; legacy manual conservation switch. |
| `CACHE_CONSERVATION_TTL_MULTIPLIER` | `4`; constrained to 1–100. |
| `CACHE_AGGRESSIVE_TTL_MULTIPLIER` | `8`; default for automatic 90%/95% levels, constrained to 1–100. |
| `DB_DAILY_RESULT_BYTES_QUOTA` | Unset disables local daily threshold calculation. |
| `NEON_MONTHLY_TRANSFER_QUOTA_BYTES` | Unset disables monthly quota policy. |
| `NEON_API_KEY`, `NEON_PROJECT_ID` | Unset disables provider polling; never place credentials in logs or reports. |
| `NEON_QUOTA_REFRESH_SECONDS` | `900`; cached provider data freshness for quota policy. |
| `DB_USAGE_PATH` | `data/db_usage.json`; durable local usage tracker path. |
| `DB_USAGE_FLUSH_INTERVAL_SECONDS` | `30`; minimum 0, controls throttled atomic flush cadence. |
| `REDIS_URL` / legacy `CACHE_REDIS_URL` | Unset leaves in-process local cache fallback; configure only in approved environment. |
| `idempotency_key` | Required, non-empty, bounded request field for paper order/close and manual trial order requests; retries must reuse the same key. |

Built-in max TTL seconds (when no environment override is set): `stock=3600`,
`indicator=3600`, `price=300`, `market-sessions=3600`,
`market-overview=300`, `market-movers=300`, `market-pulse=300`,
`market-breadth=300`, `dashboard-macro=300`, `dashboard-signals=600`,
`dashboard-stock-detail=600`, `scanner-universe=86400`,
`scanner-daily=1800`, `scanner-orb=300`, `alert-rules=300`,
`alert-clock=60`, `backtest-results=86400`; unknown namespaces default to
`3600` seconds.

Automatic conservation levels are warning at 60%, conservation at 80%,
aggressive noncritical reduction at 90%, and suspension of optional background
DB workloads at 95%. The policy does not disable paper execution, risk checks,
authoritative writes, approvals, or Telegram delivery. PostgreSQL remains
authoritative. Current quota estimates use application-accounted result bytes
and are not a substitute for provider billing telemetry.

### Historical verification (superseded)

The focused totals, full-suite totals, and frontend totals formerly recorded in
this section are historical snapshots and are superseded by the current
verification section below. Other production limitations described above still
apply unless explicitly addressed there.

## Current stabilization verification (2026-12-31)

This section is the current verification record for provider quota retention,
usage accounting, alert persistence, and scan idempotency. PostgreSQL remains
authoritative; Redis is optional and is not a source of truth.

- **Provider quota on failure/expiry:** a failed provider refresh preserves the
  last successful quota sample, including a sample at/above 95%; an expired
  sample remains visible until replaced. Failure never downgrades conservative
  policy to normal. Covered by `tests/test_db_usage_stabilization.py`
  (`test_neon_provider_parsing_and_safe_fallbacks` and policy/refresh cases).
- **Cross-process usage/checkpoints:** Redis atomic counters coordinate updates
  across processes when Redis is configured; durable checkpoint replay is
  atomic/idempotent so replay does not double-count. The in-process/fake-backed
  regressions are covered by `tests/test_db_usage_stabilization.py`. Live
  multi-process Redis behavior was not verified in this run. Usage keys inherit
  `REDIS_KEY_PREFIX` (or the environment-derived `stockpulse:<environment>`
  prefix), preventing staging/production counter collisions.
- **Quota refresh and telemetry:** policy/request paths read retained local
  provider state only; Neon refreshes run in the background worker via a thread
  offload. Request telemetry updates local counters and queues Redis/checkpoint
 persistence on a daemon worker, so Redis or checkpoint I/O cannot block the
  request path. The worker coalesces notifications, flushes periodically without
  new activity, and drains pending trackers during shutdown.
- **Alert failure and quote boundary:** failed authoritative alert-document
  saves (returning false or raising) fail closed and do not invalidate alert
  caches. For paper execution, a valid live quote is still required; quote
  fallback does not authorize a fill. Covered by
  `tests/test_alerts_cache_stabilization.py` and the existing paper execution
  regressions. Alert-monitor mutations restore in-memory documents and attempt
  compensating restoration if a later document save fails; failed compensation
  latches the monitor fail-closed until operator recovery.
- **Deterministic scan replay:** an automated scan order key is derived from
  stable scan identity and order inputs, so an identical order retried by a
  new request/process uses the same key. Covered by
  `tests/test_paper_idempotency_stabilization.py` and the Task 4 change.
- **Focused regressions:** `PAPER_PHASE2_TEST_DATABASE_URL=<approved local disposable
  PostgreSQL> venv/bin/python -m pytest -q
  tests/test_db_usage_stabilization.py tests/test_alerts_cache_stabilization.py
  tests/test_paper_idempotency_stabilization.py` — **65 passed, 7 skipped, 100
  warnings**. The disposable PostgreSQL fixture was available and the scan
  replay regression executed.
 - **Full backend suite:** `PAPER_PHASE2_TEST_DATABASE_URL=<approved local
   disposable PostgreSQL> venv/bin/python -m pytest -q` — **966 passed**
   (warnings suppressed in the verification run). Paper-trading tests now create a unique disposable schema per
   test and use temporary local state/deny-marker paths. Dedicated suspension,
   reconciliation, restart-recovery, and approval-gate tests remain on their
   explicit isolation fixture.
- **Frontend:** `npm --prefix frontend test -- --run` — **244 passed (50
  files)**; `npm run typecheck` — passed; `npm run lint` — passed with zero
  ESLint warnings. Vitest emitted existing test stderr about table markup and
  cross-realm AbortSignal in tests; the suite passed.
- **Live Redis:** **not verified: no isolated live Redis available.** Neither
  `REDIS_URL` nor legacy `CACHE_REDIS_URL` was configured. No Redis endpoint
  was contacted, and no Redis keys were read or deleted.
- **UTC rollover Lua reconciliation (2026-12-31):** `venv/bin/python -m
  pytest -q tests/test_db_usage_stabilization.py --disable-warnings
  --tb=short` — **48 passed**. Full backend suite with the disposable
  PostgreSQL test URL and Redis URLs disabled — **978 passed** (warnings
  suppressed in the verification output).
  Tests cover same-month and cross-month rollovers, single-key argument/result
  handling, and journal replay after restart. Redis behavior was exercised
  through an in-memory `eval` test double; live Lua execution was not verified.
- **Safety boundary:** no production Redis/database connection, paid
  provisioning, production environment change, Redis flush, deployment, merge,
  or paper-execution/approval bypass was performed. No state was cleared to
  force a pass.
