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

This does **not** automatically invalidate caches for changes made by other processes. Do not cache mutable watchlists, alert rules, chart workspaces, balances, risk state or strategy approvals until their writers implement cross-process invalidation/versioning. The local fallback may be stale during an outage; it must not be used to authorize trades.

## Failure, rollback and verification

When Redis fails, the cache circuit breaker backs off reconnect attempts and noncritical reads may use local memory. A Redis miss while connected does not resurrect a local value invalidated elsewhere. If PostgreSQL is unavailable, paper execution must not rely on a cached balance. In particular, a failed paper-trial authoritative checkpoint now raises instead of marking itself durable; broader restart reconciliation requires further verification.

Rollback: with operator approval, set `REDIS_ENABLED=false` (or remove `REDIS_URL`) and restart the backend. Leave PostgreSQL records untouched; let cache entries expire, and do not flush the shared Redis instance. Before enabling in production, test an isolated staging namespace, verify backend tests and trade invariants, compare equivalent API workloads and provider-measured Neon usage, verify the Redis error/fallback counters at `/metrics` using the operator `X-API-Key` header, and have an operator confirm the provider credential rotation. No database migration is required for the cache foundation.

## Outstanding production gates
- Local paper-trial accounting, restart-exit, confirmation and approval-gate tests now pass. Unapproved strategies are shadow-only, including saved live modes on restart. Do not enable automated trading until staging verifies existing approvals and exit behavior.
- Manual paper-order endpoints now validate a fresh quote before committing cash and record the same slippage-adjusted fill in the ledger and position snapshot. The database commit and JSON snapshot write are still separate: a snapshot write failure after commit requires authoritative reconciliation. Verify this crash window before release.
- No provider-measured before/after Neon transfer, database result-byte instrumentation, conservation-mode thresholds, separate infrastructure-health endpoint, or workload-level proof of the 2 GB target has been implemented.
- Full notification idempotency across process crash after Telegram acceptance but before receipt commit, multi-instance worker fencing, user-cache invalidation, frontend query tuning and the broader requested endpoint coverage remain unverified.
- `/metrics` counters are process-local, not fleet totals. They report cache requests, not Neon bandwidth or provider usage.
- Latest full backend run in the default environment: **791 passed, 1 failed**; the failure is `tests/test_upstox_api.py::test_paper_trading_order_flow`, because the configured local `stockpulse` PostgreSQL database does not exist. That order-flow test passed against a migrated, disposable localhost database; the database was removed afterwards. Frontend lint, typecheck and full Vitest suite (**237 passed**) pass.
