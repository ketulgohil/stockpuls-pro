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

## Keys, TTLs and invalidation

Keys are `<REDIS_KEY_PREFIX>:<namespace>:<key>`. Existing `stock`, `indicator`, `price`, `market-sessions` and `market-breadth` caches have TTLs of 300, 600, 30, 300 and 30 seconds respectively. The existing synchronous cache decorators now use Redis from worker threads without requiring an earlier async cache call. New async callers can use `Cache.aget_or_set(key, fetch, ttl=...)` for process-local request coalescing; per-entry fallback TTLs honor `ttl`. Select a namespace and identity-bearing key before caching **any** authenticated/user-specific read. Never put a token or credential in the value or key. Only prefix-scoped SCAN/DELETE is supported; global flush is refused.

After committing a source-of-truth update, derived-cache writers can call `await cache.invalidate_async(key)` or `cache.invalidate_sync(key)`. Both evict local memory and target the exact Redis key. The sync method uses the native sync Redis client and can be called with an event loop running; prefer the async method in async handlers to avoid blocking on Redis. Invalidation detaches older `aget_or_set` fills so results from those fetches are discarded for caching.

`cache.notification_channel("invalidate")` identifies the namespace's best-effort invalidation channel. Messages are fixed-size key fingerprints and unique notification versions, with no raw cache keys or values. `await cache.publish_wake_async()` sends a fixed wake signal to `cache.notification_channel("wake")` and returns the Redis subscriber count. Notifications are advisory: this release does not start subscribers, replay missed messages, or impose a distributed fence on fills running in other processes. Do not rely on them to authorize trades or deliver durable events.

## Failure, rollback and verification

When Redis fails, the cache circuit breaker backs off reconnect attempts and noncritical reads may use local memory. Successful Redis writes and authoritative reads (including misses) discard any local copy of that key. If an exact-key deletion fails, that cache instance retries the deletion before trusting Redis for the key again. Pending deletions are process-local and capped at the memory cache's configured size. If that cap is exceeded, or a namespaced clear cannot complete, the instance bypasses Redis until a successful namespaced `clear()` or `aclear()`. This does not preserve invalidations across restarts or protect other processes during an outage. If PostgreSQL is unavailable, paper execution must not rely on a cached balance. In particular, a failed paper-trial authoritative checkpoint now raises instead of marking itself durable; broader restart reconciliation requires further verification.

The existing operator-authenticated `/metrics` endpoint includes `cache_redis_hits_total` in addition to total hits, misses, local fallbacks and Redis errors. `db_queries_total` counts completed cursor executions through the application's SQLAlchemy engines and explicitly recorded queries. `db_result_bytes_total` sums estimates supplied by callers to `record_db_query`; the engine hook does not consume rows just to count bytes. These are process-local counters with no SQL, cache keys, contents, or credentials. Result-byte estimates cover only instrumented callers and are not provider-measured Neon transfer.

Rollback: with operator approval, set `REDIS_ENABLED=false` (or remove `REDIS_URL`) and restart the backend. Leave PostgreSQL records untouched; let cache entries expire, and do not flush the shared Redis instance. Before enabling in production, test an isolated staging namespace, verify backend tests and trade invariants, compare equivalent API workloads and provider-measured Neon usage, verify the Redis error/fallback counters at `/metrics` using the operator `X-API-Key` header, and have an operator confirm the provider credential rotation. No database migration is required for the cache foundation.

## Outstanding production gates
- Local paper-trial accounting, restart-exit, confirmation and approval-gate tests now pass. Unapproved strategies are shadow-only, including saved live modes on restart. Do not enable automated trading until staging verifies existing approvals and exit behavior.
- Manual paper-order endpoints now validate a fresh quote before committing cash and record the same slippage-adjusted fill in the ledger and position snapshot. The database commit and JSON snapshot write are still separate: a snapshot write failure after commit requires authoritative reconciliation. Verify this crash window before release.
- No provider-measured before/after Neon transfer, broad result-byte coverage, conservation-mode thresholds, separate infrastructure-health endpoint, or workload-level proof of the 2 GB target has been implemented.
- Full notification idempotency across process crash after Telegram acceptance but before receipt commit, multi-instance worker fencing, user-cache invalidation, frontend query tuning and the broader requested endpoint coverage remain unverified.
- Latest full backend run in the default environment: **791 passed, 1 failed**; the failure is `tests/test_upstox_api.py::test_paper_trading_order_flow`, because the configured local `stockpulse` PostgreSQL database does not exist. That order-flow test passed against a migrated, disposable localhost database; the database was removed afterwards. Frontend lint, typecheck and full Vitest suite (**237 passed**) pass.
