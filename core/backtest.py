from datetime import datetime

import pandas as pd

from core.cache import record_db_query, record_db_result_bytes
from core.data_fetcher import get_stock_data
from core.execution_policy import DEFAULT_FEE_BPS, DEFAULT_SLIPPAGE_BPS
from core.indicators import rsi, macd, sma
from core.intraday.daily_discovery import last_completed_session
from core.trader_core import IST


LOOKBACK_MONTHS = {"1mo": 1, "3mo": 3, "6mo": 6, "1y": 12, "2y": 24, "5y": 60, "10y": 120}
FEE_BPS = DEFAULT_FEE_BPS
SLIPPAGE_BPS = DEFAULT_SLIPPAGE_BPS


def _completed_prices(symbol, period):
    frame = get_stock_data(symbol, period=period)
    if frame is not None and not frame.empty:
        record_db_query("get_stock_data", result_bytes=len(frame.to_json().encode()) if hasattr(frame, 'to_json') else 0)
    if frame is None or frame.empty or "Close" not in frame:
        return pd.DataFrame()
    completed = last_completed_session(datetime.now(IST))
    if completed is None:
        return pd.DataFrame()
    timestamps = pd.to_datetime(frame.index, format="mixed", errors="coerce", utc=True).tz_convert(IST)
    cols = ["Open", "Close"] if "Open" in frame.columns else ["Close"]
    prices = frame[cols].set_axis(timestamps).sort_index()
    prices = prices.loc[prices.index.date <= completed].copy()
    prices["Close"] = pd.to_numeric(prices["Close"], errors="coerce").astype(float)
    if "Open" in prices.columns:
        prices["Open"] = pd.to_numeric(prices["Open"], errors="coerce").astype(float)
    prices = prices.loc[(prices["Close"] > 0) & (prices["Close"] < float("inf"))]
    prices.index = prices.index.strftime("%Y-%m-%d")
    return prices.loc[~prices.index.duplicated(keep="last")]


def _evaluation_start(prices, period, warmup):
    months = LOOKBACK_MONTHS.get(period)
    if months is None:
        return warmup
    cutoff = (pd.Timestamp(datetime.now(IST).date()) - pd.DateOffset(months=months)).strftime("%Y-%m-%d")
    return max(warmup, int(prices.index.searchsorted(cutoff)))


def _coverage(prices, evaluated_from, open_shares):
    return {
        "from_date": prices.index[0], "to_date": prices.index[-1], "candles": len(prices),
        "evaluated_from": prices.index[evaluated_from], "open_shares": open_shares,
    }


def backtest_rsi(
    symbol: str,
    period: str = "1y",
    rsi_buy: float = 30,
    rsi_sell: float = 70,
    initial_capital: float = 100000
) -> dict:
    df = _completed_prices(symbol, period)
    start = _evaluation_start(df, period, 14)
    if len(df) <= start:
        return {"error": "Not enough completed daily candles for RSI"}
    
    df["RSI"] = rsi(df["Close"])
    
    capital = initial_capital
    shares = 0
    trades = []
    equity_curve = []
    entry_price = 0
    pending_action = None  # ("BUY" | "SELL", signal_date, signal_rsi)
    fee_rate = FEE_BPS / 10_000.0
    slip_rate = SLIPPAGE_BPS / 10_000.0
    has_open = "Open" in df.columns
    
    for i in range(start, len(df)):
        rsi_val = df["RSI"].iloc[i]
        price = float(df["Close"].iloc[i])
        open_raw = df["Open"].iloc[i] if has_open else None
        open_available = open_raw is not None and not pd.isna(open_raw) and float(open_raw) > 0
        date = df.index[i]

        # 1. Execute pending signal at next bar open with fees and slippage
        if pending_action is not None:
            action, sig_date, sig_rsi = pending_action
            pending_action = None
            # A missing/invalid required open skips this pending order; it is
            # never replaced with close or retried on a later candle.
            if open_available and action == "BUY" and shares == 0:
                fill_raw = float(open_raw)
                buy_fill = fill_raw * (1.0 + slip_rate)
                qty = int(capital / (buy_fill * (1.0 + fee_rate))) if buy_fill > 0 else 0
                if qty > 0:
                    entry_fee = qty * buy_fill * fee_rate
                    entry_price = buy_fill
                    shares = qty
                    capital -= qty * buy_fill + entry_fee
                    trades.append({
                        "date": date,
                        "signal_date": sig_date,
                        "type": "BUY",
                        "price": round(buy_fill, 2),
                        "fees": round(entry_fee, 2),
                        "rsi": round(float(sig_rsi), 2),
                        "shares": shares,
                    })
            elif open_available and action == "SELL" and shares > 0:
                fill_raw = float(open_raw)
                sell_fill = fill_raw * (1.0 - slip_rate)
                exit_fee = shares * sell_fill * fee_rate
                capital += shares * sell_fill - exit_fee
                gross = (sell_fill - entry_price) * shares
                pnl = gross - entry_fee - exit_fee
                pnl_percent = ((sell_fill - entry_price) / entry_price) * 100 if entry_price > 0 else 0.0
                trades.append({
                    "date": date,
                    "signal_date": sig_date,
                    "type": "SELL",
                    "price": round(sell_fill, 2),
                    "fees": round(exit_fee, 2),
                    "rsi": round(float(sig_rsi), 2),
                    "shares": shares,
                    "pnl": pnl,
                    "pnl_percent": round(pnl_percent, 2),
                })
                shares = 0

        if pd.isna(rsi_val):
            equity_curve.append({"date": date, "equity": round(capital + shares * price, 2)})
            continue

        # 2. Schedule next-bar-open order on completed bar close signal
        if rsi_val < rsi_buy and shares == 0:
            pending_action = ("BUY", date, rsi_val)
        elif rsi_val > rsi_sell and shares > 0:
            pending_action = ("SELL", date, rsi_val)

        equity_curve.append({"date": date, "equity": round(capital + shares * price, 2)})
    
    final_equity = capital + shares * df["Close"].iloc[-1]
    total_return = ((final_equity - initial_capital) / initial_capital) * 100
    
    winning_trades = [t for t in trades if t.get("pnl", 0) > 0]
    losing_trades = [t for t in trades if t.get("pnl", 0) < 0]
    
    return {
        "symbol": symbol,
        "strategy": f"RSI ({rsi_buy}/{rsi_sell})",
        "period": period,
        "coverage": _coverage(df, start, shares),
        "initial_capital": initial_capital,
        "final_equity": round(final_equity, 2),
        "total_return": round(total_return, 2),
        "total_trades": len([t for t in trades if t["type"] == "SELL"]),
        "winning_trades": len(winning_trades),
        "losing_trades": len(losing_trades),
        "win_rate": round(len(winning_trades) / max(len([t for t in trades if t["type"] == "SELL"]), 1) * 100, 2),
        "trades": trades,
        "equity_curve": equity_curve
    }


def backtest_macd(
    symbol: str,
    period: str = "1y",
    initial_capital: float = 100000
) -> dict:
    df = _completed_prices(symbol, period)
    start = _evaluation_start(df, period, 26)
    if len(df) <= start:
        return {"error": "Not enough completed daily candles for MACD"}
    
    macd_line, signal_line, _ = macd(df["Close"])
    df["MACD"] = macd_line
    df["MACD_Signal"] = signal_line
    
    capital = initial_capital
    shares = 0
    trades = []
    equity_curve = []
    entry_price = 0
    pending_action = None
    fee_rate = 5.0 / 10_000.0
    slip_rate = 5.0 / 10_000.0
    has_open = "Open" in df.columns

    for i in range(start, len(df)):
        macd_val = df["MACD"].iloc[i]
        signal_val = df["MACD_Signal"].iloc[i]
        prev_macd = df["MACD"].iloc[i - 1]
        prev_signal = df["MACD_Signal"].iloc[i - 1]
        price = float(df["Close"].iloc[i])
        open_raw = df["Open"].iloc[i] if has_open else None
        date = df.index[i]

        if pending_action is not None:
            action, sig_date, sig_macd = pending_action
            pending_action = None
            if has_open and (pd.isna(open_raw) or float(open_raw) <= 0):
                pass
            else:
                fill_raw = float(open_raw) if has_open else price
                if action == "BUY" and shares == 0:
                    buy_fill = fill_raw * (1.0 + slip_rate)
                    qty = int(capital / (buy_fill * (1.0 + fee_rate))) if buy_fill > 0 else 0
                    if qty > 0:
                        entry_fee = qty * buy_fill * fee_rate
                        entry_price = buy_fill
                        shares = qty
                        capital -= qty * buy_fill + entry_fee
                        trades.append({
                            "date": date,
                            "signal_date": sig_date,
                            "type": "BUY",
                            "price": round(buy_fill, 2),
                            "fees": round(entry_fee, 2),
                            "macd": round(float(sig_macd), 2),
                            "shares": shares,
                        })
                elif action == "SELL" and shares > 0:
                    sell_fill = fill_raw * (1.0 - slip_rate)
                    exit_fee = shares * sell_fill * fee_rate
                    capital += shares * sell_fill - exit_fee
                    pnl = (sell_fill - entry_price) * shares - exit_fee
                    pnl_percent = ((sell_fill - entry_price) / entry_price) * 100 if entry_price > 0 else 0.0
                    trades.append({
                        "date": date,
                        "signal_date": sig_date,
                        "type": "SELL",
                        "price": round(sell_fill, 2),
                        "fees": round(exit_fee, 2),
                        "macd": round(float(sig_macd), 2),
                        "shares": shares,
                        "pnl": round(pnl, 2),
                        "pnl_percent": round(pnl_percent, 2),
                    })
                    shares = 0

        if pd.isna(macd_val) or pd.isna(prev_macd):
            equity_curve.append({"date": date, "equity": round(capital + shares * price, 2)})
            continue

        if prev_macd < prev_signal and macd_val > signal_val and shares == 0:
            pending_action = ("BUY", date, macd_val)
        elif prev_macd > prev_signal and macd_val < signal_val and shares > 0:
            pending_action = ("SELL", date, macd_val)

        equity_curve.append({"date": date, "equity": round(capital + shares * price, 2)})
    
    final_equity = capital + shares * df["Close"].iloc[-1]
    total_return = ((final_equity - initial_capital) / initial_capital) * 100
    
    winning_trades = [t for t in trades if t.get("pnl", 0) > 0]
    losing_trades = [t for t in trades if t.get("pnl", 0) < 0]
    
    return {
        "symbol": symbol,
        "strategy": "MACD Crossover",
        "period": period,
        "coverage": _coverage(df, start, shares),
        "initial_capital": initial_capital,
        "final_equity": round(final_equity, 2),
        "total_return": round(total_return, 2),
        "total_trades": len([t for t in trades if t["type"] == "SELL"]),
        "winning_trades": len(winning_trades),
        "losing_trades": len(losing_trades),
        "win_rate": round(len(winning_trades) / max(len([t for t in trades if t["type"] == "SELL"]), 1) * 100, 2),
        "trades": trades,
        "equity_curve": equity_curve
    }


def backtest_sma_crossover(
    symbol: str,
    period: str = "1y",
    fast_period: int = 20,
    slow_period: int = 50,
    initial_capital: float = 100000
) -> dict:
    df = _completed_prices(symbol, period)
    start = _evaluation_start(df, period, slow_period + 1)
    if len(df) <= start:
        return {"error": "Not enough completed daily candles for the selected SMA windows"}
    
    df["SMA_Fast"] = sma(df["Close"], fast_period)
    df["SMA_Slow"] = sma(df["Close"], slow_period)
    
    capital = initial_capital
    shares = 0
    trades = []
    equity_curve = []
    entry_price = 0
    pending_action = None
    fee_rate = 5.0 / 10_000.0
    slip_rate = 5.0 / 10_000.0
    has_open = "Open" in df.columns

    for i in range(start, len(df)):
        fast_now = df["SMA_Fast"].iloc[i]
        slow_now = df["SMA_Slow"].iloc[i]
        fast_prev = df["SMA_Fast"].iloc[i - 1]
        slow_prev = df["SMA_Slow"].iloc[i - 1]
        price = float(df["Close"].iloc[i])
        open_raw = df["Open"].iloc[i] if has_open else None
        date = df.index[i]

        if pending_action is not None:
            action, sig_date = pending_action
            pending_action = None
            if has_open and (pd.isna(open_raw) or float(open_raw) <= 0):
                pass
            else:
                fill_raw = float(open_raw) if has_open else price
                if action == "BUY" and shares == 0:
                    buy_fill = fill_raw * (1.0 + slip_rate)
                    qty = int(capital / (buy_fill * (1.0 + fee_rate))) if buy_fill > 0 else 0
                    if qty > 0:
                        entry_fee = qty * buy_fill * fee_rate
                        entry_price = buy_fill
                        shares = qty
                        capital -= qty * buy_fill + entry_fee
                        trades.append({
                            "date": date,
                            "signal_date": sig_date,
                            "type": "BUY",
                            "price": round(buy_fill, 2),
                            "fees": round(entry_fee, 2),
                            "shares": shares,
                        })
                elif action == "SELL" and shares > 0:
                    sell_fill = fill_raw * (1.0 - slip_rate)
                    exit_fee = shares * sell_fill * fee_rate
                    capital += shares * sell_fill - exit_fee
                    pnl = (sell_fill - entry_price) * shares - exit_fee
                    pnl_percent = ((sell_fill - entry_price) / entry_price) * 100 if entry_price > 0 else 0.0
                    trades.append({
                        "date": date,
                        "signal_date": sig_date,
                        "type": "SELL",
                        "price": round(sell_fill, 2),
                        "fees": round(exit_fee, 2),
                        "shares": shares,
                        "pnl": round(pnl, 2),
                        "pnl_percent": round(pnl_percent, 2),
                    })
                    shares = 0

        if pd.isna(fast_now) or pd.isna(slow_now) or pd.isna(fast_prev):
            equity_curve.append({"date": date, "equity": round(capital + shares * price, 2)})
            continue

        if fast_prev < slow_prev and fast_now > slow_now and shares == 0:
            pending_action = ("BUY", date)
        elif fast_prev > slow_prev and fast_now < slow_now and shares > 0:
            pending_action = ("SELL", date)

        equity_curve.append({"date": date, "equity": round(capital + shares * price, 2)})
    
    final_equity = capital + shares * df["Close"].iloc[-1]
    total_return = ((final_equity - initial_capital) / initial_capital) * 100
    
    winning_trades = [t for t in trades if t.get("pnl", 0) > 0]
    losing_trades = [t for t in trades if t.get("pnl", 0) < 0]
    
    return {
        "symbol": symbol,
        "strategy": f"SMA Crossover ({fast_period}/{slow_period})",
        "period": period,
        "coverage": _coverage(df, start, shares),
        "initial_capital": initial_capital,
        "final_equity": round(final_equity, 2),
        "total_return": round(total_return, 2),
        "total_trades": len([t for t in trades if t["type"] == "SELL"]),
        "winning_trades": len(winning_trades),
        "losing_trades": len(losing_trades),
        "win_rate": round(len(winning_trades) / max(len([t for t in trades if t["type"] == "SELL"]), 1) * 100, 2),
        "trades": trades,
        "equity_curve": equity_curve
    }
