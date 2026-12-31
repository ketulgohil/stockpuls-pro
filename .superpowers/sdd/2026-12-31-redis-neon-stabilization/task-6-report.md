# Task 6 implementation report

## Outcome

Implemented per-request database usage metrics, durable daily/monthly usage tracking, and an optional Neon consumption-history monitor.

- `core/db_usage.py` adds ContextVar request counters, a thread-safe in-process aggregator, atomic JSON persistence with throttled and explicit flush, UTC daily/monthly buckets, bounded history, and a short-timeout Neon API monitor with tolerant parsing and TTL caching.
- `core/cache.py` preserves the existing `record_db_query` and `record_db_result_bytes` APIs while forwarding each event once to usage tracking. Query recording increments query count; result-byte-only recording does not.
- `main.py` scopes request accounting in the HTTP middleware, exports request/daily/monthly metrics at `/metrics`, exposes provider/local quota metrics when configured, and flushes usage on shutdown.
- `tests/conftest.py` directs test usage output to a temporary file. New tests cover tracker reload/rollover/concurrency, request isolation and thread-context propagation, provider parsing/fallback, and endpoint metrics.

## Accounting audit

Production call sites found: the SQLAlchemy `after_cursor_execute` listener calls `record_db_query("sqlalchemy")`; the `AppStateRecord` load listener calls `record_db_result_bytes(...)`. No separate production callers manually recount those SQLAlchemy queries. Existing explicit callers in tests/benchmarks retain their original behavior and signatures.

## Verification

- RED: ran the new test module before implementation; all six tests failed because the usage module/API did not exist (the initial HTTP check also exposed an auth setup issue in the test, corrected before GREEN).
- GREEN: `venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py tests/test_cache_task4.py tests/test_cache_phase2.py tests/test_cache_stabilization.py` — **48 passed**.
- `venv/bin/python -m compileall -q core/db_usage.py core/cache.py main.py tests/test_db_usage_stabilization.py` — passed.
- `git diff --check` — passed.

Existing test/dependency deprecation warnings remain; no test failures.

## Notes

- Neon lookup is best-effort and logs only the exception class on failure, never the response/error text or credentials.
- If Neon credentials are unavailable or lookup fails, local quota metrics are emitted only when `NEON_MONTHLY_TRANSFER_QUOTA_BYTES` is configured. Local result-byte estimates are clearly labeled separately from Neon provider transfer bytes.
- No production configuration, database, Redis, deployment, or paid provisioning changes were made.

## Round 1 review fixes

- Moved usage tracker parent-directory creation inside the guarded flush error path. Added a regression test monkeypatching `Path.mkdir` to raise `OSError`; query and result-byte recording still return and request counters remain available. Confirmed RED before the fix.
- Injected Neon fetcher responses now check HTTP status before calling `.json()`/parsing. Added a non-2xx response regression case; confirmed RED before the fix.
- Added a real `TestClient` request to a temporary synchronous FastAPI route. The route runs in FastAPI's threadpool, records a query, and returns its request-scoped counters; the middleware records the completed request. Confirmed the route test passes.
- Verification: `TESTING=1 REDIS_URL= DB_USAGE_PATH=<temporary path> venv/bin/python -m pytest -q tests/test_db_usage_stabilization.py tests/test_cache_task4.py tests/test_cache_phase2.py tests/test_cache_stabilization.py` — **50 passed**. Existing dependency/deprecation warnings remain.
