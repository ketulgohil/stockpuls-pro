# Redis and Neon egress design

## Intent
Reduce redundant Neon result transfer and repeated computation without changing paper-trading execution or durability. Treat the 2 GB target as a measured target, not a promise.

## Boundaries
- PostgreSQL remains authoritative for accounts, orders, approvals, outbox receipts and risk controls; never serve an unverified cached account as current.
- Existing uncommitted trading, alert and Telegram work is part of the starting tree and must be preserved and tested, not silently replaced.
- Extend `core/cache.py`; cache public/derived reads with bounded, configurable TTLs, environment namespace, and user identity in keys where applicable.
- Fallback memory is suitable only for noncritical read caches; local JSON is not proof of authoritative database availability.
- No production connection, secrets, migration, deploy, paid provisioning, or cache-wide Redis flush.

## Approaches
- Replace the cache and move durable state into Redis: rejected because it introduces a second source of truth and endangers trading.
- Cache every endpoint wholesale: rejected because authenticated and live data have different freshness/authorization requirements.
- Recommended: harden existing cache, instrument before-and-after query/bytes estimates, then add narrowly scoped cache-aside integrations to proven high-egress paths and targeted invalidation. Keep optional Redis wake-ups separate from durable notifications.

## Scope and ordering
1. Establish local baseline and classify relevant reads/writes; verify the pending edits on this branch.
2. Harden async Redis connections, timeouts, retries, circuit breaker, namespacing, TTL/fallback, invalidation, coalescing and metrics; use fake Redis for tests.
3. Integrate safe derived/public reads and fix repeated authoritative reads only with explicit invalidation or freshness guarantees.
4. Optimize paper-trading, Telegram, alert and frontend paths without weakening trading cadence or durability.
5. Measure equivalent workloads and provide an operator deployment/rollback checklist. Features without evidence stay explicitly unverified.

## Failure rules
On Redis failure, continue only safe noncritical reads; do not return stale trading authority. On Neon failure, refuse execution-critical writes and never silently create an empty account. Cache failures must not reveal URLs, keys or credentials in logs.
