"""Tests for authenticated chart workspace persistence and unified audit history."""

from fastapi.testclient import TestClient

from api import chart_workspace as cw
from core.auth import verify_api_key
from main import app


def test_chart_workspace_persistence_and_audit_history(tmp_path, monkeypatch):
    ws_file = tmp_path / "chart_workspace.json"
    alerts_file = tmp_path / "alerts.json"
    alerts_file.write_text('{"audit": [{"event": "rule_created", "id": "a1", "symbol": "RELIANCE", "time": "2026-12-23T10:00:00+05:30"}]}')
    monkeypatch.setattr(cw, "WORKSPACE_FILE", str(ws_file))
    monkeypatch.setattr(cw, "ALERTS_FILE", str(alerts_file))
    app.dependency_overrides[verify_api_key] = lambda: True

    try:
        client = TestClient(app)

        # Save initial workspace with a drawing and indicator
        ws1 = {
            "version": 1,
            "symbol": "RELIANCE",
            "resolution": "15m",
            "chartType": "candles",
            "theme": "dark",
            "pricePaneLayout": "single",
            "priceScale": "linear",
            "indicators": [{"id": "i1", "kind": "VWAP", "period": 20, "color": "#111111", "visible": True}],
            "drawings": [{"id": "d1", "kind": "horizontal", "symbol": "RELIANCE", "resolution": "15m", "points": [{"time": 1, "price": 100}], "color": "#111111", "visible": True, "locked": False, "createdAt": "", "updatedAt": ""}],
        }
        r = client.put("/api/chart/workspace", json={"workspace": ws1})
        assert r.status_code == 200
        assert r.json()["audit_added"] >= 2

        # Read back
        g = client.get("/api/chart/workspace")
        assert g.status_code == 200
        assert g.json()["workspace"]["symbol"] == "RELIANCE"
        assert len(g.json()["workspace"]["drawings"]) == 1

        # Update workspace removing drawing and changing layout
        ws2 = {**ws1, "resolution": "5m", "drawings": []}
        r2 = client.put("/api/chart/workspace", json={"workspace": ws2})
        assert r2.status_code == 200

        # Explicit trading audit event
        tr = client.post("/api/chart/audit", json={"category": "trading", "event": "paper_order_placed", "symbol": "RELIANCE", "details": {"qty": 10}})
        assert tr.status_code == 200

        # Unified audit merges alert, drawing, layout, and trading entries
        audit = client.get("/api/chart/audit").json()["entries"]
        categories = {e["category"] for e in audit}
        assert {"alert", "drawing", "layout", "trading"}.issubset(categories)

        # Category filter works
        draw_only = client.get("/api/chart/audit?category=drawing").json()["entries"]
        assert all(e["category"] == "drawing" for e in draw_only)
        assert {e["event"] for e in draw_only} == {"drawing_added", "drawing_removed"}
    finally:
        app.dependency_overrides.pop(verify_api_key, None)


def test_chart_workspace_requires_auth():
    client = TestClient(app)
    r = client.get("/api/chart/workspace")
    assert r.status_code == 401
