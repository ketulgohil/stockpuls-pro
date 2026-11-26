"""Tests for paper trading analytics calculations."""
import pytest
from core.paper_trading_analytics import calculate_performance_metrics


def test_win_rate_and_profit_factor():
    trades = [
        {"realized_pnl": 1000, "entry_price": 100, "exit_price": 110, "quantity": 100, "holding_days": 1},
        {"realized_pnl": -500, "entry_price": 200, "exit_price": 195, "quantity": 100, "holding_days": 2},
        {"realized_pnl": 2000, "entry_price": 50, "exit_price": 60, "quantity": 200, "holding_days": 1},
        {"realized_pnl": -300, "entry_price": 300, "exit_price": 297, "quantity": 100, "holding_days": 3},
    ]
    metrics = calculate_performance_metrics(trades)
    assert metrics["total_trades"] == 4
    assert metrics["winning_trades"] == 2
    assert metrics["losing_trades"] == 2
    assert abs(metrics["win_rate"] - 50.0) < 0.01
    assert abs(metrics["profit_factor"] - (3000/800)) < 0.01  # gross profit / gross loss


def test_expectancy_and_risk_reward():
    trades = [
        {"realized_pnl": 1000, "entry_price": 100, "exit_price": 110, "quantity": 100, "stop_loss": 95, "target": 110, "holding_days": 1},
        {"realized_pnl": -500, "entry_price": 200, "exit_price": 195, "quantity": 100, "stop_loss": 195, "target": 210, "holding_days": 1},
    ]
    metrics = calculate_performance_metrics(trades)
    assert "expectancy" in metrics
    assert "avg_win" in metrics
    assert "avg_loss" in metrics
    assert "risk_reward_ratio" in metrics


def test_max_drawdown_and_sharpe():
    trades = [
        {"realized_pnl": 1000, "exit_date": "2024-01-01"},
        {"realized_pnl": -2000, "exit_date": "2024-01-02"},
        {"realized_pnl": 3000, "exit_date": "2024-01-03"},
        {"realized_pnl": -4000, "exit_date": "2024-01-04"},
        {"realized_pnl": 5000, "exit_date": "2024-01-05"},
    ]
    metrics = calculate_performance_metrics(trades, initial_capital=100000)
    assert "max_drawdown_pct" in metrics
    assert "sharpe_ratio" in metrics
    assert metrics["max_drawdown_pct"] > 0


def test_empty_and_single_trade():
    assert calculate_performance_metrics([]) == {"total_trades": 0}
    assert calculate_performance_metrics([{"realized_pnl": 100}])["total_trades"] == 1