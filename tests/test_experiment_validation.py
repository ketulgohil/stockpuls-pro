import asyncio
from datetime import date, datetime, timedelta

import pytest

from api.experiment import get_performance
from core.experiment.engine import ExperimentEngine
from core.experiment.costs import CostModel
from core.experiment.ledger import ExperimentLedger, LedgerError
from core.experiment.review import compare_notes
from core.experiment.state import ExperimentStore
from core.experiment.market import benchmark
from core.trader_core.calendar import IST


def test_validation_block_survives_control_changes(tmp_path):
    db = ExperimentLedger(str(tmp_path / "validation.db"))
    engine = ExperimentEngine(db, ["TCS"], mode="validation")
    db.set_control("pause_entries", False, "test", "cannot bypass validation")
    assert "validation" in engine._entry_block_reason(db.get_account(), "2026-12-18")
    db.record_coverage("2026-12-18", "09:15", {}, {"TCS": "id"})
    assert db.coverage("2026-12-18") == {"09:15": 0}
    db.record_coverage("2026-12-18", "09:15", {"TCS": 3}, {"TCS": "id"})
    assert db.coverage("2026-12-18") == {"09:15": 1}
    db.close()


def test_intraday_benchmark_excludes_overnight_and_requires_full_coverage(tmp_path, monkeypatch):
    path = str(tmp_path / "index.db")
    monkeypatch.setenv("EXPERIMENT_DB_PATH", path)
    db = ExperimentLedger(path)
    db.ensure_account("exp-v1")
    for day in ("2026-12-17", "2026-12-18"):
        db.snapshot_equity(session_date=day)
    db.record_benchmark("2026-12-17", 100, 110)
    assert get_performance()["data"]["benchmark"]["nifty50_return_pct"] is None
    db.record_benchmark("2026-12-18", 200, 180)
    assert get_performance()["data"]["benchmark"]["nifty50_return_pct"] == -1
    assert get_performance(from_date="2026-12-18")["data"]["benchmark"]["nifty50_return_pct"] == -10
    db.close()


def test_missing_index_bar_rejected():
    start = datetime(2026, 12, 18, 9, 15, tzinfo=IST)
    bars = [dict(timestamp=(start + timedelta(minutes=i*5)).isoformat(), open=100, close=101)
            for i in range(75)]

    class IndexClient:
        async def get_candles(self, symbol, **kwargs):
            assert symbol == "^NSEI"
            return bars

    assert asyncio.run(benchmark(IndexClient(), start.date())) == (100, 101)
    bars.pop(33)
    with pytest.raises(ValueError, match="Incomplete"):
        asyncio.run(benchmark(IndexClient(), date(2026, 12, 18)))


def test_account_fee_estimates_and_partial_order_cap(tmp_path):
    model = CostModel()
    day = date(2026, 12, 19)
    # Read-only brokerage endpoint, product I, price 2500, retrieved Dec 19.
    for side, small, large in [("BUY", 3.88, 30.34), ("SELL", 4.98, 52.34)]:
        assert model.total(side, 2500, 2, day) == small
        assert model.total(side, 2500, 40, day) == large
        first = model.incremental(side, 2500, 20, day)
        second = model.incremental(side, 2500, 20, day, 20, 2500)
        assert first.brokerage == 20 and second.brokerage == 0
        assert first.total + second.total == pytest.approx(large)
    path = tmp_path / "fees.csv"
    path.write_text("date,side,quantity,price,brokerage,exchange,sebi,gst,stt,stamp_duty,total\n"
                    "2026-12-18,BUY,40,2500,20,3.07,0.10,4.17,0,3,30.34\n"
                    "2026-12-18,SELL,40,2500,20,3.07,0.10,4.17,25,0,52.34\n")
    assert compare_notes(path)["matched"]
    path.write_text(path.read_text().replace("52.34", "52.35"))
    assert compare_notes(path)["differences"][0]["field"] == "total"


def test_strategy_cannot_silently_change_after_restart(tmp_path):
    db = ExperimentLedger(str(tmp_path / "freeze.db"))
    ExperimentEngine(db, ["TCS"])
    original = db.get_parameters()
    with pytest.raises(LedgerError, match="new version"):
        ExperimentEngine(db, ["TCS"], slippage_bps=10)
    assert db.get_parameters() == original
    db.close()


def test_review_keeps_failed_days_and_deduplicates_restarts(tmp_path):
    path = str(tmp_path / "coverage.db")
    db = ExperimentLedger(path)
    db.ensure_account("exp-v1", mode="validation")
    store = ExperimentStore(path)
    assert db.review()["sessions"] == 0
    day = "2026-12-18"
    db.record_coverage(day, "09:15", {"TCS": 1}, {"TCS": "key"})
    for _ in range(2):
        store.record_reconciliation(dict(session_date=day, ok=True, checked_bars=1))
    result = db.review()
    assert result["sessions"] == 1 and result["clean_sessions"] == 0
    assert result["recent"][0]["depth"] == 1
    assert set(result["recent"][0]["issues"]) == {
        "full_depth", "all_scans", "heartbeat", "reconciled", "benchmark"
    }
    store.close()
    db.close()
