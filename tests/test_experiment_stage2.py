"""Exercise the real indicators and execution path with frozen market events."""
from datetime import date, datetime, timedelta

import pytest

from core.experiment.bars import BarAggregator
from core.experiment.costs import CostModel
from core.experiment.demo import build_fixture_series, build_demo_days
from core.experiment.engine import ExperimentEngine
from core.experiment.execution import size_position
from core.experiment.ledger import ExperimentLedger
from core.experiment.replay import ReplayDay, bar_quote_event, run_replay
from core.experiment.strategy import evaluate_entry
from core.trader_core.calendar import IST


AT = datetime(2026, 12, 16, 10, 40, tzinfo=IST)
DAY = AT.date()


def quote(engine, seconds, bid=2400, depth=500, *, delay=0):
    at = AT + timedelta(seconds=seconds)
    data = bar_quote_event({"TCS": (bid, bid + .05, depth, depth)}, at)
    return engine.on_quotes(data["quotes"], now=at + timedelta(seconds=delay))


def history(symbol="TCS", price=2400, count=17):
    fixture = build_fixture_series(price)
    return fixture["history"] + fixture["session_bars"][DAY.isoformat()][:count]


@pytest.fixture
def desk(tmp_path):
    ledger = ExperimentLedger(str(tmp_path / "desk.db"))
    alerts = []
    engine = ExperimentEngine(ledger, ["TCS"], clock=lambda: AT, alert_sink=alerts.append)
    engine.start_session(DAY)
    bars = BarAggregator(max_bars=500)
    bars.load_history("TCS", history())
    quote(engine, 0)
    engine.on_cycle(AT - timedelta(milliseconds=1), bars)
    assert not ledger.list_decisions()
    engine.on_cycle(AT, bars)
    engine.on_cycle(AT, bars)
    assert len(ledger.open_orders()) == len(ledger.list_decisions()) == 1
    yield engine, alerts
    ledger.close()


def test_two_momentum_votes_suffice():
    agg = BarAggregator(max_bars=500)
    agg.load_history("TCS", history(count=75))
    bars = agg.completed_bars("TCS")
    votes = {"rsi_50_to_70", "macd_hist_positive_rising", "stoch_k_above_d_below_80"}
    for end in range(304, len(bars) + 1):
        signal = evaluate_entry("TCS", bars[:end])
        failed = {name for name, passed in signal.checks.items() if not passed}
        if len(failed) == 1 and failed <= votes and not signal.missing_inputs:
            assert signal.qualified and not signal.reasons
            assert signal.trigger_high == max(b.high for b in bars[end-4:end-1])
            return
    pytest.fail("fixture must exercise two passing momentum votes")


def test_simultaneous_ranking_and_replay(tmp_path):
    symbols, days = build_demo_days(sessions=[DAY])
    days[0].events = [e for e in days[0].events if e["at"] <= AT + timedelta(seconds=1)]
    days.append(ReplayDay(date(2026, 12, 25), events=days[0].events))
    a, b = [run_replay(str(tmp_path / f"{i}.db"), order, days, max_positions=1)
            for i, order in enumerate([symbols, symbols[::-1]])]
    assert a.days[-1]["skipped_reason"]
    assert a.decisions == b.decisions and a.fills == b.fills and a.orders == b.orders
    assert [f["symbol"] for f in a.fills] == ["HINDUNILVR"]
    assert any("spread" in d["reason"] for d in a.decisions if d["symbol"] == "SBIN")
    assert any("max open" in d["reason"] for d in a.decisions)
    assert a.days[0]["unresolved"] and a.orders[0]["reason"] == "TIME_EXIT"


def test_sizing_costs_and_caps():
    model = CostModel()
    buy, sell = [model.charges(side, 1000, 150, DAY) for side in ("BUY", "SELL")]
    assert buy.stamp_duty == 4.5 and sell.stamp_duty == buy.stt == 0
    assert sell.stt == 37.5 and buy.brokerage == sell.brokerage == 20
    assert buy.version != model.schedule_for(date(2023, 1, 1)).version
    sizing = size_position(start_equity=1e6, price=1000, atr=4.01,
                           prev_bar_volume=12345, trade_date=DAY, cost_model=model)
    assert sizing.risk_per_share == 6.05 and sizing.quantity == 123
    assert sizing.quantity * 6.05 < sizing.estimated_cost <= sizing.budget == 2500


def test_latency_depth_and_timeout(desk):
    engine, alerts = desk
    assert not quote(engine, .499)
    assert not quote(engine, 0, delay=.6)
    assert not quote(engine, .7, depth=0)
    fill, = quote(engine, 1, depth=3)
    assert fill.price == 2401.30 and fill.quantity == 3
    assert not quote(engine, 1, depth=3)
    engine.on_cycle(AT + timedelta(seconds=10))
    assert engine.ledger.list_orders()[0]["status"] == "EXPIRED"
    assert engine.ledger.get_account()["reserved_cash"] == pytest.approx(0)
    assert engine.ledger.list_positions("OPEN")[0]["quantity"] == 3
    assert any(a.kind == "entry_partial_cancelled" for a in alerts)


def test_adverse_ticks_and_cash_include_fees():
    args = dict(start_equity=1000, price=10, atr=.01, prev_bar_volume=10000, max_position_pct=.5,
                trade_date=DAY, cost_model=CostModel())
    sized = size_position(**args)
    # Stop distance and both slippage legs each consume a full five-paise tick.
    assert sized.quantity * .15 <= sized.estimated_cost <= 2.5
    next_qty = sized.quantity + 1
    assert next_qty * .15 + CostModel().round_trip(10.05, 9.95, next_qty, DAY) > 2.5
    assert size_position(**args, available_cash=10.05).quantity == 0


def test_partial_entry_rechecks_cumulative_risk(desk):
    engine, _ = desk
    first, = quote(engine, 1, depth=2)
    order, = engine.ledger.open_orders()
    distance = order["detail"]["risk_per_share"]
    # Tighten the test budget so another single share fits only in isolation.
    engine.risk_pct = (2 * (distance + 2.5) + 12) / 1e6
    assert not quote(engine, 2, depth=1)
    assert engine.ledger.list_positions("OPEN")[0]["quantity"] == first.quantity
    assert engine.ledger.list_orders()[0]["status"] == "CANCELLED"


def test_partial_stop_gap_and_recovery(desk):
    engine, alerts = desk
    ledger = engine.ledger
    qty = ledger.open_orders()[0]["quantity"] - 1
    quote(engine, 1, depth=qty)
    restarted = ExperimentEngine(ledger, ["TCS"], clock=lambda: AT, alert_sink=alerts.append)
    restarted.start_session(DAY)
    assert not quote(restarted, 1, depth=qty)
    assert not quote(restarted, 2, bid=2380)
    order, = ledger.open_orders()
    assert order["reason"] == "STOP_LOSS" and order["quantity"] == qty
    first, = quote(restarted, 3, bid=2370, depth=2)
    assert first.price == 2368.8
    assert ledger.open_orders()[0]["status"] == "PARTIAL"
    quote(restarted, 14, bid=2360)
    assert not ledger.open_orders()
    pos, = ledger.list_positions("CLOSED")
    assert pos["realized_pnl"] == pytest.approx(ledger.get_account()["cash"] - 1e6)
    assert {"orders_recovered", "exit_pending"} <= {a.kind for a in alerts}


def test_daily_and_peak_locks(desk):
    engine, alerts = desk
    quote(engine, 1)
    quote(engine, 2, bid=1000)
    account = engine.ledger.get_account()
    assert account["daily_lock_date"] == DAY.isoformat() and account["paused_entries"]
    assert len(engine.ledger.open_orders()) == 1
    assert {"risk_daily_loss_lock", "risk_drawdown_pause"} <= {a.kind for a in alerts}


def test_pause_and_flatten(desk):
    engine, _ = desk
    ledger = engine.ledger
    quote(engine, 1, depth=5)
    ledger.set_control("pause_entries", True, "ops", "feed degraded")
    assert not quote(engine, 2)
    assert not ledger.open_orders()
    ledger.set_control("flatten_locked", True, "ops", "end trial")
    assert not quote(engine, 3)
    assert quote(engine, 4)[0].quantity == 5
    assert not ledger.list_positions("OPEN")
    assert ledger.list_controls()[0]["reason"] == "end trial"
