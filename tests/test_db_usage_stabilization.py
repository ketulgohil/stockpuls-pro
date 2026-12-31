"""Regression coverage for request-scoped and durable database usage telemetry."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone
import json

import pytest


def test_request_usage_counts_queries_and_result_bytes_without_global_double_count(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    from core import db_usage
    from core.cache import record_db_query, record_db_result_bytes

    db_usage.reset_for_tests()
    token = db_usage.start_request()
    record_db_query("engine", result_bytes=7)
    record_db_result_bytes(11)
    usage = db_usage.end_request(token)

    assert usage == {"queries": 1, "result_bytes": 18}
    assert db_usage.request_metrics_snapshot()["queries_sum"] == 1
    assert db_usage.request_metrics_snapshot()["requests"] == 1


def test_context_request_usage_propagates_into_threadpool_and_isolated_between_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    from core import db_usage
    from core.cache import record_db_query

    db_usage.reset_for_tests()
    with ThreadPoolExecutor(max_workers=1) as pool:
        token = db_usage.start_request()
        pool.submit(copy_context().run, record_db_query, "sync-endpoint").result()
        first = db_usage.end_request(token)
        token = db_usage.start_request()
        second = db_usage.end_request(token)
    assert first["queries"] == 1
    assert second["queries"] == 0
    assert db_usage.request_metrics_snapshot()["queries_sum"] == 1


def test_durable_usage_reloads_and_rolls_over_utc_day_and_month(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage
    from core.cache import record_db_query

    db_usage.reset_for_tests()
    db_usage.set_usage_clock_for_tests(datetime(2026, 1, 31, 23, 59, tzinfo=timezone.utc))
    record_db_query("one", result_bytes=5)
    db_usage.flush_usage()
    reloaded = db_usage.UsageTracker(path=str(tmp_path / "usage.json"))
    assert reloaded.snapshot()["daily"]["2026-01-31"]["queries"] == 1
    assert reloaded.snapshot()["monthly"]["2026-01"]["result_bytes"] == 5
    db_usage.set_usage_clock_for_tests(datetime(2026, 2, 1, 0, 1, tzinfo=timezone.utc))
    record_db_query("two", result_bytes=9)
    db_usage.flush_usage()
    data = json.loads((tmp_path / "usage.json").read_text())
    assert data["daily"]["2026-02-01"]["queries"] == 1
    assert data["monthly"]["2026-02"]["result_bytes"] == 9
    db_usage.set_usage_clock_for_tests(None)


def test_durable_usage_updates_are_thread_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    monkeypatch.setenv("DB_USAGE_FLUSH_INTERVAL_SECONDS", "0")
    from core import db_usage
    from core.cache import record_db_query

    db_usage.reset_for_tests()
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: record_db_query("parallel"), range(200)))
    db_usage.flush_usage()
    assert db_usage.usage_snapshot()["day"]["queries"] == 200


def test_tracker_directory_creation_failure_does_not_break_recording(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    from core import db_usage
    from core.cache import record_db_query, record_db_result_bytes

    db_usage.reset_for_tests()
    tracker = db_usage._get_tracker()
    from pathlib import Path
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("denied")))
    token = db_usage.start_request()
    record_db_query("sync", result_bytes=4)
    record_db_result_bytes(5)
    result = db_usage.end_request(token)

    assert result == {"queries": 1, "result_bytes": 9}
    assert db_usage.request_metrics_snapshot()["queries_sum"] == 1


def test_neon_provider_parsing_and_safe_fallbacks(monkeypatch):
    from core.db_usage import NeonQuotaMonitor

    monkeypatch.setenv("NEON_API_KEY", "secret-value")
    monkeypatch.setenv("NEON_PROJECT_ID", "project-1")
    monitor = NeonQuotaMonitor(fetcher=lambda **kwargs: {
        "projects": [{"consumption": {"public_network_transfer_bytes": 100,
                                      "private_network_transfer_bytes": 25}}]
    })
    assert monitor.snapshot(refresh=True)["provider_bytes"] == 125
    nested = NeonQuotaMonitor._parse({"projects": [{"metrics": [
        {"metric": "public_network_transfer_bytes", "values": [{"value": 40}]},
        {"metric": "private_network_transfer_bytes", "values": [{"value": 3}]},
    ]}]})
    assert nested == 43
    assert NeonQuotaMonitor(fetcher=lambda **kwargs: (_ for _ in ()).throw(RuntimeError("secret-value"))).snapshot(refresh=True) is None
    class FailedResponse:
        status_code = 503

        def json(self):
            return {"public_network_transfer_bytes": 123}

    assert NeonQuotaMonitor(fetcher=lambda **kwargs: FailedResponse()).snapshot(refresh=True) is None
    monkeypatch.delenv("NEON_API_KEY")
    monkeypatch.setenv("NEON_MONTHLY_TRANSFER_QUOTA_BYTES", "999")
    assert NeonQuotaMonitor().snapshot(refresh=True)["quota_bytes"] == 999


@pytest.mark.asyncio
async def test_metrics_endpoint_exposes_request_and_durable_usage(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    import core.auth as auth
    monkeypatch.setattr(auth, "_API_KEY", "test-key")
    from fastapi.testclient import TestClient
    import main

    response = TestClient(main.app).get("/metrics", headers={"X-API-Key": "test-key"})
    assert response.status_code == 200
    assert "http_request_db_queries_sum" in response.text
    assert "db_usage_day_queries" in response.text
    from starlette.requests import Request
    from starlette.responses import Response
    from core.cache import record_db_query
    request = Request({"type": "http", "method": "GET", "path": "/synthetic",
                       "headers": [], "query_string": b"", "server": ("test", 80),
                       "scheme": "http", "client": ("test", 1), "root_path": ""})
    from core.db_usage import request_metrics_snapshot
    before = request_metrics_snapshot()

    async def endpoint(_request):
        record_db_query("synthetic-engine-query")
        return Response("ok")

    await main.metrics_middleware(request, endpoint)
    updated = (await main.metrics()).body.decode()
    after = request_metrics_snapshot()
    assert after["queries_sum"] == before["queries_sum"] + 1
    assert after["queries_count"] == before["queries_count"] + 1
    assert f"http_request_db_queries_sum {after['queries_sum']}\n" in updated


def test_sync_fastapi_route_records_request_usage_in_threadpool(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_USAGE_PATH", str(tmp_path / "usage.json"))
    import core.auth as auth
    monkeypatch.setattr(auth, "_API_KEY", "test-key")
    from fastapi.testclient import TestClient
    import main
    from core.db_usage import request_metrics_snapshot
    from core.cache import record_db_query

    def sync_route():
        from core.db_usage import _request_usage
        usage = _request_usage.get()
        assert usage is not None
        record_db_query("sync-route")
        return {"usage": usage.snapshot()}

    main.app.add_api_route("/_test_db_usage_sync_route", sync_route)
    test_route = main.app.router.routes.pop()
    main.app.router.routes.insert(0, test_route)
    before = request_metrics_snapshot()
    try:
        response = TestClient(main.app).get("/_test_db_usage_sync_route")
    finally:
        main.app.router.routes[:] = [
            route for route in main.app.router.routes
            if getattr(route, "path", None) != "/_test_db_usage_sync_route"
        ]

    assert response.status_code == 200
    after = request_metrics_snapshot()
    assert response.json()["usage"] == {"queries": 1, "result_bytes": 0}
    assert after["requests"] == before["requests"] + 1
