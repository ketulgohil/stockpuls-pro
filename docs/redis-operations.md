# Redis cache: configuration and release notes

Redis accelerates **derived, non-authoritative** reads. PostgreSQL remains the source of truth for paper accounts, orders, approvals, risk controls, alert delivery receipts and durable events. This release is a cache-foundation change, **not** completion of all proposed endpoint integrations or a measured Neon egress reduction.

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

Set `CACHE_CONSERVATION_MODE=true` to degrade non-authoritative reads to fewer backend calls while **never** serving stale authoritative trading state (paper accounts, orders, risk controls, approvals). In conservation mode:
- Cached endpoints bypass the cache and fetch fresh data (still non-authoritative)
- Authoritative endpoints (paper execution, account state) remain uncached with TTL=0
- Warning thresholds: `CACHE_QUERY_WARNING_THRESHOLD` (default 50 queries/request) and `CACHE_RESULT_BYTES_WARNING_THRESHOLD` (default 512KB) log warnings when exceeded

### Query/result instrumentation

- `record_db_query(operation, result_bytes)` — call after DB fetch to count queries and estimate result bytes
- `record_db_result_bytes(bytes)` — call when query already counted (e.g., by SQLAlchemy listener)
- Metrics exposed at `/metrics`: `db_queries_total`, `db_result_bytes_total`, `cache_redis_hits_total`, `cache_hits_total`, `cache_misses_total`, `cache_fallbacks_total`, `cache_redis_errors_total`

### Frontend React Query tuning (preserves visible freshness)

| Query | staleTime | refetchInterval | Rationale |
|-------|-----------|-----------------|-----------|
| Chart history (intraday) | 30s | 60s | Visible candle freshness |
| Exchange schedule | 5min | 5min | Changes once daily |
| Paper auto-trial | 5s | — (no refetch) | Trading execution freshness, retry=false |
| Global default | 5min | — | General queries |

## Keys, TTLs and invalidation

Keys are `<REDIS_KEY_PREFIX>:<namespace>:<key>`. Existing `stock`, `indicator`, `price`, `market-sessions` and `market-breadth` caches have TTLs of 300, 600, 30, 300 and 30 seconds respectively. The existing synchronous cache decorators now use Redis from worker threads without requiring an earlier async cache call. New async callers can use `Cache.aget_or_set(key, fetch, ttl=...)` for process-local request coalescing; per-entry fallback TTLs honor `ttl`. Select a namespace and identity-bearing key before caching **any** authenticated/user-specific read. Never put a token or credential in the value or key. Only prefix-scoped SCAN/DELETE is supported; global flush is refused.

After committing a source-of-truth update, derived-cache writers can call `await cache.invalidate_async(key)` or `cache.invalidate_sync(key)`. Both evict local memory and target the exact Redis key. The sync method uses the native sync Redis client and can be called with an event loop running; prefer the async method in async handlers to avoid blocking on Redis. Invalidation detaches older `aget_or_set` fills so results from those fetches are discarded for caching.

Redis writes use an expiring, namespace-scoped generation. Redis checks the generation atomically with each cache SET; a successful invalidation removes the generation and the target entry atomically. A namespaced clear removes the generation before scanning the data keys. A write already using the old generation is rejected, including when its Redis command arrives after invalidation. Other in-flight writes in that namespace may also be dropped and refilled. Redis must support Lua `EVAL` on both the entry and its namespace generation key.

`cache.notification_channel("invalidate")` identifies the namespace's best-effort invalidation channel. Messages are fixed-size key fingerprints and unique notification versions, with no raw cache keys or values. `await cache.publish_wake_async()` sends a fixed wake signal to `cache.notification_channel("wake")` and returns the Redis subscriber count. Notifications are advisory: this release does not start subscribers or replay missed messages. The Redis write fence does not cover a source fetch in another process that has yet to obtain a Redis generation. Do not rely on notifications or cached values to authorize trades or deliver durable events.

## Failure, rollback and verification

When Redis fails, the cache circuit breaker backs off reconnect attempts and noncritical reads may use local memory. Successful Redis writes and authoritative reads (including misses) discard any local copy of that key. If an exact-key deletion fails, that cache instance retries the deletion before trusting Redis for the key again. Pending deletions are process-local and capped at the memory cache's configured size. If that cap is exceeded, or a namespaced clear cannot complete, the instance bypasses Redis until a successful namespaced `clear()` or `aclear()`. This does not preserve invalidations across restarts or protect other processes during an outage. If PostgreSQL is unavailable, paper execution must not rely on a cached balance. In particular, a failed paper-trial authoritative checkpoint now raises instead of marking itself durable; broader restart reconciliation requires further verification.

The existing operator-authenticated `/metrics` endpoint includes `cache_redis_hits_total` in addition to total hits, misses, local fallbacks and Redis errors. `db_queries_total` counts completed cursor executions through the application's SQLAlchemy engines and explicitly recorded queries. `db_result_bytes_total` counts estimated bytes separately: for example, the application estimates the compact UTF-8 JSON size of payloads materialized from `app_state_records`. Use `record_db_result_bytes` when the engine has already counted the query. These process-local counters expose no SQL, cache keys, payloads, or credentials. They cover instrumented results only and do not measure database wire bytes or Neon transfer.

Rollback: with operator approval, set `REDIS_ENABLED=false` (or remove `REDIS_URL`) and restart the backend. Leave PostgreSQL records untouched; let cache entries expire, and do not flush the shared Redis instance. Before enabling in production, test an isolated staging namespace, verify backend tests and trade invariants, compare equivalent API workloads and provider-measured Neon usage, verify the Redis error/fallback counters at `/metrics` using the operator `X-API-Key` header, and have an operator confirm the provider credential rotation. No database migration is required for the cache foundation.

## Outstanding production gates
- Local paper-trial accounting, restart-exit, confirmation and approval-gate tests now pass. Unapproved strategies are shadow-only, including saved live modes on restart. Do not enable automated trading until staging verifies existing approvals and exit behavior.
- Manual paper-order endpoints now validate a fresh quote before committing cash and record the same slippage-adjusted fill in the ledger and position snapshot. The database commit and JSON snapshot write are still separate: a snapshot write failure after commit requires authoritative reconciliation. Verify this crash window before release.
- Conservation-mode thresholds and workload-level proof of the 2 GB Neon egress target remain unverified; local benchmark measurements only.
- Full notification idempotency across process crash after Telegram acceptance but before receipt commit, multi-instance worker fencing, user-cache invalidation, and the broader requested endpoint coverage remain unverified.
- Latest full backend run in the default environment: **827 passed, 2 failed** (pre-existing, database unavailable); Frontend lint, typecheck and full Vitest suite (**237 passed**) pass.
