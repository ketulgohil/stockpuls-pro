"""Phase 1 (v4) tests: read/execution separation, revision monotonicity, snapshot bootstrap."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from api import upstox_trading
from core.paper_read_snapshot import read_verified_snapshot


def test_marked_manual_portfolio_never_mutates_on_get(monkeypatch, tmp_path):
    """GET portfolio must never trigger close_paper_position even past SL/target."""
    close_calls = []

    async def fake_close(*args, **kwargs):
        close_calls.append((args, kwargs))
        raise AssertionError("GET portfolio must never execute a close mutation")

    sample_account = {
        "initial_capital": 100_000.0,
        "capital": 100_000.0,
        "cash": 90_000.0,
        "realized_pnl": 0.0,
        "version": 3,
        "reset_generation": 1,
        "positions": [
            {
                "id": "pos-1",
                "symbol": "RELIANCE",
                "side": "BUY",
                "quantity": 10,
                "entry_price": 1000.0,
                "current_price": 1000.0,
                "stop_loss": 950.0,
                "target": 1100.0,
                "status": "OPEN",
                "unrealized_pnl": 0.0,
                "entry_time": datetime.now(timezone.utc).isoformat(),
            }
        ],
        "trades": [],
    }

    async def fake_load(*, for_execution=True):
        # Must be called read-only (for_execution=False) on GET.
        assert for_execution is False
        return sample_account

    monkeypatch.setattr(upstox_trading, "close_paper_position", fake_close)
    monkeypatch.setattr(upstox_trading.paper_repo, "load_manual_account", fake_load)
    monkeypatch.setattr(upstox_trading.paper_desk, "storage_file", tmp_path / "manual.json")
    monkeypatch.setattr(
        upstox_trading.upstox_engine,
        "get_latest_quotes",
        lambda: {"RELIANCE": {"last_price": 900.0, "timestamp": datetime.now(timezone.utc).isoformat()}},
    )

    summary = asyncio.run(upstox_trading.marked_manual_portfolio())
    assert close_calls == []
    assert summary["positions"][0]["current_price"] == 900.0

    # Snapshot should be bootstrapped automatically without requiring a trade.
    snap = read_verified_snapshot("manual_desk", tmp_path / "manual.json")
    assert snap is not None
    assert snap["revision"] == 3
    assert snap["reset_generation"] == 1
