# Task 5 Report — Alert rule cache invalidation

## Status

Implemented and verified on `feat/redis-neon-phase2`.

## Changes

- `api/alerts.py`: `_save_json` now invalidates the namespaced alert-rule cache after a successful save of `ALERTS_FILE`. This covers add/update, pause/resume, delete, and `check_alerts` rule mutations through the shared persistence path.
- Uses `Cache.invalidate_sync`, which clears local memory and performs namespaced Redis epoch/key invalidation and invalidation notification using the cache's synchronous-safe path. No global Redis flush is used.
- Refreshes the local monitor-document cache only after a successful save; failure raises before cache invalidation.
- `tests/test_alerts_cache_stabilization.py`: added regressions for mutation paths, check-triggered save, failed persistence, local fallback eviction, and shared-Redis cache instances.

## TDD evidence

The initial RED run failed on save invalidation and `check_alerts` invalidation as expected. After implementation, the focused suite passed.

## Verification

- `venv/bin/python -m pytest -q tests/test_alerts_cache_stabilization.py tests/test_telegram_batch1.py` — **12 passed**.
- `venv/bin/python -m pytest -q tests/test_cache_phase2.py tests/test_cache_stabilization.py` — **32 passed**, 73 pre-existing/deprecation warnings.
- `git diff --check` — passed.

## Concerns

The cache-suite warnings are existing pytest-asyncio, Pydantic/FastAPI, Inngest, and datetime deprecations; no test failures. The plan document was already untracked and was not included in the commit.

## Round 1 fix

- `_save_json` now checks the boolean result from `save_state` and returns without invalidating either alert-rule or monitor-document cache state when persistence returns `False`. Exceptions continue to propagate as before.
- Added a RED-first regression proving a false save result does not invalidate the rules cache, and a regression proving the add endpoint replaces an existing same-identity rule and invalidates the cache.
- RED evidence: `test_false_alert_document_save_does_not_invalidate` failed because invalidation was called despite `save_state` returning `False`.
- Verification: `TESTING=1 REDIS_URL= venv/bin/python -m pytest -q tests/test_alerts_cache_stabilization.py tests/test_telegram_batch1.py tests/test_cache_phase2.py tests/test_cache_stabilization.py` — **46 passed**, 73 warnings (existing deprecations).
- `git diff --check` — passed.
