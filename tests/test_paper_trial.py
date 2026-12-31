from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from core.intraday import paper_trial
from core.trader_core.calendar import IST


class Quotes:
    def __init__(self):
        self.quotes = {}

    def get_latest_quotes(self):
        return self.quotes

    def quote(self, symbol, now, price, volume=1_000):
        self.quotes[symbol] = {
            "symbol": symbol.removesuffix(".NS"),
            "last_price": price,
            "bid": price - 0.5,
            "ask": price + 0.5,
            "volume": volume,
            "last_trade_time": now.isoformat(),
        }


def test_scan_throttles_volatile_snapshot_writes_but_persists_trade_changes(tmp_path, monkeypatch):
    from core import state_store

    writes = []
    original_save = state_store.save_state
    monkeypatch.setattr(
        state_store,
        "save_state",
        lambda key, payload, **kwargs: (writes.append(key), original_save(key, payload, **kwargs))[1],
    )
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    initial_writes = len(writes)

    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    broker = Quotes()
    for index in range(4):
        when = start + timedelta(minutes=index)
        broker.quote("TEST", when, 100 + index)
        desk.scan(broker, when, [(start, end)])
    assert len(writes) == initial_writes

    desk.execute_buy("TEST", 1, 90.0, 120.0, entry_price=100.0)
    assert len(writes) == initial_writes + 1


def test_trial_observes_budget_and_exits_even_when_paused(tmp_path, monkeypatch, approve_trial):
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: {
        "stop_loss": 95, "target_1": 110,
    })
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)
    path = tmp_path / "trial.json"
    desk = paper_trial.PaperTrialDesk(path)
    assert desk.cash == 50_000
    approve_trial(desk, "orb")
    desk.set_strategy_modes({"orb": "live"})
    desk.set_enabled(True)
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    broker = Quotes()
    for index in range(6):
        when = start + timedelta(minutes=index)
        broker.quote("TEST.NS", when, 100, 1_000 + 200 * index)
        broker.quote("EXPENSIVE", when, 9_000, 1_000 + 200 * index)
        broker.quote("TEST.BO", when, 100)
        desk.scan(broker, when, [(start, end)])
    assert len(desk.positions) == 1
    position = desk.positions[0]
    assert position["symbol"] == "TEST"
    assert position["quantity"] == 75
    # Automated buys include the configured 5 bps adverse fill (100 -> 100.05).
    assert desk.cash == pytest.approx(50_000 - 75 * 100.05)
    assert any(candidate["result"] == "Above available position budget" for candidate in desk.candidates)
    assert any(candidate["rejection_reason"] == "budget" for candidate in desk.candidates)
    assert any(candidate["proposed_quantity"] == 0 for candidate in desk.candidates
               if candidate["rejection_reason"] == "budget")
    when += timedelta(seconds=30)
    broker.quote("TEST.NS", when, 100)
    desk.scan(broker, when, [(start, end)])
    assert len(desk.positions) == 1

    desk.set_enabled(False)
    when = end - timedelta(minutes=4)
    broker.quote("TEST.NS", when, 102)
    desk.scan(broker, when, [(start, end)])
    assert position["exit_reason"] == "SESSION_EXIT"
    # The session exit also applies 5 bps adverse slippage (102 -> 101.949).
    assert desk.cash == pytest.approx(50_000 - 75 * 100.05 + 75 * 101.949)
    restored = paper_trial.PaperTrialDesk(path)
    assert not restored.auto_trade_enabled
    assert restored.review()["realized_pnl"] == pytest.approx(75 * (101.949 - 100.05))


def test_manual_and_automated_trial_high_water_marks_are_isolated(tmp_path):
    trial = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    manual = paper_trial.PaperTrialDesk(tmp_path / "manual.json")
    trial.sync_authoritative_account_state(60_000.0, current_equity=60_000.0)
    assert manual.equity_high_water_mark == 50_000.0
    assert trial.equity_high_water_mark == 60_000.0


def test_trial_high_water_mark_persists_across_reload(tmp_path):
    path = tmp_path / "trial-hwm.json"
    desk = paper_trial.PaperTrialDesk(path)
    desk.sync_authoritative_account_state(60_000.0, current_equity=60_000.0)
    marked_at = desk.equity_high_water_mark_at

    restored = paper_trial.PaperTrialDesk(path)

    assert restored.equity_high_water_mark == 60_000.0
    assert restored.equity_high_water_mark_at == marked_at


def test_trial_legacy_hwm_flag_survives_trial_save(tmp_path):
    path = tmp_path / "legacy-trial.json"
    path.write_text('{"initial_capital": 50000, "cash": 50000, "positions": []}')

    desk = paper_trial.PaperTrialDesk(path)

    assert desk.equity_high_water_mark_legacy_initialized is True
    assert '"equity_high_water_mark_legacy_initialized": true' in path.read_text()


def test_trial_risk_summary_normalizes_epoch_and_malformed_quote_timestamps(tmp_path):
    path = tmp_path / "timestamp-trial.json"
    desk = paper_trial.PaperTrialDesk(path)
    desk.positions = [{
        "symbol": "TEST",
        "status": "OPEN",
        "quantity": 1,
        "entry_price": 100.0,
        "current_price": 100.0,
        "stop_loss": 90.0,
    }]
    now = datetime(2026, 12, 28, 10, 0, tzinfo=IST)
    tape = Quotes()
    tape.quotes["TEST"] = {
        "last_price": 101.0,
        "provider_timestamp": int(now.timestamp() * 1000),
    }

    fresh = desk._current_portfolio_risk_summary(tape, now)
    assert fresh["mark_data_quality"]["status"] == "available"

    tape.quotes["TEST"]["provider_timestamp"] = "not-a-timestamp"
    malformed = desk._current_portfolio_risk_summary(tape, now)
    assert malformed["mark_data_quality"]["status"] == "unavailable"
    assert malformed["mark_data_quality"]["missing_timestamp_symbols"] == ["TEST"]


def test_trial_review_exposes_shadow_daily_discovery(tmp_path):
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    session = date(2026, 12, 4)
    index = [(session - timedelta(days=29) + timedelta(days=offset)).isoformat() for offset in range(30)]
    frame = pd.DataFrame(
        {"Close": [100.0] * 29 + [121.0], "Volume": [250_000] * 30},
        index=index,
    )
    desk.discovery.symbols = ["TEST.NS"]
    desk.discovery._fetch = lambda symbol, period, interval: frame

    class Calendar:
        def is_trading_day(self, day):
            return day.weekday() < 5

    review = desk.run_discovery(datetime(2026, 12, 7, 8, 0, tzinfo=IST), calendar=Calendar())

    assert review["status"] == "scanned"
    assert review["setups"][0]["symbol"] == "TEST"
    assert review["setups"][0]["setup_tags"] == ["breakout_20d"]
    assert desk.review()["discovery"]["last_session_date"] == session.isoformat()


def test_stale_quotes_and_closed_sessions_do_not_trade(tmp_path):
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    desk.set_enabled(True)
    now = datetime(2026, 12, 7, 11, 0, tzinfo=IST)
    broker = Quotes()
    broker.quote("TEST", now - timedelta(minutes=10), 100)
    desk.scan(broker, now, [(now - timedelta(hours=1), now + timedelta(hours=1))])
    assert desk.status == "no_fresh_quotes"
    desk.scan(broker, now, [])
    assert desk.status == "market_closed"
    assert desk.positions == []
    assert desk.cash == 50_000


def test_trial_engine_fills_use_shared_slippage_and_fees(tmp_path):
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    desk.set_risk_config({"fee_bps": 10.0, "slippage_bps": 5.0})
    now = datetime.now(IST)
    broker = Quotes()
    broker.quote("TEST", now, 100.0)

    position = desk.execute_buy(
        "TEST", 10, 90.0, 120.0, entry_price=100.0,
        engine=broker, entry_time=now.isoformat(),
    )
    assert position["entry_price"] == pytest.approx(100.05)
    assert position["entry_fee"] == pytest.approx(1.0005)

    later = now + timedelta(seconds=1)
    broker.quote("TEST", later, 110.0)
    closed = desk.close_position(
        position["id"], exit_price=1.0, engine=broker, reason="TARGET_HIT",
        exit_time=later.isoformat(),
    )
    assert closed["exit_price"] == pytest.approx(109.945)
    assert closed["exit_fee"] == pytest.approx(1.09945)


def test_session_exit_does_not_use_none_or_stale_tape(tmp_path):
    path = tmp_path / "trial.json"
    desk = paper_trial.PaperTrialDesk(path)
    start = datetime.now(IST) - timedelta(minutes=5)
    end = start + timedelta(hours=1)
    position = desk.execute_buy(
        "TEST", 1, 90.0, 120.0, entry_price=100.0,
        metadata={"session_day": (start.date() - timedelta(days=1)).isoformat()},
    )
    desk.tape = paper_trial.SessionTape(start - timedelta(days=1), end)
    broker = Quotes()
    broker.quote("TEST", start, 110.0)

    desk.scan(broker, start, [(start, end)])

    assert position["status"] == "CLOSED"
    assert position["exit_price"] == pytest.approx(109.945)


def test_session_exit_defers_without_current_validated_quote(tmp_path):
    path = tmp_path / "trial.json"
    desk = paper_trial.PaperTrialDesk(path)
    start = datetime.now(IST) - timedelta(minutes=5)
    end = start + timedelta(hours=1)
    position = desk.execute_buy(
        "TEST", 1, 90.0, 120.0, entry_price=100.0,
        metadata={"session_day": (start.date() - timedelta(days=1)).isoformat()},
    )
    desk.tape = paper_trial.SessionTape(start - timedelta(days=1), end)
    stale = Quotes()
    stale.quote("TEST", start - timedelta(minutes=5), 110.0)

    desk.scan(stale, start, [(start, end)])

    assert position["status"] == "OPEN"


def test_trial_entry_and_paper_auto_buy_share_sizing_inputs(tmp_path, monkeypatch):
    import asyncio
    from core.intraday.paper_trading import PaperTradingDesk
    from core.execution_policy import calculate_execution_size

    now = datetime.now(IST)
    broker = Quotes()
    broker.quote("TEST", now, 100.0)
    risk = {
        "risk_per_trade_pct": 1.0,
        "max_exposure_per_instrument_pct": 15.0,
        "max_capital_utilization_pct": 80.0,
        "fee_bps": 5.0,
        "slippage_bps": 5.0,
    }
    expected = calculate_execution_size(50_000.0, 50_000.0, 100.0, 90.0, risk)["quantity"]

    paper = PaperTradingDesk(50_000.0, str(tmp_path / "paper.json"))
    paper.risk_config = risk
    paper_result = asyncio.run(paper._execute_auto_buy(
        "TEST", {"stop_loss": 90.0, "target": 110.0}, {}, broker.get_latest_quotes(), broker,
    ))

    trial = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    trial.risk_config = risk
    trial.auto_trade_enabled = True
    trial.strategy_mode = lambda _strategy: "live"
    trial.tape = paper_trial.SessionTape(now - timedelta(minutes=5), now + timedelta(hours=1))
    trial.tape.quotes = paper_trial._fresh_quotes(broker.get_latest_quotes(), now, now - timedelta(minutes=5))
    trial.tape.get_5m_candles = lambda _symbol: [{
        "timestamp": (now - timedelta(minutes=1)).isoformat(),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000,
    }] * 20
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: {
        "stop_loss": 90.0, "target_1": 110.0,
    })
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)
    trial._scan_entries(trial.tape, now)

    assert paper_result["qty"] == expected
    assert trial.candidates[0]["proposed_quantity"] == expected


@pytest.mark.parametrize(
    "breach",
    [
        "max_capital_utilization_exceeded",
        "instrument_exposure_exceeded:TEST",
        "max_total_drawdown_exceeded",
    ],
)
def test_portfolio_breach_blocks_new_automated_entry(tmp_path, monkeypatch, breach):
    now = datetime.now(IST)
    broker = Quotes()
    broker.quote("TEST", now, 100.0)
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    desk.auto_trade_enabled = True
    desk.strategy_mode = lambda _strategy: "live"
    desk.tape = paper_trial.SessionTape(now - timedelta(minutes=5), now + timedelta(hours=1))
    desk.tape.quotes = paper_trial._fresh_quotes(
        broker.get_latest_quotes(), now, now - timedelta(minutes=5)
    )
    desk.tape.get_5m_candles = lambda _symbol: [{
        "timestamp": (now - timedelta(minutes=1)).isoformat(),
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000,
    }] * 20
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: {
        "stop_loss": 90.0, "target_1": 110.0,
    })
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        paper_trial,
        "compute_portfolio_risk_summary",
        lambda **kwargs: {"limit_breaches": [breach]},
    )

    desk._scan_entries(desk.tape, now)

    assert desk.positions == []
    assert desk.candidates[0]["rejection_reason"] == f"portfolio_limits:{breach}"


def test_portfolio_breach_does_not_block_existing_session_exit(tmp_path, monkeypatch):
    now = datetime.now(IST)
    start = now - timedelta(hours=1)
    end = now + timedelta(minutes=4)
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    position = desk.execute_buy(
        "TEST", 1, 90.0, 120.0, entry_price=100.0,
        metadata={"session_day": (now.date() - timedelta(days=1)).isoformat()},
    )
    desk.set_enabled(True)
    broker = Quotes()
    broker.quote("TEST", now, 110.0)
    monkeypatch.setattr(
        paper_trial,
        "compute_portfolio_risk_summary",
        lambda **kwargs: {"limit_breaches": ["max_total_drawdown_exceeded"]},
    )

    desk.scan(broker, now, [(start, end)])

    assert position["status"] == "CLOSED"


def test_explicit_slippage_bps_overrides_rate_in_trial_paths(tmp_path):
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    desk.set_risk_config({"slippage_rate": 0.1, "slippage_bps": 5.0})
    assert desk._execution_config()["slippage_bps"] == pytest.approx(5.0)
    assert paper_trial.calculate_fill_price(
        100.0, "BUY", desk._execution_config()["slippage_bps"]
    ) == pytest.approx(100.05)


def test_transaction_costs_are_not_reapplied_to_already_slipped_fills():
    raw = paper_trial.calculate_transaction_costs(100.0, 110.0, 10, 10.0, 5.0)
    once = (raw["entry_fill_price"] + raw["exit_fill_price"]) * 10 * 10.0 / 10_000
    assert raw["fee"] == pytest.approx(once)


def test_new_rules_default_to_shadow_and_baselines_are_live(tmp_path):
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    modes = {row["key"]: row["mode"] for row in desk.review()["strategies"]}

    assert modes["orb"] == "shadow"
    assert modes["confluence"] == "shadow"
    assert modes["breakout_20d"] == "shadow"
    assert modes["reclaim_ma20"] == "shadow"
    assert modes["bull_flag"] == "shadow"
    assert modes["oversold_bounce"] == "shadow"


def test_strategy_modes_persist_and_reject_bad_values(tmp_path, approve_trial):
    path = tmp_path / "trial.json"
    desk = paper_trial.PaperTrialDesk(path)
    approve_trial(desk, "breakout_20d")
    approve_trial(desk, "bull_flag")
    desk.set_strategy_modes({"breakout_20d": "live", "bull_flag": "live"})

    restored = paper_trial.PaperTrialDesk(path)
    assert restored.strategy_mode("breakout_20d") == "live"
    assert restored.strategy_mode("bull_flag") == "live"
    assert restored.strategy_mode("reclaim_ma20") == "shadow"

    with pytest.raises(ValueError, match="unknown strategies"):
        desk.set_strategy_modes({"nope": "live"})
    with pytest.raises(ValueError, match="mode must be one of"):
        desk.set_strategy_modes({"breakout_20d": "turbo"})
    assert desk.strategy_mode("breakout_20d") == "live"


def test_restart_restores_opening_range_from_completed_candles(tmp_path):
    from core.trader_core import Candle

    path = tmp_path / "trial.json"
    paper_trial.PaperTrialDesk(path).set_enabled(True)
    desk = paper_trial.PaperTrialDesk(path)
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    now = start + timedelta(minutes=17)
    broker = Quotes()
    broker.quote("TEST", now, 103)
    desk.scan(broker, now, [(start, start + timedelta(hours=6))])

    assert desk.tape.get_opening_range("TEST") == {}
    assert desk.tape.has_candle_gap("TEST", now)
    candles = [
        Candle(start + timedelta(minutes=5 * index), 100, 102 + index, 99, 101, 1_000)
        for index in range(4)
    ]
    desk.tape.restore_bars("TEST", reversed(candles), now)

    assert desk.tape.get_opening_range("TEST") == {"locked": True, "high": 104, "low": 99}
    assert len(desk.tape.get_5m_candles("TEST")) == 3
    assert not desk.tape.has_candle_gap("TEST", now)


def test_missed_close_reconciles_from_last_mark_after_restart(tmp_path):
    path = tmp_path / "trial.json"
    desk = paper_trial.PaperTrialDesk(path)
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    desk.execute_buy("TEST", 5, 95, 110, entry_price=100, entry_time=start.isoformat())
    broker = Quotes()
    mark_time = end - timedelta(minutes=7)
    broker.quote("TEST", mark_time, 102)
    desk.scan(broker, mark_time, [(start, end)])
    desk.scan(broker, end - timedelta(minutes=1), [(start, end)])
    assert desk.positions[0]["status"] == "OPEN"

    desk = paper_trial.PaperTrialDesk(path)
    broker.quote("TEST", end, 102)
    desk.scan(broker, end, [(start, end)])
    desk.scan(broker, end + timedelta(minutes=1), [(start, end)])
    assert desk.positions[0]["exit_reason"] == "SESSION_EXIT_LAST_MARK"
    # The fresh, validated 102 quote is used after restart, with 5 bps sell slippage.
    assert desk.positions[0]["exit_price"] == pytest.approx(101.949)
    assert desk.cash == pytest.approx(50_000 - 5 * 100 + 5 * 101.949)
    assert desk.review_history.review("2026-12-07")["totals"]["exits"] == 1
