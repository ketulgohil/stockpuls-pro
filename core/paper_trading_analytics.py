"""Paper trading performance analytics calculations."""
from typing import List, Dict
from datetime import datetime
import math


def calculate_performance_metrics(
    trades: List[Dict],
    initial_capital: float = 1000000.0,
    risk_free_rate: float = 0.06
) -> Dict:
    """Calculate comprehensive performance metrics from closed trades."""
    if not trades:
        return {"total_trades": 0}

    closed = [t for t in trades if t.get("realized_pnl") is not None]
    if not closed:
        return {"total_trades": 0}

    wins = [t for t in closed if t["realized_pnl"] > 0]
    losses = [t for t in closed if t["realized_pnl"] < 0]

    total_trades = len(closed)
    winning_trades = len(wins)
    losing_trades = len(losses)
    win_rate = (winning_trades / total_trades * 100) if total_trades else 0

    gross_profit = sum(t["realized_pnl"] for t in wins)
    gross_loss = abs(sum(t["realized_pnl"] for t in losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else float('inf')

    avg_win = (gross_profit / winning_trades) if winning_trades else 0
    avg_loss = (gross_loss / losing_trades) if losing_trades else 0
    risk_reward_ratio = (avg_win / avg_loss) if avg_loss > 0 else float('inf')

    expectancy = (win_rate/100 * avg_win) - ((100-win_rate)/100 * avg_loss)

    # Equity curve for drawdown/Sharpe
    equity = [initial_capital]
    for t in sorted(closed, key=lambda x: x.get("exit_date", "")):
        equity.append(equity[-1] + t["realized_pnl"])

    # Max drawdown
    peak = equity[0]
    max_dd = 0.0
    for val in equity:
        if val > peak:
            peak = val
        dd = (peak - val) / peak * 100
        if dd > max_dd:
            max_dd = dd

    # Sharpe (daily returns, annualized)
    returns = [(equity[i] - equity[i-1]) / equity[i-1] for i in range(1, len(equity))]
    sharpe = 0.0
    if returns:
        mean_r = sum(returns) / len(returns)
        std_r = math.sqrt(sum((r - mean_r)**2 for r in returns) / len(returns))
        if std_r > 0:
            sharpe = (mean_r - risk_free_rate/252) / std_r * math.sqrt(252)

    # Trade duration
    durations = [t.get("holding_days", 0) for t in closed if t.get("holding_days")]
    avg_duration = sum(durations) / len(durations) if durations else 0

    return {
        "total_trades": total_trades,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "win_rate": round(win_rate, 2),
        "gross_profit": round(gross_profit, 2),
        "gross_loss": round(gross_loss, 2),
        "net_profit": round(gross_profit - gross_loss, 2),
        "profit_factor": round(profit_factor, 2) if profit_factor != float('inf') else "inf",
        "avg_win": round(avg_win, 2),
        "avg_loss": round(avg_loss, 2),
        "risk_reward_ratio": round(risk_reward_ratio, 2) if risk_reward_ratio != float('inf') else "inf",
        "expectancy": round(expectancy, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "sharpe_ratio": round(sharpe, 2),
        "avg_holding_days": round(avg_duration, 1),
        "best_trade": max((t["realized_pnl"] for t in closed), default=0),
        "worst_trade": min((t["realized_pnl"] for t in closed), default=0),
    }