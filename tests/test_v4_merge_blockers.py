"""Tests for final merge blockers: dedicated risk projection, revalidation, real strategy contract, additive merging."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from api import upstox_trading
from core.resources.usage_tracker import ResourceUsageTracker, merge_monthly_states


def test_manual_risk_projection_rejects_outdated_revisions(monkeypatch):
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_PROJECTION", None)
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_PROJECTION_KEY", (-1, -1))
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_LAST_DB_SYNC", 0.0)

    v5 = {"positions": [], "reset_generation": 1, "version": 5}
    v4 = {"positions": [], "reset_generation": 1, "version": 4}
    assert upstox_trading.update_manual_risk_projection(v5) is True
    assert upstox_trading.update_manual_risk_projection(v4) is False
    assert upstox_trading._MANUAL_RISK_PROJECTION_KEY == (1, 5)


def test_monitor_manual_paper_risk_revalidates_before_closing(monkeypatch):
    now_iso = datetime.now(timezone.utc).isoformat()
    stale_proj = {
        "initial_capital": 100_000.0,
        "capital": 100_000.0,
        "cash": 90_000.0,
        "realized_pnl": 0.0,
        "version": 2,
        "reset_generation": 0,
        "positions": [
            {
                "id": "p-closed-elsewhere",
                "symbol": "TCS",
                "side": "BUY",
                "quantity": 1,
                "entry_price": 4000.0,
                "current_price": 4000.0,
                "stop_loss": 3900.0,
                "target": 4200.0,
                "status": "OPEN",
                "unrealized_pnl": 0.0,
                "entry_time": now_iso,
            }
        ],
        "trades": [],
    }
    fresh_committed = {
        **stale_proj,
        "version": 3,
        "positions": [{**stale_proj["positions"][0], "status": "CLOSED"}],
    }
    close_calls = []

    class _ActiveControl:
        locally_blocked = False

    async def fake_load(*, for_execution=True):
        assert for_execution is True
        return fresh_committed

    async def fake_close(pos_id, req):
        close_calls.append(pos_id)

    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_PROJECTION", None)
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_PROJECTION_KEY", (-1, -1))
    monkeypatch.setattr(upstox_trading, "_MANUAL_RISK_LAST_DB_SYNC", 0.0)
    upstox_trading.update_manual_risk_projection(stale_proj)
    monkeypatch.setattr(upstox_trading.paper_repo, "_execution_control", lambda _a: _ActiveControl())
    monkeypatch.setattr(upstox_trading.paper_repo, "load_manual_account", fake_load)
    monkeypatch.setattr(upstox_trading, "close_paper_position", fake_close)
    monkeypatch.setattr(
        upstox_trading.PaperTradingDesk, "_validated_quote", lambda _s, _sym, _q: {"last_price": 3800.0}
    )
    monkeypatch.setattr(
        upstox_trading.upstox_engine,
        "get_latest_quotes",
        lambda: {"TCS": {"last_price": 3800.0, "timestamp": now_iso}},
    )

    assert asyncio.run(upstox_trading.monitor_manual_paper_risk()) == 0
    assert close_calls == []


def test_merge_monthly_states_sums_independent_processes():
    a = ResourceUsageTracker(process_id="worker-a")
    b = ResourceUsageTracker(process_id="worker-b")
    a.record_redis_command("GET", component="cache_async", count=10)
    b.record_redis_command("GET", component="cache_async", count=40)
    merged = merge_monthly_states(b.export_monthly_state(), a.export_monthly_state())
    assert merged["redis_commands_total"] == 50
    assert merged["redis_by_component"]["cache_async"] == 50
    # Replay of worker-b is idempotent.
    merged_again = merge_monthly_states(b.export_monthly_state(), merged)
    assert merged_again["redis_commands_total"] == 50
