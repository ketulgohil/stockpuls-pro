# Neon Usage, Alert Persistence, and Scan Idempotency Stabilization

## Intent

Close four narrowly scoped reliability gaps while preserving PostgreSQL authority,
paper-only execution, existing credentials/data, and human approval gates.

## Goals

- Refresh Neon quota data independently from request handling.
- Retain the last successful provider reading across API failures and freshness expiry;
  a stale reading must not silently downgrade a 95% conservation state to normal.
- Coordinate daily/monthly usage accounting across backend processes and restarts
  using atomic Redis increments where available plus durable checkpoints.
- Make alert create, update, pause, and delete fail closed when authoritative
  persistence fails; local snapshots must never be reported as authoritative.
- Generate deterministic idempotency keys for automated scan-created paper orders.
- Add regression coverage and consolidate the operations document's conflicting
  historical test totals.

## Non-goals and constraints

- No architecture redesign, unrelated features, schema migrations, paid resources,
  production environment changes, deployment, merge, or Redis flush.
- Redis remains an optional coordination/cache layer. PostgreSQL remains the source
  of truth for authoritative business state.
- Provider/API failures preserve the last known quota sample and apply a conservative
  policy; they do not reset usage to normal.
- Existing manual approval and paper-trading safety gates remain unchanged.

## Approaches

1. **Approved: strengthen existing seams.** Extend `core/db_usage.py` with an
   independent refresh/checkpoint path, Redis atomic counter coordination, and
   conservative stale-data handling; make `api/alerts.py` persistence failures
   explicit; derive scan idempotency from stable order inputs.
2. PostgreSQL-only coordination would add unnecessary database traffic and would
   not use the requested Redis atomic fast path.
3. Redis-first authority would complicate recovery and conflict with the existing
   PostgreSQL-authoritative model.

## Design

- Quota refresh runs through the existing background/monitor lifecycle, records
  successful provider observations durably, and leaves the prior observation intact
  when refresh fails or expires. Policy evaluation treats unknown/stale provider
  state conservatively.
- Usage deltas increment Redis keys atomically by UTC day/month when Redis is
  available. A checkpoint containing totals and the last applied state is flushed
  atomically to the existing durable usage path; restart recovery reconciles the
  checkpoint without double-counting.
- Alert mutation helpers check the authoritative `save_state` result and propagate
  an HTTP error on false/exception. Cache invalidation occurs only after success.
- Automated scan orders use a stable hash of scan identity, symbol, side, and
  execution/batch identity, so retries replay rather than create new paper orders.
- Tests cover provider failure/stale retention, multi-process/restart usage
  accounting, all alert mutation failure paths, and repeated scan-order retries.
- `docs/redis-operations.md` receives one current verification summary and clearly
  labels any historical results or unavailable live-Redis checks.

## Verification

Run focused regressions, the full backend suite against disposable PostgreSQL,
frontend tests/typecheck/lint as applicable, and an isolated Redis integration
check if a local Redis endpoint is available. Do not claim live Redis behavior
when only fakes or unavailable-endpoint checks were run.
