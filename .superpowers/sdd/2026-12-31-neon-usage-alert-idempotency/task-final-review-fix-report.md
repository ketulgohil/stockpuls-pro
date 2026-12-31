# Final-review fix report

## Status

Implemented and verified on branch `feat/redis-neon-phase2`.

## Findings addressed

1. **Stale provider checkpoint overwrite**
   - `UsageTracker._flush_locked()` now compares `neon_provider.observed_at` values while holding the existing file lock.
   - A locally loaded provider sample is only written when it is newer than the durable sample. A stale tracker therefore cannot replace a newer Neon quota observation.
   - Malformed/missing provider records remain safely handled without changing the existing checkpoint format or policy semantics.

2. **Redis-to-file fallback loss**
   - Before applying a fallback delta, the file-locked path now reconciles each counter field with the process-local absolute totals.
   - This preserves successful Redis increments that have not yet reached the JSON checkpoint, then applies the outage-time delta exactly once.
   - The regression also re-enables the fake Redis path and checkpoints after recovery to verify totals remain stable and are not replayed.

## Tests added

- `test_stale_tracker_cannot_overwrite_newer_provider_checkpoint`
- `test_redis_increment_survives_later_outage_file_fallback`

## Verification

- `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py -k "provider or quota or redis or fallback or checkpoint or process or multi or restart"` — **13 passed**
- `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py` — **29 passed**, 87 warnings
- `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py tests/test_alerts_cache_stabilization.py tests/test_paper_idempotency_stabilization.py tests/test_paper_trading_phase2.py` — **56 passed, 24 skipped**, 99 warnings
- `git diff --check` — **passed**
- No `DATABASE_URL`/`POSTGRES_URL` was available in the environment, so disposable PostgreSQL verification was not run.
- No `REDIS_URL` was available; no live Redis endpoint was contacted.

## Concerns

- Existing deprecation warnings from Pydantic/FastAPI and `datetime.utcnow()` remain unchanged.
- No change was needed in `docs/redis-operations.md`; its existing verification wording remains accurate for these fixes.
