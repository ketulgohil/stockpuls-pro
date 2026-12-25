import logging
from datetime import datetime
from typing import Dict, List, Optional, Any
from core.intraday.orb import ORBScanner
from core.intraday.replay import trade_costs
from core.intraday.risk_engine import apply_slippage

logger = logging.getLogger("intraday_backtest")

METHODOLOGY_VERSION = "orb_v2_next_bar_costs"


class IntradayBacktester:
    """
    Intraday Strategy Backtester for evaluating Opening Range Breakout (ORB)
    and other intraday strategies on historical 5-minute candles.

    Uses next-bar-open fills, conservative stop-first same-bar resolution,
    gap-through-stop pricing, and statutory intraday costs + slippage.
    """
    def __init__(
        self,
        initial_capital: float = 1000000.0,
        quantity_per_trade: int = 100,
        slippage_rate: float = 0.0005,
    ):
        self.initial_capital = initial_capital
        self.quantity_per_trade = quantity_per_trade
        self.slippage_rate = float(slippage_rate)
        self.orb_scanner = ORBScanner()

    def _finalize_trade(self, trade: dict, exit_raw: float, exit_time: str, exit_reason: str, date_key: str) -> dict:
        exit_price = apply_slippage(exit_raw, side="SELL", slippage_rate=self.slippage_rate) if self.slippage_rate > 0 else exit_raw
        qty = int(trade["quantity"])
        gross_pnl = (exit_price - trade["entry_price"]) * qty
        fees = float(trade_costs(trade["entry_price"], exit_price, qty, date_key))
        net_pnl = gross_pnl - fees
        trade["exit_time"] = exit_time
        trade["exit_price"] = round(exit_price, 4)
        trade["status"] = "CLOSED"
        trade["exit_reason"] = exit_reason
        trade["gross_pnl"] = round(gross_pnl, 4)
        trade["fees"] = round(fees, 4)
        trade["pnl"] = round(net_pnl, 4)
        return trade

    def run_orb_backtest(self, symbol: str, candles_5m: List[dict]) -> dict:
        """
        Run ORB backtest on a series of 5-minute candles.
        Group candles by date, compute 09:15-09:30 ORB, detect breakout on bar close,
        fill at next bar open in the same session, and simulate until target/stop-loss
        or EOD square-off with conservative gap and cost accounting.
        """
        if not candles_5m:
            return {
                "symbol": symbol,
                "methodology_version": METHODOLOGY_VERSION,
                "total_trades": 0,
                "winning_trades": 0,
                "losing_trades": 0,
                "win_rate": 0.0,
                "gross_profit": 0.0,
                "total_fees": 0.0,
                "total_profit": 0.0,
                "profit_factor": None,
                "max_drawdown": 0.0,
                "trades": [],
            }

        # Ensure candles are sorted by timestamp
        sorted_candles = sorted(candles_5m, key=lambda c: c.get("timestamp", ""))

        # Group by date (YYYY-MM-DD)
        days_dict: Dict[str, List[dict]] = {}
        for c in sorted_candles:
            ts_str = c.get("timestamp", "")
            try:
                dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                date_key = dt.date().isoformat()
            except Exception:
                date_key = ts_str[:10] if len(ts_str) >= 10 else "unknown"

            days_dict.setdefault(date_key, []).append(c)

        trades = []
        total_pnl = 0.0
        total_gross = 0.0
        total_fees = 0.0
        winning_trades = 0
        losing_trades = 0
        peak_capital = self.initial_capital
        max_drawdown = 0.0
        current_capital = self.initial_capital

        for date_key, day_candles in days_dict.items():
            # Find ORB candles (09:15 to 09:30)
            orb_candles = []
            trade_candles = []
            for c in day_candles:
                ts_str = c.get("timestamp", "")
                try:
                    dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    t = dt.time()
                except Exception:
                    t = None

                if t and t.hour == 9 and t.minute < 30:
                    orb_candles.append(c)
                else:
                    trade_candles.append(c)

            if not orb_candles:
                orb_candles = day_candles[:3]
                trade_candles = day_candles[3:]

            if not orb_candles or not trade_candles:
                continue

            orb_high = max(float(c.get("high", 0.0)) for c in orb_candles)
            orb_low = min(float(c.get("low", float("inf"))) for c in orb_candles)
            spread = orb_high - orb_low

            if spread <= 0:
                continue

            in_trade = False
            pending_entry = None
            trade = None

            for i, c in enumerate(trade_candles):
                bar_open = float(c.get("open", 0.0) or 0.0)
                high = float(c.get("high", 0.0) or 0.0)
                low = float(c.get("low", 0.0) or 0.0)
                close = float(c.get("close", 0.0) or 0.0)
                ts = c.get("timestamp")

                if not in_trade:
                    if pending_entry is not None:
                        if bar_open <= 0:
                            # Missing valid open -> skip entry rather than fabricating close fill
                            pending_entry = None
                            continue
                        entry_price = (
                            apply_slippage(bar_open, side="BUY", slippage_rate=self.slippage_rate)
                            if self.slippage_rate > 0
                            else bar_open
                        )
                        stop_loss = orb_low
                        target_1 = entry_price + 1.5 * spread
                        qty = int(self.quantity_per_trade)
                        in_trade = True
                        trade = {
                            "symbol": symbol,
                            "date": date_key,
                            "signal_time": pending_entry["signal_time"],
                            "entry_time": ts,
                            "entry_price": round(entry_price, 4),
                            "stop_loss": stop_loss,
                            "target": round(target_1, 4),
                            "quantity": qty,
                            "status": "OPEN",
                            "exit_time": None,
                            "exit_price": None,
                            "exit_reason": None,
                            "gross_pnl": 0.0,
                            "fees": 0.0,
                            "pnl": 0.0,
                        }
                        pending_entry = None
                        # Continue to evaluate exit checks on the fill bar conservatively.
                    else:
                        if close > orb_high:
                            pending_entry = {"signal_time": ts}
                        continue

                if in_trade and trade is not None:
                    # Gap-through-stop uses executable bar open.
                    if bar_open > 0 and bar_open <= trade["stop_loss"]:
                        exit_raw, exit_reason = bar_open, "STOP_LOSS_GAP"
                    else:
                        hit_sl = low <= trade["stop_loss"]
                        hit_target = high >= trade["target"]
                        if hit_sl and hit_target:
                            # Conservative same-bar resolution: stop first.
                            exit_raw, exit_reason = trade["stop_loss"], "STOP_LOSS_HIT"
                        elif hit_sl:
                            exit_raw, exit_reason = trade["stop_loss"], "STOP_LOSS_HIT"
                        elif hit_target:
                            exit_raw, exit_reason = trade["target"], "TARGET_HIT"
                        elif i == len(trade_candles) - 1:
                            exit_raw, exit_reason = close, "EOD_SQUARE_OFF"
                        else:
                            continue

                    self._finalize_trade(trade, exit_raw, ts, exit_reason, date_key)
                    total_gross += trade["gross_pnl"]
                    total_fees += trade["fees"]
                    total_pnl += trade["pnl"]
                    current_capital += trade["pnl"]
                    if current_capital > peak_capital:
                        peak_capital = current_capital
                    drawdown = peak_capital - current_capital
                    if drawdown > max_drawdown:
                        max_drawdown = drawdown

                    if trade["pnl"] > 0:
                        winning_trades += 1
                    else:
                        losing_trades += 1

                    trades.append(trade)
                    in_trade = False
                    trade = None
                    break

            if in_trade and trade is not None:
                last_c = trade_candles[-1]
                exit_raw = float(last_c.get("close", trade["entry_price"]))
                self._finalize_trade(trade, exit_raw, last_c.get("timestamp"), "EOD_SQUARE_OFF", date_key)
                total_gross += trade["gross_pnl"]
                total_fees += trade["fees"]
                total_pnl += trade["pnl"]
                current_capital += trade["pnl"]
                if current_capital > peak_capital:
                    peak_capital = current_capital
                drawdown = peak_capital - current_capital
                if drawdown > max_drawdown:
                    max_drawdown = drawdown

                if trade["pnl"] > 0:
                    winning_trades += 1
                else:
                    losing_trades += 1

                trades.append(trade)

        total_trades = winning_trades + losing_trades
        win_rate = (winning_trades / total_trades * 100.0) if total_trades > 0 else 0.0

        gross_profit = sum(t["pnl"] for t in trades if t["pnl"] > 0)
        gross_loss = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0))
        profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else None

        return {
            "symbol": symbol,
            "methodology_version": METHODOLOGY_VERSION,
            "total_trades": total_trades,
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "win_rate": round(win_rate, 2),
            "gross_profit": round(total_gross, 2),
            "total_fees": round(total_fees, 2),
            "total_profit": round(total_pnl, 2),
            "profit_factor": profit_factor,
            "max_drawdown": round(max_drawdown, 2),
            "trades": trades,
        }
