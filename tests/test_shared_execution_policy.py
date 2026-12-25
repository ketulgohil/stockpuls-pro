"""Tests for SP-07 unified execution, strict risk budget, future-quote, crossed-book, and aggregate exposure guards."""

from datetime import datetime, timedelta, timezone

import pytest

from core.experiment.execution import Quote, fill_price_for_side, opposite_depth_available
from core.intraday.risk_engine import calculate_position_size, validate_order_inputs
from core.strategy_lab import LabError, Store
from core.strategy_lab.indicators import create_indicator, create_version
from core.strategy_lab.paper import LIVE_EXECUTION_ENABLED, create_account, execute_paper_order
from core.strategy_lab.strategies import (
    approve_strategy_version,
    create_strategy,
    create_strategy_version,
    run_backtest,
)
from core.strategy_lab.validation import register_indicator_engine
from core.trader_core.calendar import IST


def _utc(offset_seconds=0):
    return datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc) + timedelta(seconds=offset_seconds)


def test_strict_paper_only_invariant():
    assert LIVE_EXECUTION_ENABLED is False


def test_strict_risk_budget_inclusive_of_costs_no_15pct_overrun():
    # risk_budget = 1% of 100,000 = 1,000
    # risk_per_share = 10 -> naive qty = 100 (risk = 1,000)
    # With est_cost = 100, total risk = 1,100 (10% overrun - previously allowed under 1.15x!)
    sizing = calculate_position_size(
        available_cash=100_000,
        total_capital=100_000,
        entry_price=100.0,
        stop_loss=90.0,
        risk_per_trade_pct=1.0,
        max_exposure_pct=100.0,
        max_utilization_pct=100.0,
        cost_fn=lambda e, s, q: 100.0,
    )
    assert sizing["quantity"] * 10.0 + 100.0 <= 1000.0
    assert sizing["quantity"] == 90


def test_validate_order_inputs_rejects_non_finite_and_invalid_values():
    assert validate_order_inputs(entry_price=100.0, stop_loss=95.0, target=110.0, quantity=5, estimated_costs=10.0) is None
    assert validate_order_inputs(entry_price=float("nan"), stop_loss=95.0, target=110.0, quantity=5) == "non_finite_entry_price"
    assert validate_order_inputs(entry_price=float("inf"), stop_loss=95.0, target=110.0, quantity=5) == "non_finite_entry_price"
    assert validate_order_inputs(entry_price=-10.0, stop_loss=95.0, target=110.0, quantity=5) == "non_positive_price"
    assert validate_order_inputs(entry_price=100.0, stop_loss=95.0, target=110.0, quantity=True) == "invalid_quantity"
    assert validate_order_inputs(entry_price=100.0, stop_loss=95.0, target=110.0, quantity=5, estimated_costs=-1.0) == "negative_costs"


def test_crossed_book_rejected_for_fills():
    now = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
    crossed = Quote(
        symbol="RELIANCE",
        timestamp=now,
        received_at=now,
        last_price=2500.0,
        bid=2505.0,
        ask=2500.0,  # crossed: ask < bid
        bid_qty=100.0,
        ask_qty=100.0,
        depth_present=True,
    )
    assert opposite_depth_available(crossed) is False
    assert fill_price_for_side(crossed, "BUY", slippage_bps=5.0) is None
    assert fill_price_for_side(crossed, "SELL", slippage_bps=5.0) is None


def test_paper_ledger_rejects_future_quote_non_finite_and_aggregate_exposure(tmp_path):
    store = Store(tmp_path / "exec_lab")
    now = _utc()
    create_account(
        store,
        slug="agg",
        name="Aggregate Test",
        initial_capital=100_000.0,
        execution_enabled=True,
        risk_limits={"max_exposure_pct": 20.0},
    )
    engine_name = "sp07_exec_engine"
    register_indicator_engine(
        engine_name,
        lambda b, _p: {"signals": [{"bar_time": b[0]["time"], "confirmed_at": b[0]["time"], "direction": "bullish", "signal_kind": "break"}]},
    )
    create_indicator(store, slug=engine_name, name=engine_name, fidelity="exact", status="verified")
    iv = create_version(store, engine_name, parameters={}, formula_spec={"engine": engine_name}, fidelity="exact", status="verified", open_questions=[])
    create_strategy(store, slug="sp07_s", name="SP07")
    sv = create_strategy_version(store, "sp07_s", indicator_version_id=iv["id"])
    bars = [
        {"time": _utc(-3600 * (3 - i)).isoformat(), "open": 100, "high": 103 if i >= 2 else 101, "low": 99, "close": 101, "volume": 10}
        for i in range(4)
    ]
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    approved = approve_strategy_version(store, sv["id"], approved_by="ops")

    # Non-finite price/qty rejected
    with pytest.raises(LabError, match="invalid_input"):
        execute_paper_order(
            store, "agg", execution_key="nf1", symbol="BTCUSD", side="buy",
            qty=float("nan"), price=100.0, quote_time=now.isoformat(),
            source_kind="strategy_version", source_ref="s", strategy_version_id=approved["id"], now=now,
        )

    # Future quote rejected
    fut = execute_paper_order(
        store, "agg", execution_key="f1", symbol="BTCUSD", side="buy",
        qty=10, price=100.0, quote_time=_utc(60).isoformat(),
        source_kind="strategy_version", source_ref="s", strategy_version_id=approved["id"], now=now,
    )
    assert fut["status"] == "rejected"
    assert fut["reject_reason"] == "future_quote"

    # First buy: 120 * ~100.05 = ~12,006 (<= 20,000 limit) -> FILLED
    first = execute_paper_order(
        store, "agg", execution_key="e1", symbol="BTCUSD", side="buy",
        qty=120, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="s", strategy_version_id=approved["id"], now=now,
    )
    assert first["status"] == "filled"

    # Second buy: 100 * ~100.05 = ~10,005 -> AGGREGATE ~22,011 (> 20,000 limit) -> REJECTED
    second = execute_paper_order(
        store, "agg", execution_key="e2", symbol="BTCUSD", side="buy",
        qty=100, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="s", strategy_version_id=approved["id"], now=now,
    )
    assert second["status"] == "rejected"
    assert second["reject_reason"] == "max_exposure_exceeded"

    # Cross-symbol portfolio total exposure limit
    create_account(
        store,
        slug="port_cap",
        name="Portfolio Cap",
        initial_capital=100_000.0,
        execution_enabled=True,
        risk_limits={"max_exposure_pct": 25.0, "max_total_exposure_pct": 30.0},
    )
    p1 = execute_paper_order(
        store, "port_cap", execution_key="pc1", symbol="SYM_A", side="buy",
        qty=200, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="s", strategy_version_id=approved["id"], now=now,
    )
    assert p1["status"] == "filled"
    p2 = execute_paper_order(
        store, "port_cap", execution_key="pc2", symbol="SYM_B", side="buy",
        qty=150, price=100.0, quote_time=now.isoformat(),
        source_kind="strategy_version", source_ref="s", strategy_version_id=approved["id"], now=now,
    )
    assert p2["status"] == "rejected"
    assert p2["reject_reason"] == "max_total_exposure_exceeded"


def test_validate_risk_checks_blocks_non_finite_price():
    from core.intraday.risk_engine import validate_risk_checks

    res = validate_risk_checks(
        symbol="RELIANCE",
        entry_price=float("nan"),
        stop_loss=95.0,
        target=110.0,
        quantity=10,
        available_cash=50_000.0,
        initial_capital=50_000.0,
        total_equity=50_000.0,
        today_realized_pnl=0.0,
        open_positions_count=0,
        today_entries_count=0,
        positions=[],
        risk_config={},
    )
    assert res["passed"] is False
    assert res["rejection_reason"] == "non_finite_entry_price"


def test_fresh_quotes_rejects_crossed_book_negative_volume_and_stale_or_future():
    from datetime import datetime, timedelta
    from core.intraday.paper_trial import _fresh_quotes
    from core.trader_core.calendar import IST

    start = datetime(2026, 12, 25, 9, 15, tzinfo=IST)
    now = datetime(2026, 12, 25, 10, 0, tzinfo=IST)
    valid_ts = (now - timedelta(seconds=10)).isoformat()
    stale_ts = (now - timedelta(seconds=120)).isoformat()
    future_ts = (now + timedelta(seconds=30)).isoformat()

    quotes = {
        "RELIANCE.NS": {"last_price": 2500.0, "volume": 1000, "last_trade_time": valid_ts, "bid": 2499.5, "ask": 2500.5},
        "CROSSED.NS": {"last_price": 100.0, "volume": 100, "last_trade_time": valid_ts, "bid": 101.0, "ask": 100.0},
        "NEGVOL.NS": {"last_price": 100.0, "volume": -5, "last_trade_time": valid_ts},
        "STALE.NS": {"last_price": 100.0, "volume": 100, "last_trade_time": stale_ts},
        "FUTURE.NS": {"last_price": 100.0, "volume": 100, "last_trade_time": future_ts},
        "NANBID.NS": {"last_price": 100.0, "volume": 100, "last_trade_time": valid_ts, "bid": float("nan"), "ask": 100.5},
    }
    fresh = _fresh_quotes(quotes, now, start)
    assert list(fresh.keys()) == ["RELIANCE"]
    assert fresh["RELIANCE"]["provider_timestamp"] == valid_ts
    assert fresh["RELIANCE"]["volume"] == 1000
