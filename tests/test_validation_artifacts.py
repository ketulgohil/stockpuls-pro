"""Tests for SP-02 trustworthy validation evidence artifacts and approval gates."""

import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from core.strategy_lab import LabError, Store
from core.strategy_lab.indicators import create_indicator, create_version
from core.strategy_lab.strategies import (
    approve_strategy_version,
    create_strategy,
    create_strategy_version,
    get_validation_artifact,
    run_backtest,
)
from core.strategy_lab.validation import (
    analyze_bar_coverage,
    check_signal_leakage,
    check_split_separation,
    register_indicator_engine,
)
from core.intraday.paper_trial import PaperTrialDesk
from core.strategy_lab.eligibility import compute_config_hash


def _bars(start, count, step_minutes=60):
    return [
        {
            "time": (start + timedelta(minutes=step_minutes * i)).isoformat(),
            "open": 100.0,
            "high": 103.0 if i >= 2 else 101.0,
            "low": 99.0,
            "close": 101.0,
            "volume": 100.0,
        }
        for i in range(count)
    ]


def _setup_registered_strategy(tmp_path, engine_name="sp02_test_engine", signals_fn=None):
    store = Store(tmp_path / f"lab_{engine_name}")

    def _engine(bars, params):
        if signals_fn is not None:
            return signals_fn(bars, params)
        if not bars:
            return {"signals": []}
        return {
            "signals": [
                {
                    "bar_time": bars[0]["time"],
                    "confirmed_at": bars[0]["time"],
                    "direction": "bullish",
                    "signal_kind": "break",
                }
            ]
        }

    register_indicator_engine(engine_name, _engine)
    create_indicator(store, slug=engine_name, name=engine_name, fidelity="exact", status="verified")
    iv = create_version(
        store,
        engine_name,
        parameters={"period": 14},
        formula_spec={"engine": engine_name},
        fidelity="exact",
        status="verified",
        open_questions=[],
    )
    create_strategy(store, slug=f"strat_{engine_name}", name="SP02 Strat", symbol="BTCUSD", timeframe="1h")
    sv = create_strategy_version(store, f"strat_{engine_name}", indicator_version_id=iv["id"])
    return store, iv, sv


def test_python_s_import_validation_module():
    proc = subprocess.run(
        [sys.executable, "-S", "-c", "import core.strategy_lab.validation"],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_future_data_leakage_detected_and_rejected(tmp_path):
    start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    bars = _bars(start, 6)

    # confirmed_at before bar_time
    bad_before = check_signal_leakage(
        bars,
        [{"bar_time": bars[2]["time"], "confirmed_at": bars[1]["time"], "direction": "bullish", "signal_kind": "break"}],
    )
    assert bad_before["leakage_detected"] is True
    assert "confirmed_before_bar_time" in bad_before["reasons"]

    # confirmed_at after window end
    future_ts = (start + timedelta(hours=20)).isoformat()
    bad_after = check_signal_leakage(
        bars,
        [{"bar_time": bars[0]["time"], "confirmed_at": future_ts, "direction": "bullish", "signal_kind": "break"}],
    )
    assert bad_after["leakage_detected"] is True
    assert bad_after["future_signal_count"] == 1

    # End-to-end rejection during approval when engine emits leaked signal
    def _leaky_engine(b, _params):
        return {
            "signals": [
                {
                    "bar_time": b[2]["time"],
                    "confirmed_at": b[0]["time"],
                    "direction": "bullish",
                    "signal_kind": "break",
                }
            ]
        }

    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_leaky", signals_fn=_leaky_engine)
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    with pytest.raises(LabError, match="future_data_leakage"):
        approve_strategy_version(store, sv["id"], approved_by="ops")


def test_spoofed_supplied_signals_marked_fixture_and_rejected(tmp_path):
    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_spoof")
    start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    bars = _bars(start, 6)

    bt = run_backtest(
        store,
        sv["id"],
        "BTCUSD",
        "1h",
        bars,
        split="out_of_sample",
        indicator_signals=[{"confirmed_at": bars[0]["time"], "direction": "bullish", "signal_kind": "break"}],
        data_verified=True,
        data_source="verified_feed",
    )
    art = bt["config"]["validation_artifact"]
    assert art["run_kind"] == "external_fixture"
    assert art["signal_origin"] == "external_fixture"
    assert art["policy_outcome"]["approval_eligible"] is False

    with pytest.raises(LabError, match="external_fixture_not_eligible|spoofed_signals_not_eligible"):
        approve_strategy_version(store, sv["id"], approved_by="ops")


def test_zero_trades_and_unverified_data_rejected(tmp_path):
    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_notrades", signals_fn=lambda b, p: {"signals": []})
    start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    bars = _bars(start, 6)

    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    with pytest.raises(LabError, match="insufficient_sample"):
        approve_strategy_version(store, sv["id"], approved_by="ops")

    # Unverified data rejected even with trades
    store2, _iv2, sv2 = _setup_registered_strategy(tmp_path, engine_name="sp02_unverified")
    run_backtest(store2, sv2["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=False)
    with pytest.raises(LabError, match="external_fixture_not_eligible|unverified_data"):
        approve_strategy_version(store2, sv2["id"], approved_by="ops")


def test_same_range_and_overlapping_split_rejected(tmp_path):
    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_overlap")
    start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    bars = _bars(start, 6)

    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="in_sample", data_verified=True, data_source="verified_feed")
    run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    with pytest.raises(LabError, match="split_overlap"):
        approve_strategy_version(store, sv["id"], approved_by="ops")

    sep = check_split_separation(
        [(bars[0]["time"], bars[4]["time"])],
        (bars[3]["time"], bars[5]["time"]),
    )
    assert sep["disjoint"] is False
    assert sep["reason"] == "split_overlap"


def test_bad_coverage_rejected(tmp_path):
    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_coverage")
    start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    # Huge gaps: 0h, 1h, 10h, 20h -> coverage ratio far below 0.80
    gapped = [
        {"time": (start + timedelta(hours=h)).isoformat(), "open": 100.0, "high": 103.0, "low": 99.0, "close": 101.0, "volume": 100.0}
        for h in (0, 1, 10, 20)
    ]
    bt = run_backtest(store, sv["id"], "BTCUSD", "1h", gapped, split="out_of_sample", data_verified=True, data_source="verified_feed")
    assert bt["config"]["validation_artifact"]["coverage"]["sufficient"] is False
    with pytest.raises(LabError, match="insufficient_coverage"):
        approve_strategy_version(store, sv["id"], approved_by="ops")


def test_mismatched_version_hash_and_unknown_engine_rejected(tmp_path):
    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_hash")
    start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    bars = _bars(start, 6)

    bt = run_backtest(store, sv["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True, data_source="verified_feed")
    with sqlite3.connect(str(store.path)) as db:
        cfg = json.loads(db.execute("SELECT config FROM strategy_backtests WHERE id=?", (bt["id"],)).fetchone()[0])
        cfg["validation_artifact"]["version_config_hash"] = "f" * 64
        db.execute("UPDATE strategy_backtests SET config=? WHERE id=?", (json.dumps(cfg), bt["id"]))

    with pytest.raises(LabError, match="validation_version_mismatch"):
        approve_strategy_version(store, sv["id"], approved_by="ops")

    # Unknown indicator engine must NOT silently run AGP123R
    create_indicator(store, slug="custom_unknown", name="Unknown", fidelity="exact", status="verified")
    iv_u = create_version(
        store,
        "custom_unknown",
        parameters={},
        formula_spec={"engine": "does_not_exist"},
        fidelity="exact",
        status="verified",
        open_questions=[],
    )
    sv_u = create_strategy_version(store, f"strat_sp02_hash", indicator_version_id=iv_u["id"])
    with pytest.raises(LabError, match="unknown_indicator_engine"):
        run_backtest(store, sv_u["id"], "BTCUSD", "1h", bars, split="out_of_sample", data_verified=True)


def test_valid_disjoint_holdout_approves_and_reproduces_artifact(tmp_path):
    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_valid")
    is_start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    oos_start = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
    is_bars = _bars(is_start, 6)
    oos_bars = _bars(oos_start, 6)

    run_backtest(store, sv["id"], "BTCUSD", "1h", is_bars, split="in_sample", data_verified=True, data_source="verified_feed")
    oos_bt = run_backtest(store, sv["id"], "BTCUSD", "1h", oos_bars, split="out_of_sample", data_verified=True, data_source="verified_feed")

    art = oos_bt["config"]["validation_artifact"]
    assert art["run_kind"] == "verified_validation"
    assert art["signal_origin"] == "registered_engine"
    assert art["coverage"]["sufficient"] is True
    assert art["sample_sufficiency"]["sufficient"] is True
    assert art["leakage_check"]["leakage_detected"] is False
    assert art["policy_outcome"]["approval_eligible"] is True
    assert art["code_revision"]

    approved = approve_strategy_version(store, sv["id"], approved_by="ops")
    assert approved["status"] == "approved"

    stored_art = get_validation_artifact(store, sv["id"], backtest_id=oos_bt["id"])
    assert stored_art["validation_artifact"]["data_hash"] == art["data_hash"]
    assert stored_art["validation_artifact"]["version_config_hash"] == approved["config_hash"]


def test_unknown_timeframe_single_bar_and_zero_thresholds_rejected(tmp_path):
    from core.strategy_lab.validation import analyze_bar_coverage, build_validation_artifact

    start = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    bars = _bars(start, 4)

    unk = analyze_bar_coverage(bars, "7m")
    assert unk["sufficient"] is False
    assert unk["coverage_ratio"] == 0.0
    assert unk["reason"] == "unknown_timeframe"

    one = analyze_bar_coverage(bars[:1], "1h")
    assert one["sufficient"] is False
    assert one["reason"] == "insufficient_bars"

    with pytest.raises(LabError, match="invalid_input"):
        build_validation_artifact(
            version_id="v1",
            version_config_hash="a" * 64,
            bars=bars,
            timeframe="1h",
            split="out_of_sample",
            costs={"fee_bps": 5.0, "slippage_bps": 5.0},
            trade_count=0,
            signal_origin="registered_engine",
            indicator_engine="sp02_valid",
            indicator_signals=[],
            run_kind="verified_validation",
            data_source="verified_feed",
            data_verified=True,
            min_trades=0,
        )

    with pytest.raises(LabError, match="invalid_input"):
        build_validation_artifact(
            version_id="v1",
            version_config_hash="a" * 64,
            bars=bars,
            timeframe="1h",
            split="out_of_sample",
            costs={"fee_bps": 5.0, "slippage_bps": 5.0},
            trade_count=2,
            signal_origin="registered_engine",
            indicator_engine="sp02_valid",
            indicator_signals=[],
            run_kind="verified_validation",
            data_source="verified_feed",
            data_verified=True,
            min_coverage_ratio=0.01,
        )


def test_coverage_excludes_weekends_holidays_and_overnight_gaps():
    # Intraday 5m bars: Friday 15:15-15:25 then Monday 09:15-09:25 (weekend + overnight excluded)
    fri_bars = [
        {"time": f"2026-12-18T15:{m:02d}:00+05:30", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 100.0}
        for m in (15, 20, 25)
    ]
    mon_bars = [
        {"time": f"2026-12-21T09:{m:02d}:00+05:30", "open": 101.0, "high": 102.0, "low": 100.0, "close": 101.5, "volume": 100.0}
        for m in (15, 20, 25)
    ]
    cov_intraday = analyze_bar_coverage(fri_bars + mon_bars, "5m")
    assert cov_intraday["coverage_ratio"] == 1.0
    assert cov_intraday["gap_count"] == 0
    assert cov_intraday["sufficient"] is True

    # Daily bars spanning weekend + holiday (2026-12-25) -> 100% coverage, 0 gaps
    daily_dates = ["2026-12-24", "2026-12-28"]
    daily_bars = [
        {"time": f"{d}T15:30:00+05:30", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 100.0}
        for d in daily_dates
    ]
    cov_daily = analyze_bar_coverage(daily_bars, "1d", holidays={"2026-12-25"})
    assert cov_daily["expected_bars"] == 2
    assert cov_daily["gap_count"] == 0
    assert cov_daily["coverage_ratio"] == 1.0
    assert cov_daily["sufficient"] is True


def test_trusted_validation_endpoint_rejects_caller_supplied_bars():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import api.strategy_lab_strategies as strat_api

    app = FastAPI()
    app.include_router(strat_api.router)
    app.dependency_overrides[strat_api.verify_api_key] = lambda: True
    client = TestClient(app)

    resp = client.post(
        "/api/strategy-lab/strategies/versions/ver1/validate",
        json={"symbol": "RELIANCE", "timeframe": "5m", "bars": [], "data_verified": True},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "caller_supplied_validation_data_not_allowed"


def test_trusted_validation_endpoint_normalizes_upstox_candles_and_passes_date_range(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import api.strategy_lab_strategies as strat_api

    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_e2e_provider")
    monkeypatch.setattr(strat_api, "Store", lambda: store)

    captured = {}

    async def fake_provider(symbol, interval, *, from_date, to_date):
        captured["symbol"] = symbol
        captured["interval"] = interval
        captured["from_date"] = from_date
        captured["to_date"] = to_date
        # Upstox-shaped candles use 'timestamp' (not 'time')
        start = datetime(2026, 12, 1, 9, 15, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        rows = []
        for i in range(70):
            ts = (start + timedelta(minutes=5 * i)).isoformat()
            rows.append({
                "timestamp": ts,
                "open": 100.0 + i * 0.2,
                "high": 103.0 + i * 0.2,
                "low": 99.0 + i * 0.2,
                "close": 101.0 + i * 0.2,
                "volume": 1000.0,
                "oi": 0,
            })
        # Provider noise outside the NSE session must not count toward coverage.
        premarket = datetime(2026, 12, 1, 6, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        for i in range(30):
            rows.append({
                "timestamp": (premarket + timedelta(minutes=5 * i)).isoformat(),
                "open": 100.0,
                "high": 103.0,
                "low": 99.0,
                "close": 101.0,
                "volume": 1000.0,
                "oi": 0,
            })
        # Deliberately include a duplicate and return out-of-order to verify normalization
        rows.append(dict(rows[5]))
        return list(reversed(rows))

    app = FastAPI()
    app.state.validation_bar_provider = fake_provider
    app.include_router(strat_api.router)
    app.dependency_overrides[strat_api.verify_api_key] = lambda: True
    client = TestClient(app)

    resp = client.post(
        f"/api/strategy-lab/strategies/versions/{sv['id']}/validate",
        json={
            "symbol": "RELIANCE",
            "timeframe": "5m",
            "from_date": "2026-12-01",
            "to_date": "2026-12-20",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert captured == {
        "symbol": "RELIANCE",
        "interval": "5minute",
        "from_date": "2026-12-01",
        "to_date": "2026-12-20",
    }
    assert body["data_source"] == "upstox_historical"
    assert body["data_verified"] is True
    assert body["from_date"] == "2026-12-01"
    assert body["to_date"] == "2026-12-20"
    assert body["validation_artifact"]["run_kind"] == "verified_validation"
    assert body["validation_artifact"]["data_verified"] is True
    coverage = body["validation_artifact"]["coverage"]
    assert coverage["bar_count"] == 30
    assert coverage["coverage_ratio"] < 0.80
    assert coverage["sufficient"] is False
    assert body["validation_artifact"]["policy_outcome"]["approval_eligible"] is False
    assert "insufficient_coverage" in body["validation_artifact"]["policy_outcome"]["reasons"]
    assert body["calendar_revision"].startswith("NSE:EQUITY:")
    assert body["validation_artifact"]["calendar_revision"] == body["calendar_revision"]
    assert body["validation_artifact"]["dataset_ref"]["normalizer_version"] == "upstox_candle_v1"
    assert body["validation_artifact"]["dataset_ref"]["requested_from"] == "2026-12-01"
    assert body["validation_artifact"]["dataset_ref"]["requested_to"] == "2026-12-20"


def test_normalize_provider_bars_rejects_bad_ohlcv_and_conflicting_duplicates():
    import api.strategy_lab_strategies as strat_api

    base = {
        "timestamp": "2026-12-01T09:15:00+05:30",
        "open": 100.0,
        "high": 105.0,
        "low": 99.0,
        "close": 102.0,
        "volume": 500.0,
    }
    # Identical duplicate collapses to one row
    deduped = strat_api._normalize_provider_bars([base, dict(base)])
    assert len(deduped) == 1

    # Conflicting duplicate rejected
    conflict = dict(base, close=104.0)
    with pytest.raises(ValueError, match="conflicting_duplicate_bar"):
        strat_api._normalize_provider_bars([base, conflict])

    # NaN / non-positive / negative volume / broken OHLC bounds rejected
    with pytest.raises(ValueError, match="non_finite_bar_ohlcv"):
        strat_api._normalize_provider_bars([dict(base, close=float("nan"))])
    with pytest.raises(ValueError, match="non_positive_bar_price"):
        strat_api._normalize_provider_bars([dict(base, low=0.0)])
    with pytest.raises(ValueError, match="negative_bar_volume"):
        strat_api._normalize_provider_bars([dict(base, volume=-1.0)])
    with pytest.raises(ValueError, match="invalid_bar_ohlc_bounds"):
        strat_api._normalize_provider_bars([dict(base, high=101.0, close=102.0)])


def test_trusted_validation_rejects_expired_calendar_and_invalid_provider_bars(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import api.strategy_lab_strategies as strat_api

    store, _iv, sv = _setup_registered_strategy(tmp_path, engine_name="sp02_cal_guard")
    monkeypatch.setattr(strat_api, "Store", lambda: store)

    async def bad_provider(symbol, interval, *, from_date, to_date):
        return [
            {
                "timestamp": "2026-12-01T09:15:00+05:30",
                "open": 100.0,
                "high": 102.0,
                "low": 99.0,
                "close": float("nan"),
                "volume": 100.0,
            }
        ]

    app = FastAPI()
    app.state.validation_bar_provider = bad_provider
    app.include_router(strat_api.router)
    app.dependency_overrides[strat_api.verify_api_key] = lambda: True
    client = TestClient(app)

    # Out-of-calendar-range dates fail closed with 503 calendar_unavailable
    r_cal = client.post(
        f"/api/strategy-lab/strategies/versions/{sv['id']}/validate",
        json={"symbol": "RELIANCE", "timeframe": "5m", "from_date": "2030-01-01", "to_date": "2030-01-20"},
    )
    assert r_cal.status_code == 503
    assert "calendar_unavailable" in r_cal.json()["detail"]

    # NaN bar from provider fails closed with 503 invalid_provider_bars
    r_bad = client.post(
        f"/api/strategy-lab/strategies/versions/{sv['id']}/validate",
        json={"symbol": "RELIANCE", "timeframe": "5m", "from_date": "2026-12-01", "to_date": "2026-12-20"},
    )
    assert r_bad.status_code == 503
    assert "invalid_provider_bars" in r_bad.json()["detail"]


def test_coverage_detects_missing_boundary_trading_days():
    # Daily bars omit 2026-12-01 (Tue) and 2026-12-04 (Fri) from requested window
    bars = [
        {"time": "2026-12-02T15:30:00+05:30", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 100.0},
        {"time": "2026-12-03T15:30:00+05:30", "open": 100.5, "high": 102.0, "low": 100.0, "close": 101.5, "volume": 100.0},
    ]
    cov = analyze_bar_coverage(
        bars,
        "1d",
        range_start="2026-12-01",
        range_end="2026-12-04",
    )
    assert cov["expected_bars"] == 4
    assert cov["gap_count"] == 2
    assert cov["coverage_ratio"] == 0.5
    assert cov["sufficient"] is False

    # Intraday bars omit a whole middle weekday (2026-12-02)
    intraday = [
        {"time": f"2026-12-01T09:{m:02d}:00+05:30", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 100.0}
        for m in (15, 20, 25)
    ] + [
        {"time": f"2026-12-03T09:{m:02d}:00+05:30", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 100.0}
        for m in (15, 20, 25)
    ]
    cov_id = analyze_bar_coverage(
        intraday,
        "5m",
        range_start="2026-12-01",
        range_end="2026-12-03",
    )
    assert cov_id["expected_bars"] == 225
    assert cov_id["gap_count"] == 219
    assert cov_id["coverage_ratio"] == 0.0267
    assert cov_id["sufficient"] is False


def test_trial_artifact_is_server_registered_and_bound_to_current_config(tmp_path):
    desk = PaperTrialDesk(tmp_path / "trial_artifact.json")
    cfg = desk.strategy_configs["vwap_ema_trend"]
    config_hash = compute_config_hash(desk._config_hash_payload(cfg))
    artifact = desk.register_validation_artifact(
        strategy_id="vwap_ema_trend",
        artifact_id="oos-1",
        artifact_hash="d" * 64,
        version=cfg["version"],
        config_hash=config_hash,
    )

    approved = desk.approve_trial_strategy(
        "vwap_ema_trend",
        approved_by="operator",
        verified=False,
        artifact_id=artifact["artifact_id"],
        artifact_hash=artifact["artifact_hash"],
    )
    assert approved["verified"] is True

    desk.update_strategy_config("vwap_ema_trend", {"min_alignment_score": 99})
    with pytest.raises(ValueError, match="validation artifact"):
        desk.approve_trial_strategy(
            "vwap_ema_trend",
            approved_by="operator",
            verified=True,
            artifact_id=artifact["artifact_id"],
            artifact_hash=artifact["artifact_hash"],
        )
