"""Regression tests for Stage 2 Neon data transfer & compute reductions."""

from __future__ import annotations

import datetime as dt
import time
from types import SimpleNamespace
from unittest.mock import patch

from api import alerts, paper_trading
from core.intraday.paper_trial import PaperTrialDesk
from core.trader_core import IST


def test_alert_loop_interval_fast_in_session_and_sleeps_off_hours():
    # Regular NSE session: Wednesday 10:30 IST
    in_session_dt = dt.datetime(2027, 1, 6, 10, 30, tzinfo=IST)
    # Off hours: Wednesday 03:00 IST
    off_hours_dt = dt.datetime(2027, 1, 6, 3, 0, tzinfo=IST)
    # Weekend: Sunday 11:00 IST
    weekend_dt = dt.datetime(2027, 1, 10, 11, 0, tzinfo=IST)

    with (
        patch("core.db_usage.optional_background_interval", side_effect=lambda s: float(s)),
        patch.object(alerts, "is_trading_day", side_effect=lambda d: d.weekday() < 5),
    ):
        assert alerts._alert_loop_interval(15, in_session_dt) == 15.0
        assert alerts._alert_loop_interval(15, off_hours_dt) == 360.0
        assert alerts._alert_loop_interval(15, weekend_dt) == 360.0


def test_paper_trial_portfolio_view_skips_full_download_when_updated_at_unchanged(tmp_path):
    desk = PaperTrialDesk(storage_file=str(tmp_path / "trial.json"), db_key="paper_trial")
    desk._authoritative_loaded = False
    desk._next_portfolio_probe = 0.0
    t1 = dt.datetime(2027, 1, 2, 10, 0, 0)
    t2 = dt.datetime(2027, 1, 2, 10, 5, 0)
    payload_v1 = {
        "cash": 1_000_000.0,
        "initial_capital": 1_000_000.0,
        "positions": [],
        "auto_trade_enabled": False,
        "reset_generation": 0,
        "_revision": 1,
    }
    payload_v2 = {**payload_v1, "_revision": 2, "cash": 999_000.0}

    full_loads = []
    updated_at_seq = iter([t1, t1, t2])

    def fake_load_state(key, **kwargs):
        full_loads.append(key)
        return payload_v1 if len(full_loads) == 1 else payload_v2

    with (
        patch("core.state_store.get_state_updated_at", side_effect=lambda *a, **k: next(updated_at_seq)),
        patch("core.state_store.load_state", side_effect=fake_load_state),
        patch("core.paper_read_snapshot.write_verified_snapshot"),
    ):
        # 1st call: full download + records updated_at=t1
        desk.portfolio_view()
        assert len(full_loads) == 1

        # 2nd call with same updated_at=t1: skips full download!
        desk._next_portfolio_probe = time.monotonic() - 1
        desk.portfolio_view()
        assert len(full_loads) == 1

        # 3rd call with newer updated_at=t2: downloads updated payload
        desk._next_portfolio_probe = time.monotonic() - 1
        desk.portfolio_view()
        assert len(full_loads) == 2
        assert desk._last_accepted_read_key == (0, 2)


def test_reporting_l1_cache_hit_and_invalidation():
    paper_trading.invalidate_reporting_cache()
    assert paper_trading._reporting_cache_get("analytics") is None
    paper_trading._reporting_cache_set("analytics", {"status": "success", "data": {"ok": True}})
    assert paper_trading._reporting_cache_get("analytics") == {"status": "success", "data": {"ok": True}}
    paper_trading.invalidate_reporting_cache()
    assert paper_trading._reporting_cache_get("analytics") is None
