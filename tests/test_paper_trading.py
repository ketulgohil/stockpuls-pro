import os
import json
from datetime import datetime, timedelta
import pytest
from core.intraday.paper_trading import PaperTradingDesk
from core.trader_core.calendar import IST

TEST_STORAGE = "data/test_paper_trading.json"

@pytest.fixture(autouse=True)
def clean_storage():
    if os.path.exists(TEST_STORAGE):
        os.remove(TEST_STORAGE)
    yield
    if os.path.exists(TEST_STORAGE):
        os.remove(TEST_STORAGE)

def test_paper_trade_lifecycle():
    desk = PaperTradingDesk(initial_capital=1000000.0, storage_file=TEST_STORAGE)

    # Check initial summary
    summary = desk.get_summary()
    assert summary["initial_capital"] == 1000000.0
    assert summary["cash"] == 1000000.0
    assert summary["invested"] == 0.0
    assert summary["open_positions_count"] == 0

    # Execute buy order
    pos = desk.execute_buy(
        symbol="RELIANCE",
        quantity=100,
        stop_loss=2400.0,
        target=2600.0,
        notes="Test ORB breakout",
        entry_price=2500.0
    )

    assert pos is not None
    assert pos["symbol"] == "RELIANCE"
    assert pos["quantity"] == 100
    assert pos["entry_price"] == 2500.0
    assert pos["status"] == "OPEN"
    assert "id" in pos

    # Verify cash deduction (1,000,000 - 250,000 = 750,000)
    summary_after_buy = desk.get_summary()
    assert summary_after_buy["cash"] == 750000.0
    assert summary_after_buy["invested"] == 250000.0
    assert summary_after_buy["open_positions_count"] == 1

    # Update MTM with unrealized profit
    events = desk.update_mtm({"RELIANCE": _valid_quote("RELIANCE", 2550.0)})
    assert len(events) == 0  # No SL or target hit

    summary_mtm = desk.get_summary()
    assert summary_mtm["unrealized_pnl"] == 5000.0  # (2550 - 2500) * 100
    assert summary_mtm["current_value"] == 255000.0

    # Update MTM with target hit (> 2600.0)
    events = desk.update_mtm({"RELIANCE": _valid_quote("RELIANCE", 2610.0)})
    assert len(events) == 1
    assert events[0]["event"] == "TARGET_HIT"
    assert events[0]["position_id"] == pos["id"]

    # Verify position is now closed and cash returned with profit
    summary_closed = desk.get_summary()
    assert summary_closed["open_positions_count"] == 0
    assert summary_closed["closed_positions_count"] == 1
    assert summary_closed["realized_pnl"] == 11000.0  # (2610 - 2500) * 100
    assert summary_closed["cash"] == 1011000.0

def test_equity_high_water_mark_initializes_persists_and_is_monotonic(tmp_path):
    path = tmp_path / "hwm.json"
    desk = PaperTradingDesk(initial_capital=1000.0, storage_file=str(path))
    assert desk.equity_high_water_mark == 1000.0
    desk.sync_authoritative_account_state(1200.0, current_equity=1200.0)
    assert desk.equity_high_water_mark == 1200.0

    restored = PaperTradingDesk(initial_capital=1.0, storage_file=str(path))
    assert restored.equity_high_water_mark == 1200.0
    restored.sync_authoritative_account_state(900.0, current_equity=900.0)
    assert restored.equity_high_water_mark == 1200.0
    assert restored.equity_high_water_mark_at

    marked_at = restored.equity_high_water_mark_at
    restored.sync_authoritative_account_state(800.0, current_equity=800.0)
    assert restored.equity_high_water_mark == 1200.0
    assert restored.equity_high_water_mark_at == marked_at


def test_fresh_hwm_timestamp_is_persisted_and_survives_reload(tmp_path):
    path = tmp_path / "fresh-hwm.json"
    desk = PaperTradingDesk(initial_capital=1000.0, storage_file=str(path))

    created_at = desk.equity_high_water_mark_at
    assert created_at
    assert desk.equity_high_water_mark_persisted is True
    assert json.loads(path.read_text())["equity_high_water_mark_at"] == created_at

    desk.sync_authoritative_account_state(900.0, current_equity=900.0)
    assert desk.equity_high_water_mark_at == created_at

    restored = PaperTradingDesk(initial_capital=1.0, storage_file=str(path))
    assert restored.equity_high_water_mark_at == created_at


def test_legacy_hwm_below_initial_capital_is_corrected_and_persisted(tmp_path):
    path = tmp_path / "legacy-hwm.json"
    path.write_text(json.dumps({
        "initial_capital": 1000.0,
        "cash": 900.0,
        "positions": [],
        "equity_high_water_mark": 500.0,
        "equity_high_water_mark_at": "2026-12-25T10:00:00+00:00",
    }))

    desk = PaperTradingDesk(storage_file=str(path))

    assert desk.equity_high_water_mark == 1000.0
    saved = json.loads(path.read_text())
    assert saved["equity_high_water_mark"] == 1000.0
    assert saved["equity_high_water_mark_at"] != "2026-12-25T10:00:00+00:00"


def test_legacy_hwm_initialization_flag_survives_save_and_reload(tmp_path):
    path = tmp_path / "legacy-state.json"
    path.write_text(json.dumps({
        "initial_capital": 1000.0,
        "cash": 1250.0,
        "positions": [],
    }))

    desk = PaperTradingDesk(storage_file=str(path))

    assert desk.equity_high_water_mark_legacy_initialized is True
    assert json.loads(path.read_text())[
        "equity_high_water_mark_legacy_initialized"
    ] is True
    restored = PaperTradingDesk(storage_file=str(path))
    assert restored.equity_high_water_mark_legacy_initialized is True


def test_authoritative_rising_production_equity_updates_persisted_hwm(tmp_path):
    path = tmp_path / "production-equity.json"
    desk = PaperTradingDesk(initial_capital=1000.0, storage_file=str(path))
    desk.positions = [{
        "symbol": "TEST",
        "status": "OPEN",
        "quantity": 1,
        "entry_price": 100.0,
        "current_price": 100.0,
    }]
    desk.sync_authoritative_account_state(1000.0, current_equity=1250.0)

    assert desk.equity_high_water_mark == 1250.0
    restored = PaperTradingDesk(storage_file=str(path))
    assert restored.equity_high_water_mark == 1250.0

def test_stop_loss_trigger():
    desk = PaperTradingDesk(initial_capital=500000.0, storage_file=TEST_STORAGE)
    pos = desk.execute_buy(
        symbol="TCS",
        quantity=50,
        stop_loss=3450.0,
        target=3600.0,
        notes="Support test",
        entry_price=3500.0
    )

    # Trigger stop loss (ltp <= 3450)
    events = desk.update_mtm({"TCS": _valid_quote("TCS", 3440.0)})
    assert len(events) == 1
    assert events[0]["event"] == "STOP_LOSS_HIT"
    assert events[0]["position_id"] == pos["id"]

    summary = desk.get_summary()
    assert summary["open_positions_count"] == 0
    assert summary["realized_pnl"] == -3000.0  # (3440 - 3500) * 50

def test_manual_close_position():
    desk = PaperTradingDesk(initial_capital=500000.0, storage_file=TEST_STORAGE)
    pos = desk.execute_buy(
        symbol="INFY",
        quantity=200,
        stop_loss=1450.0,
        target=1600.0,
        notes="Manual close test",
        entry_price=1500.0
    )

    closed_pos = desk.close_position(pos["id"], exit_price=1550.0, reason="MANUAL")
    assert closed_pos["status"] == "CLOSED"
    assert closed_pos["exit_price"] == 1550.0
    assert closed_pos["realized_pnl"] == 10000.0  # (1550 - 1500) * 200

    summary = desk.get_summary()
    assert summary["open_positions_count"] == 0
    assert summary["realized_pnl"] == 10000.0

def test_insufficient_cash():
    desk = PaperTradingDesk(initial_capital=10000.0, storage_file=TEST_STORAGE)
    with pytest.raises(ValueError, match="Insufficient cash"):
        desk.execute_buy(
            symbol="RELIANCE",
            quantity=100,
            stop_loss=2400.0,
            target=2600.0,
            notes="Too expensive",
            entry_price=2500.0
        )


class _QuoteEngine:
    def __init__(self, quote):
        self.quote = quote

    def get_latest_quotes(self):
        return {"RELIANCE": self.quote}


def _valid_quote(symbol, price, now=None):
    now = now or datetime.now(IST)
    return {
        "symbol": symbol,
        "last_price": price,
        "bid": price - 0.5,
        "ask": price + 0.5,
        "volume": 1000,
        "last_trade_time": now.isoformat(),
    }


def test_engine_quote_is_authoritative_over_caller_price():
    now = datetime.now(IST)
    engine = _QuoteEngine({
        "symbol": "RELIANCE",
        "last_price": 100.0,
        "bid": 99.5,
        "ask": 100.5,
        "volume": 1000,
        "last_trade_time": now.isoformat(),
    })
    desk = PaperTradingDesk(initial_capital=10_000.0, storage_file=TEST_STORAGE)

    with pytest.raises(ValueError, match="quote"):
        desk.execute_buy("RELIANCE", 1, 90.0, 110.0, entry_price=90.0, engine=engine)


def test_auto_buy_rejects_stale_quote():
    now = datetime.now(IST)
    engine = _QuoteEngine({
        "symbol": "RELIANCE",
        "last_price": 100.0,
        "bid": 99.5,
        "ask": 100.5,
        "volume": 1000,
        "last_trade_time": (now - timedelta(minutes=5)).isoformat(),
    })
    desk = PaperTradingDesk(initial_capital=10_000.0, storage_file=TEST_STORAGE)

    result = __import__("asyncio").run(
        desk._execute_auto_buy(
            "RELIANCE", {"stop_loss": 90.0, "target": 110.0}, desk.auto_trade_config,
            engine.get_latest_quotes(), engine,
        )
    )
    assert result is None


def test_update_mtm_does_not_fill_from_unvalidated_caller_quote():
    desk = PaperTradingDesk(initial_capital=100_000.0, storage_file=TEST_STORAGE)
    pos = desk.execute_buy("RELIANCE", 10, 90.0, 110.0, entry_price=100.0)

    events = desk.update_mtm({"RELIANCE": {"last_price": 120.0}})

    assert events == []
    assert pos["status"] == "OPEN"
    assert desk.cash == 99_000.0


def test_paper_and_trial_use_identical_shared_sizing(tmp_path):
    from core.execution_policy import calculate_execution_size
    import asyncio

    risk = {
        "risk_per_trade_pct": 1.0,
        "max_exposure_per_instrument_pct": 15.0,
        "max_capital_utilization_pct": 80.0,
        "fee_bps": 5.0,
        "slippage_bps": 5.0,
    }
    expected = calculate_execution_size(50_000.0, 50_000.0, 100.0, 90.0, risk)["quantity"]
    desk = PaperTradingDesk(initial_capital=50_000.0, storage_file=str(tmp_path / "paper.json"))
    desk.risk_config = risk
    engine = _QuoteEngine(_valid_quote("RELIANCE", 100.0))
    result = asyncio.run(desk._execute_auto_buy(
        "RELIANCE", {"stop_loss": 90.0, "target": 110.0},
        {"position_size_pct": 0.15}, engine.get_latest_quotes(), engine,
    ))
    assert result["qty"] == expected
