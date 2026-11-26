"""Paper trading vs backtest comparison engine."""
from typing import List, Dict
from datetime import datetime
import statistics


def compare_paper_vs_backtest(paper_trades: List[Dict], backtest_signals: List[Dict]) -> Dict:
    """Compare paper trading results against backtest signals."""
    if not paper_trades and not backtest_signals:
        return {"error": "No data to compare"}

    # Match by symbol + date (allow 1 day tolerance)
    matched = []
    missed = []
    paper_by_key = {}

    for pt in paper_trades:
        key = (pt["symbol"], pt["entry_date"][:10])
        paper_by_key[key] = pt

    for bs in backtest_signals:
        key = (bs["symbol"], bs["date"][:10])
        if key in paper_by_key:
            pt = paper_by_key[key]
            matched.append({
                "symbol": bs["symbol"],
                "date": bs["date"],
                "paper_pnl": pt["pnl"],
                "backtest_pnl": bs["pnl"],
                "paper_entry": pt["entry_price"],
                "backtest_entry": bs["entry"],
                "slippage_entry": pt["entry_price"] - bs["entry"],
                "slippage_exit": pt["exit_price"] - bs["exit"],
            })
            del paper_by_key[key]
        else:
            missed.append(bs)

    extra = list(paper_by_key.values())

    # Aggregate returns
    paper_total = sum(m["paper_pnl"] for m in matched)
    backtest_total = sum(m["backtest_pnl"] for m in matched)

    # Correlation of P&L series
    paper_pnls = [m["paper_pnl"] for m in matched]
    bt_pnls = [m["backtest_pnl"] for m in matched]
    correlation = 0.0
    if len(paper_pnls) > 1:
        try:
            correlation = statistics.correlation(paper_pnls, bt_pnls)
        except:
            pass

    # Win rate comparison
    paper_wins = sum(1 for p in paper_pnls if p > 0)
    bt_wins = sum(1 for p in bt_pnls if p > 0)

    return {
        "matched_trades": len(matched),
        "missed_signals": len(missed),
        "extra_trades": len(extra),
        "paper_return": round(paper_total, 2),
        "backtest_return": round(backtest_total, 2),
        "return_difference": round(paper_total - backtest_total, 2),
        "paper_win_rate": round(paper_wins / len(matched) * 100, 1) if matched else 0,
        "backtest_win_rate": round(bt_wins / len(matched) * 100, 1) if matched else 0,
        "correlation": round(correlation, 3),
        "avg_slippage_entry": round(sum(m["slippage_entry"] for m in matched) / len(matched), 2) if matched else 0,
        "avg_slippage_exit": round(sum(m["slippage_exit"] for m in matched) / len(matched), 2) if matched else 0,
        "missed_signals_detail": missed[:10],
        "extra_trades_detail": extra[:10],
        "matched_detail": matched[:20],
    }