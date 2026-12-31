from datetime import datetime, timedelta

import pytest

from core.intraday import paper_trial
from core.intraday.confirmations import (
    BullFlagConfirmation,
    Breakout20dConfirmation,
    OversoldBounceConfirmation,
    ReclaimMa20Confirmation,
    confirm,
    eligible_adapters,
    is_watch_only,
)
from core.trader_core.calendar import IST


def record(tags, **levels):
    return {
        "symbol": "TEST.NS",
        "session_date": "2026-12-04",
        "setup_tags": tags,
        "reference_levels": levels,
    }


def bar(close, low=None, when="2026-12-07T09:20:00+05:30"):
    low = close - 1 if low is None else low
    return {
        "timestamp": when, "open": close - 0.5, "high": close + 0.5,
        "low": low, "close": close, "volume": 50_000,
    }


def test_breakout_confirmation_emits_level_stop_target_and_evidence():
    signal = Breakout20dConfirmation().confirm(record(["breakout_20d"], high20=100.0), bar(101.0, low=99.0))

    assert signal["symbol"] == "TEST"
    assert signal["strategy"] == "breakout_20d"
    assert signal["strategy_version"] == "breakout_20d:intraday-confirm-v1"
    assert signal["source"] == "20-session breakout"
    assert signal["bar_time"] == "2026-12-07T09:20:00+05:30"
    assert signal["entry_price"] == 101.0
    assert signal["stop_loss"] == 100.0
    assert signal["target_1"] == 103.0
    assert signal["level"] == 100.0
    assert signal["evidence"]["daily_session"] == "2026-12-04"
    assert signal["evidence"]["daily_tags"] == ["breakout_20d"]
    assert signal["evidence"]["bar"]["close"] == 101.0
    assert signal["evidence"]["conditions"]["close_above_level"] is True


def test_reclaim_and_bounce_use_their_own_levels():
    reclaim = ReclaimMa20Confirmation().confirm(record(["reclaim_ma20"], ma20=250.0), bar(251.0, low=249.0))
    assert reclaim["level"] == 250.0
    assert reclaim["stop_loss"] == 250.0

    bounce = OversoldBounceConfirmation().confirm(record(["oversold_bounce"], close=80.0), bar(81.0, low=80.5))
    assert bounce["level"] == 80.0
    assert bounce["stop_loss"] == 80.5


def test_bull_flag_stop_uses_the_flag_low():
    signal = BullFlagConfirmation().confirm(
        record(["bull_flag"], consolidation_high=100.0, consolidation_low=98.0),
        bar(101.0, low=99.5),
    )
    assert signal["level"] == 100.0
    assert signal["stop_loss"] == 98.0
    assert signal["target_1"] == 107.0


@pytest.mark.parametrize("adapter, tag, levels", [
    (Breakout20dConfirmation(), "breakout_20d", {"high20": 100.0}),
    (ReclaimMa20Confirmation(), "reclaim_ma20", {"ma20": 100.0}),
    (BullFlagConfirmation(), "bull_flag", {"consolidation_high": 100.0, "consolidation_low": 98.0}),
    (OversoldBounceConfirmation(), "oversold_bounce", {"close": 100.0}),
])
def test_close_at_or_below_level_is_rejected(adapter, tag, levels):
    assert adapter.confirm(record([tag], **levels), bar(100.0, low=99.0)) is None


def test_missing_or_invalid_level_does_not_confirm():
    assert Breakout20dConfirmation().confirm(record(["breakout_20d"]), bar(101.0)) is None
    assert Breakout20dConfirmation().confirm(record(["breakout_20d"], high20=101.0), bar(101.0)) is None
    assert Breakout20dConfirmation().confirm(record(["breakout_20d"], high20=100.0), bar(101.0, low=101.0)) is None


def test_eligibility_and_watch_only_classification():
    assert [adapter.tag for adapter in eligible_adapters(record(["breakout_20d", "bull_flag"]))] == [
        "breakout_20d", "bull_flag",
    ]
    assert is_watch_only(record(["oversold"])) is True
    assert is_watch_only(record(["oversold", "oversold_bounce"])) is False
    assert confirm(record(["oversold"], close=100.0), bar(101.0)) == []


class Quotes:
    def __init__(self):
        self.quotes = {}

    def get_latest_quotes(self):
        return self.quotes

    def quote(self, symbol, now, price, volume=1_000):
        self.quotes[symbol] = {
            "last_price": price, "bid": price - 0.5, "ask": price + 0.5,
            "volume": volume, "last_trade_time": now.isoformat(),
        }


def discovery_record(tags, **levels):
    return {
        "symbol": "TEST", "session_date": "2026-12-04", "setup_tags": tags,
        "reference_levels": levels, "status": "setup", "reason": None,
    }


def test_trial_fills_a_daily_setup_only_after_intraday_confirmation(tmp_path, monkeypatch, approve_trial):
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: None)
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)

    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    desk.discovery.state["runs"] = {"2026-12-04": {
        "session_date": "2026-12-04", "complete": True, "counts": {}, "completed_at": "2026-12-07T08:00:00+05:30",
        "candidates": {"TEST": discovery_record(["breakout_20d"], high20=100.0)},
    }}
    desk.set_enabled(True)
    approve_trial(desk, "breakout_20d")
    desk.set_strategy_modes({"breakout_20d": "live"})
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    broker = Quotes()

    broker.quote("TEST.NS", start + timedelta(seconds=5), 100.2, 1_000)
    desk.scan(broker, start + timedelta(seconds=5), [(start, end)])
    broker.quote("TEST.NS", start + timedelta(seconds=20), 100.5, 1_200)
    desk.scan(broker, start + timedelta(seconds=20), [(start, end)])
    assert desk.positions == []
    assert desk.candidates == []

    when = start + timedelta(minutes=5, seconds=5)
    broker.quote("TEST.NS", when, 101.5, 2_000)
    desk.scan(broker, when, [(start, end)])

    assert len(desk.positions) == 1
    position = desk.positions[0]
    assert position["signal_source"] == "20-session breakout"
    assert position["signal_bar"] == "2026-12-07T09:15:00+05:30"
    assert position["strategy_version"] == "breakout_20d:intraday-confirm-v1"
    assert position["stop_loss"] == 100.2
    assert position["target"] == 104.1
    assert position["strategy"] == "breakout_20d"
    assert position["proposed_quantity"] == 73
    assert position["approved_quantity"] == 73
    assert position["signal_evidence"]["daily_session"] == "2026-12-04"
    assert desk.last_confirmation_bar == {"TEST:breakout_20d": "2026-12-07T09:15:00+05:30"}

    # The same completed bar is not evaluated twice.
    desk.scan(broker, when + timedelta(seconds=15), [(start, end)])
    assert len([c for c in desk.candidates if c["source"] == "20-session breakout"]) == 0


def test_overlapping_tags_fill_once_and_record_the_overlap(tmp_path, monkeypatch, approve_trial):
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: None)
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)

    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    desk.discovery.state["runs"] = {"2026-12-04": {
        "session_date": "2026-12-04", "complete": True, "counts": {}, "completed_at": "2026-12-07T08:00:00+05:30",
        "candidates": {"TEST": discovery_record(
            ["breakout_20d", "reclaim_ma20"], high20=100.0, ma20=99.5,
        )},
    }}
    desk.set_enabled(True)
    approve_trial(desk, "breakout_20d")
    approve_trial(desk, "reclaim_ma20")
    desk.set_strategy_modes({"breakout_20d": "live", "reclaim_ma20": "live"})
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    broker = Quotes()
    broker.quote("TEST.NS", start + timedelta(seconds=5), 100.2)
    desk.scan(broker, start + timedelta(seconds=5), [(start, end)])
    broker.quote("TEST.NS", start + timedelta(seconds=20), 100.5, 1_200)
    desk.scan(broker, start + timedelta(seconds=20), [(start, end)])
    when = start + timedelta(minutes=5, seconds=5)
    broker.quote("TEST.NS", when, 101.0, 2_000)
    desk.scan(broker, when, [(start, end)])

    assert len(desk.positions) == 1
    assert desk.positions[0]["signal_source"] == "20-session breakout"
    assert any(candidate["result"] == "Already traded or open this session"
               for candidate in desk.candidates)
    assert any(candidate["rejection_reason"] == "duplicate_symbol"
               for candidate in desk.candidates)


def test_restart_does_not_duplicate_a_confirmed_fill(tmp_path, monkeypatch, approve_trial):
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: None)
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)

    path = tmp_path / "trial.json"
    desk = paper_trial.PaperTrialDesk(path)
    desk.discovery.state["runs"] = {"2026-12-04": {
        "session_date": "2026-12-04", "complete": True, "counts": {}, "completed_at": "2026-12-07T08:00:00+05:30",
        "candidates": {"TEST": discovery_record(["breakout_20d"], high20=100.0)},
    }}
    desk.discovery._save()
    desk.set_enabled(True)
    approve_trial(desk, "breakout_20d")
    desk.set_strategy_modes({"breakout_20d": "live"})
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    broker = Quotes()
    broker.quote("TEST.NS", start + timedelta(seconds=5), 100.2)
    desk.scan(broker, start + timedelta(seconds=5), [(start, end)])
    broker.quote("TEST.NS", start + timedelta(seconds=20), 100.5, 1_200)
    desk.scan(broker, start + timedelta(seconds=20), [(start, end)])
    when = start + timedelta(minutes=5, seconds=5)
    broker.quote("TEST.NS", when, 101.0, 2_000)
    desk.scan(broker, when, [(start, end)])
    assert len(desk.positions) == 1

    restarted = paper_trial.PaperTrialDesk(path)
    assert restarted.auto_trade_enabled is True
    assert len(restarted.positions) == 1
    assert restarted.last_confirmation_bar == {"TEST:breakout_20d": "2026-12-07T09:15:00+05:30"}
    restarted.scan(broker, when + timedelta(seconds=20), [(start, end)])
    assert len(restarted.positions) == 1


def test_oversold_only_candidate_stays_on_the_watchlist(tmp_path, monkeypatch):
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: None)
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)

    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    desk.discovery.state["runs"] = {"2026-12-04": {
        "session_date": "2026-12-04", "complete": True, "counts": {}, "completed_at": "2026-12-07T08:00:00+05:30",
        "candidates": {"TEST": discovery_record(["oversold"], close=100.0)},
    }}
    desk.set_enabled(True)
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    broker = Quotes()
    broker.quote("TEST.NS", start + timedelta(seconds=5), 100.0)
    desk.scan(broker, start + timedelta(seconds=5), [(start, end)])
    broker.quote("TEST.NS", start + timedelta(minutes=5, seconds=5), 105.0, 2_000)
    desk.scan(broker, start + timedelta(minutes=5, seconds=5), [(start, end)])

    assert desk.positions == []
    watchlist = [candidate for candidate in desk.candidates if candidate["source"] == "Oversold watchlist"]
    assert watchlist and watchlist[0]["rejection_reason"] == "watchlist_only"
    assert watchlist[0]["proposed_quantity"] == 0
    assert watchlist[0]["approved_quantity"] == 0


def _seed_breakout(desk, tags=("breakout_20d",), **levels):
    desk.discovery.state["runs"] = {"2026-12-04": {
        "session_date": "2026-12-04", "complete": True, "counts": {},
        "completed_at": "2026-12-07T08:00:00+05:30",
        "candidates": {"TEST": discovery_record(list(tags), **levels)},
    }}


def _confirmed_bar(desk, broker, start, end):
    broker.quote("TEST.NS", start + timedelta(seconds=5), 100.2, 1_000)
    desk.scan(broker, start + timedelta(seconds=5), [(start, end)])
    broker.quote("TEST.NS", start + timedelta(seconds=20), 100.5, 1_200)
    desk.scan(broker, start + timedelta(seconds=20), [(start, end)])
    when = start + timedelta(minutes=5, seconds=5)
    broker.quote("TEST.NS", when, 101.5, 2_000)
    desk.scan(broker, when, [(start, end)])
    return when


def test_shadow_confirmation_is_recorded_without_filling(tmp_path, monkeypatch):
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: None)
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)

    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    _seed_breakout(desk, high20=100.0)
    desk.set_enabled(True)
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    _confirmed_bar(desk, Quotes(), start, end)

    assert desk.positions == []
    candidate = next(row for row in desk.candidates if row["strategy"] == "breakout_20d")
    assert candidate["mode"] == "shadow"
    assert candidate["proposed_quantity"] == 73
    assert candidate["approved_quantity"] == 0
    assert candidate["rejection_reason"] == "shadow_mode"
    assert candidate["signal_bar"] == "2026-12-07T09:15:00+05:30"
    assert candidate["stop_loss"] == 100.2
    assert candidate["target"] == 104.1


def test_shadow_candidate_does_not_block_a_live_strategy(tmp_path, monkeypatch, approve_trial):
    monkeypatch.setattr(paper_trial.ORBScanner, "scan", lambda self, symbol, engine: None)
    monkeypatch.setattr(paper_trial.ConfluenceSignalEngine, "evaluate", lambda *args, **kwargs: None)

    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    _seed_breakout(desk, tags=("breakout_20d", "reclaim_ma20"), high20=100.0, ma20=99.5)
    desk.set_enabled(True)
    approve_trial(desk, "reclaim_ma20")
    desk.set_strategy_modes({"breakout_20d": "shadow", "reclaim_ma20": "live"})
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)
    end = start + timedelta(hours=6, minutes=15)
    _confirmed_bar(desk, Quotes(), start, end)

    assert len(desk.positions) == 1
    position = desk.positions[0]
    assert position["strategy"] == "reclaim_ma20"
    assert position["proposed_quantity"] == 73
    assert position["approved_quantity"] == 73
    rows = {row["strategy"]: row for row in desk.candidates}
    assert rows["breakout_20d"]["rejection_reason"] == "shadow_mode"
    assert rows["breakout_20d"]["approved_quantity"] == 0
    assert rows["reclaim_ma20"]["approved_quantity"] == 73


def test_stale_discovery_run_cannot_generate_a_paper_entry(tmp_path, monkeypatch, approve_trial):
    monkeypatch.setattr(paper_trial, "preceding_session", lambda day: day - timedelta(days=3))
    desk = paper_trial.PaperTrialDesk(tmp_path / "trial.json")
    stale = discovery_record(["breakout_20d"], high20=100.0)
    stale["session_date"] = "2026-12-03"
    desk.discovery.state["runs"] = {"2026-12-03": {"candidates": {"TEST": stale}}}
    desk.set_enabled(True)
    approve_trial(desk, "breakout_20d")
    desk.set_strategy_modes({"breakout_20d": "live"})
    start = datetime(2026, 12, 7, 9, 15, tzinfo=IST)

    _confirmed_bar(desk, Quotes(), start, start + timedelta(hours=6))

    assert desk.discovery_session == "2026-12-04"
    assert desk.positions == []
    assert desk.candidates == []
