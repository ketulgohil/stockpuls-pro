"""Unit tests for the official NSE India MCP client and API wrapper."""

from fastapi.testclient import TestClient

from core.nse_mcp import NSEMCPClient, _extract_tool_content
from main import app


def test_extract_tool_content_parses_json():
    res = {"content": [{"type": "text", "text": '{"advances": 1500, "declines": 800}'}]}
    assert _extract_tool_content(res) == {"advances": 1500, "declines": 800}


def test_extract_tool_content_preserves_plain_text():
    res = {"content": [{"type": "text", "text": "Market is open"}]}
    assert _extract_tool_content(res) == "Market is open"


def test_nse_mcp_client_caches_responses(monkeypatch):
    calls = {"n": 0}
    client = NSEMCPClient()

    def fake_rpc(url, method, params=None):
        calls["n"] += 1
        return {"content": [{"type": "text", "text": '{"ok": true}'}]}

    monkeypatch.setattr(client, "_rpc", fake_rpc)
    r1 = client.call_tool("cm-market", "cm_get_data_status", ttl_seconds=60)
    r2 = client.call_tool("cm-market", "cm_get_data_status", ttl_seconds=60)
    assert r1["cached"] is False
    assert r2["cached"] is True
    assert r2["data"] == {"ok": True}
    assert calls["n"] == 1


def test_nse_mcp_api_routes_registered():
    client = TestClient(app)
    paths = set(client.get("/openapi.json").json()["paths"].keys())
    for expected in (
        "/api/nse-mcp/tools",
        "/api/nse-mcp/status",
        "/api/nse-mcp/gainers",
        "/api/nse-mcp/losers",
        "/api/nse-mcp/quote/{symbol}",
        "/api/nse-mcp/breadth",
        "/api/nse-mcp/mood",
        "/api/nse-mcp/valuation/{index_name}",
        "/api/nse-mcp/corporate-actions/{symbol}",
        "/api/nse-mcp/history/{symbol}",
        "/api/nse-mcp/wrap/{kind}",
    ):
        assert expected in paths
