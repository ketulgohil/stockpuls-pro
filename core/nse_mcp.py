"""Lightweight HTTP JSON-RPC client for official NSE India MCP servers.

Supports:
- nse-bhavcopy: https://mcp.nseindia.in/bhavcopy/cm/mcp (EOD bhavcopy, breadth, mood, valuations, history)
- cm-market:    https://mcp.nseindia.in/cmmkt/mcp       (live gainers/losers, quotes, market wraps)

No API key required. Responses are cached in memory with short TTLs and fail gracefully.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, Optional

import httpx

NSE_BHAVCOPY_URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
NSE_CM_MARKET_URL = "https://mcp.nseindia.in/cmmkt/mcp"

SERVER_URLS = {
    "bhavcopy": NSE_BHAVCOPY_URL,
    "cm-market": NSE_CM_MARKET_URL,
}

_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}

_cache: Dict[str, tuple[float, Any]] = {}


class NSEMCPClient:
    """Reusable JSON-RPC client for NSE India's public MCP endpoints."""

    def __init__(self, timeout: float = 12.0):
        self.timeout = timeout

    def _cache_key(self, server: str, tool_name: str, arguments: Dict[str, Any]) -> str:
        return f"{server}:{tool_name}:{json.dumps(arguments, sort_keys=True, default=str)}"

    def _rpc(self, url: str, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params is not None:
            payload["params"] = params
        resp = httpx.post(url, json=payload, headers=_HEADERS, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"NSE MCP error: {data['error']}")
        return data.get("result") or {}

    def list_tools(self, server: str) -> Dict[str, Any]:
        url = SERVER_URLS.get(server)
        if not url:
            raise ValueError(f"Unknown NSE MCP server: {server}")
        return self._rpc(url, "tools/list")

    def call_tool(
        self,
        server: str,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        *,
        ttl_seconds: int = 60,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        url = SERVER_URLS.get(server)
        if not url:
            raise ValueError(f"Unknown NSE MCP server: {server}")
        args = arguments or {}
        key = self._cache_key(server, tool_name, args)
        now = time.time()

        if not force_refresh and ttl_seconds > 0 and key in _cache:
            expires_at, cached_val = _cache[key]
            if now < expires_at:
                return {"cached": True, "server": server, "tool": tool_name, "data": cached_val}

        result = self._rpc(url, "tools/call", {"name": tool_name, "arguments": args})
        parsed = _extract_tool_content(result)
        if ttl_seconds > 0:
            _cache[key] = (now + ttl_seconds, parsed)
        return {"cached": False, "server": server, "tool": tool_name, "data": parsed}


def _extract_tool_content(result: Dict[str, Any]) -> Any:
    """Decode MCP tool response content (parses embedded JSON text when present)."""
    content = result.get("content")
    if isinstance(content, list) and content:
        texts = [item.get("text", "") for item in content if isinstance(item, dict) and item.get("type") == "text"]
        if len(texts) == 1:
            raw = texts[0].strip()
            try:
                return json.loads(raw)
            except (ValueError, TypeError):
                return raw
        if texts:
            return "\n".join(texts)
    return result


nse_mcp_client = NSEMCPClient()
