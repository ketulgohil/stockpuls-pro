"""Tests for R10 Strategy Health Monitor."""

from core.intraday.strategy_health import HealthThresholds, evaluate_strategy_health


def _trades(strategy, version, pnls, fees=5.0):
    return [
        {
            "strategy": strategy,
            "strategy_version": version,
            "gross_pnl": p + fees,
            "fees": fees,
            "net_pnl": p,
        }
        for p in pnls
    ]


def test_insufficient_sample_never_healthy_or_unhealthy():
    res0 = evaluate_strategy_health(strategy_id="orb", strategy_version=1, trades=[])
    assert res0["status"] == "INSUFFICIENT_DATA"
    assert res0["net_expectancy"] is None
    assert res0["exits_allowed"] is True
    assert res0["auto_approved"] is False

    res3 = evaluate_strategy_health(strategy_id="orb", strategy_version=1, trades=_trades("orb", 1, [100.0, 50.0, -20.0]))
    assert res3["status"] == "OBSERVING"
    assert res3["sample_size"] == 3


def test_version_isolation_drawdown_warning_and_deduplicated_alerts():
    trades = _trades("vwap_ema_trend", 1, [-1000.0] * 10, fees=10.0) + _trades("vwap_ema_trend", 2, [200.0] * 10, fees=10.0)
    seen = set()
    cfg = HealthThresholds(min_sample_size=5, max_drawdown_pct=5.0, auto_pause_new_entries=True)

    v1 = evaluate_strategy_health(
        strategy_id="vwap_ema_trend",
        strategy_version=1,
        trades=trades,
        thresholds=cfg,
        initial_capital=50_000.0,
        seen_alert_keys=seen,
    )
    assert v1["status"] == "PAUSED"
    assert v1["pause_new_entries"] is True
    assert v1["exits_allowed"] is True
    assert "drawdown_breach" in v1["reasons"]
    assert "negative_net_expectancy" in v1["reasons"]
    assert len(v1["new_alerts"]) == 2

    # Second evaluation with same window deduplicates alerts
    v1_repeat = evaluate_strategy_health(
        strategy_id="vwap_ema_trend",
        strategy_version=1,
        trades=trades,
        thresholds=cfg,
        initial_capital=50_000.0,
        seen_alert_keys=seen,
    )
    assert v1_repeat["new_alerts"] == []

    # Version 2 has independent history and stays HEALTHY
    v2 = evaluate_strategy_health(
        strategy_id="vwap_ema_trend",
        strategy_version=2,
        trades=trades,
        thresholds=cfg,
        initial_capital=50_000.0,
        seen_alert_keys=seen,
    )
    assert v2["status"] == "HEALTHY"
    assert v2["pause_new_entries"] is False


def test_stale_data_incidents_tracked_separately_from_losses():
    decisions = [
        {"strategy": "orb", "strategy_version": 1, "rejection_reason": "stale_quote"},
        {"strategy": "orb", "strategy_version": 1, "rejection_reason": "stale_quote"},
        {"strategy": "orb", "strategy_version": 1, "rejection_reason": "no_fresh_quotes"},
        {"strategy": "orb", "strategy_version": 1, "approved_quantity": 5},
    ]
    res = evaluate_strategy_health(
        strategy_id="orb",
        strategy_version=1,
        trades=[],
        decisions=decisions,
    )
    assert res["stale_data_incidents"] == 3
    assert "stale_data_incidents" in res["reasons"]
    assert res["total_net_pnl"] == 0.0
    assert res["signal_to_fill_conversion"] == 0.25
