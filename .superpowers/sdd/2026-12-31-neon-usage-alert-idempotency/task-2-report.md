# Task 2 implementation report

## Scope

Implemented only cross-process daily/monthly usage accounting in `core/db_usage.py` and the focused stabilization tests in `tests/test_db_usage_stabilization.py`. Existing Neon provider fields (`neon_provider`, including `provider_bytes` and `observed_at`) remain part of the JSON checkpoint and are carried through usage updates/checkpoints without changing provider refresh or policy behavior.

## Changes

- Added optional sync Redis usage hashes keyed by UTC daily/monthly period. Each query, result-byte, and request delta uses Redis `HINCRBY`, with checkpoint totals used to seed a previously absent hash and Redis state reconciled into usage snapshots/checkpoints.
- Added version marker `_checkpoint_version: 1`; checkpoint writes still use a same-directory temporary file, flush/fsync, and `os.replace`.
- Added an advisory file lock around checkpoint read/merge/write and the no-Redis read/modify/write path, preventing stale independent trackers from overwriting totals. The fallback continues recording in memory when the checkpoint directory cannot be created.
- Added shared-Redis tracker/restart coverage and local-file fallback coverage.

## Verification

- RED: `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py -k 'multi or process or restart or checkpoint or fallback'` — expected constructor failures before implementation (2 failed, 2 passed).
- GREEN: `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py` — **24 passed**.
- `git diff --check` — passed.
- Live Redis check: **unavailable** because no Redis URL/client was configured in this environment. No live Redis writes were attempted; the Redis path is covered by a shared atomic-operation fake.

## Self-review / limits

- Changes are limited to the two Task 2 files; no PostgreSQL, trading, alert, approval, credential, deployment, or environment behavior was changed.
- Redis was not live-tested. The local fallback is protected by POSIX `fcntl` file locking; this fallback assumes the existing usage checkpoint path is on a filesystem that supports advisory locks.
- The focused test run emits existing pytest-asyncio configuration and application/Pydantic deprecation warnings; no test failures remain.

## Round 1 fixes

Addressed reviewer findings in `core/db_usage.py` and `tests/test_db_usage_stabilization.py`:

- Replaced the sequence of per-field Redis increments with one Lua operation covering all three counters for both UTC day and month. Redis executes the two-period update atomically.
- The Lua operation first reconciles each Redis value to at least its checkpoint value, then applies the delta. This recovers checkpoint increments after a Redis outage and makes a lost Redis reply safe: an applied delta and its fallback checkpoint are reconciled with `max`, not summed again.
- The no-Redis path now updates both period buckets together while holding the file lock.
- Added configured-client outage/recovery and applied-but-reply-lost cases; the shared fake protects its Lua-equivalent update with a lock and drives two trackers concurrently. Assertions cover daily and monthly queries, bytes, and requests.
- Added a warning when a checkpoint has an unsupported explicit version while retaining readable totals; legacy checkpoints without a version remain accepted.

### Round 1 verification

- Initial RED: `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py -k 'usage_counters_coordinate or configured_redis_outage or reply_lost or concurrent_trackers'` — **1 failed, 3 passed** before the atomic Redis implementation. Review of that result showed the failure-path fakes could pass via local fallback without proving Redis was exercised, so the tests were strengthened with explicit Redis evaluation assertions.
- Final covering run: `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py -k 'usage_counters_coordinate or configured_redis_outage or reply_lost or concurrent_trackers or fallback'` — **6 passed, 21 deselected**.
- Full focused run: `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py` — **27 passed, 87 warnings in 4.50s**. Warnings are the existing pytest-asyncio configuration and application/Pydantic deprecations.
- Live Redis remains unavailable (no configured Redis URL/client); no live Redis write or flush was performed.
- `git diff --check` is included in the pre-commit verification.
