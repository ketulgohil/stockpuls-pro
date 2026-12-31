import pandas as pd
import numpy as np
from typing import Optional

from core.cache import record_db_query


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(window=length).mean()


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def _wilder(series: pd.Series, length: int) -> pd.Series:
    """Wilder's smoothing seeded with the simple average of the first `length` finite values."""
    values = series.to_numpy(dtype=float)
    out = np.full(len(values), np.nan, dtype=float)
    if length <= 0 or len(values) < length:
        return pd.Series(out, index=series.index)
    count = 0
    total = 0.0
    for i, val in enumerate(values):
        if not np.isfinite(val):
            continue
        count += 1
        if count <= length:
            total += val
        else:
            total = total - total / length + val
        if count >= length:
            out[i] = total / length
    return pd.Series(out, index=series.index)


def rsi(series: pd.Series, length: int = 14) -> pd.Series:
    """RSI using Wilder's smoothing seeded with the SMA of the first `length` gains/losses."""
    values = series.to_numpy(dtype=float)
    out = np.full(len(values), np.nan, dtype=float)
    if length <= 0 or len(values) <= length:
        return pd.Series(out, index=series.index)
    avg_gain = 0.0
    avg_loss = 0.0
    for i in range(1, len(values)):
        change = values[i] - values[i - 1]
        if not np.isfinite(change):
            continue
        up = max(change, 0.0)
        down = max(-change, 0.0)
        if i <= length:
            avg_gain += up / length
            avg_loss += down / length
        else:
            avg_gain = (avg_gain * (length - 1) + up) / length
            avg_loss = (avg_loss * (length - 1) + down) / length
        if i >= length:
            if avg_loss > 0:
                out[i] = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
            elif avg_gain > 0:
                out[i] = 100.0
            else:
                out[i] = 50.0
    return pd.Series(out, index=series.index)


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    ema_fast = ema(series, fast)
    ema_slow = ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = ema(macd_line, signal)
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def bollinger_bands(series: pd.Series, length: int = 20, std: float = 2.0, ddof: int = 0):
    """Bollinger Bands using population std (ddof=0) by default for frontend chart parity."""
    middle = sma(series, length)
    rolling_std = series.rolling(window=length).std(ddof=ddof)
    upper = middle + (rolling_std * std)
    lower = middle - (rolling_std * std)
    return upper, middle, lower


def atr(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.Series:
    """Average True Range using Wilder's smoothing seeded with the first `length` TR values."""
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return _wilder(tr, length)


def adx(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14):
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0.0)
    minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0.0)

    atr_val = atr(high, low, close, length)
    plus_di = 100 * ema(plus_dm, length) / atr_val
    minus_di = 100 * ema(minus_dm, length) / atr_val
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx_val = ema(dx, length)
    return adx_val, plus_di, minus_di


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    obv_val = [0]
    for i in range(1, len(close)):
        if close.iloc[i] > close.iloc[i - 1]:
            obv_val.append(obv_val[-1] + volume.iloc[i])
        elif close.iloc[i] < close.iloc[i - 1]:
            obv_val.append(obv_val[-1] - volume.iloc[i])
        else:
            obv_val.append(obv_val[-1])
    return pd.Series(obv_val, index=close.index)


def mfi(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series, length: int = 14) -> pd.Series:
    typical_price = (high + low + close) / 3
    money_flow = typical_price * volume
    delta = typical_price.diff()
    positive_flow = money_flow.where(delta > 0, 0.0)
    negative_flow = money_flow.where(delta < 0, 0.0)
    positive_mf = positive_flow.rolling(window=length).sum()
    negative_mf = negative_flow.rolling(window=length).sum()
    out = np.full(len(close), np.nan, dtype=float)
    pos_arr = positive_mf.to_numpy(dtype=float)
    neg_arr = negative_mf.to_numpy(dtype=float)
    for i in range(length, len(close)):
        if not (np.isfinite(pos_arr[i]) and np.isfinite(neg_arr[i])):
            continue
        if neg_arr[i] == 0.0:
            out[i] = 100.0 if pos_arr[i] > 0.0 else 50.0
        else:
            out[i] = 100.0 - (100.0 / (1.0 + pos_arr[i] / neg_arr[i]))
    return pd.Series(out, index=close.index)


def vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series) -> pd.Series:
    typical_price = (high + low + close) / 3
    cumulative_tp_vol = (typical_price * volume).cumsum()
    cumulative_vol = volume.cumsum()
    return cumulative_tp_vol / cumulative_vol


def stoch(high: pd.Series, low: pd.Series, close: pd.Series, k: int = 14, d: int = 3):
    lowest_low = low.rolling(window=k).min()
    highest_high = high.rolling(window=k).max()
    spread = highest_high - lowest_low
    stoch_k = pd.Series(
        np.where(
            spread.isna(),
            np.nan,
            np.where(spread == 0.0, 50.0, 100.0 * (close - lowest_low) / spread),
        ),
        index=close.index,
    )
    stoch_d = stoch_k.rolling(window=d).mean()
    return stoch_k, stoch_d


def add_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df

    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    volume = df["Volume"]

    df["SMA_20"] = sma(close, 20)
    df["SMA_50"] = sma(close, 50)
    df["SMA_200"] = sma(close, 200)
    df["EMA_9"] = ema(close, 9)
    df["EMA_12"] = ema(close, 12)
    df["EMA_20"] = ema(close, 20)
    df["EMA_21"] = ema(close, 21)
    df["EMA_26"] = ema(close, 26)

    macd_line, signal_line, histogram = macd(close)
    df["MACD"] = macd_line
    df["MACD_Signal"] = signal_line
    df["MACD_Hist"] = histogram

    df["RSI"] = rsi(close)

    bb_upper, bb_middle, bb_lower = bollinger_bands(close)
    df["BB_Upper"] = bb_upper
    df["BB_Middle"] = bb_middle
    df["BB_Lower"] = bb_lower
    df["BB_Width"] = ((bb_upper - bb_lower) / bb_middle.replace(0, np.nan)) * 100

    df["ATR"] = atr(high, low, close)

    st_line, st_dir = supertrend(high, low, close)
    df["Supertrend"] = st_line
    df["Supertrend_Dir"] = st_dir

    adx_val, di_plus, di_minus = adx(high, low, close)
    df["ADX"] = adx_val
    df["DI_Plus"] = di_plus
    df["DI_Minus"] = di_minus

    df["OBV"] = obv(close, volume)
    df["MFI"] = mfi(high, low, close, volume)
    df["VWAP"] = vwap(high, low, close, volume)
    df["RVOL"] = relative_volume(volume, 20)

    stoch_k, stoch_d = stoch(high, low, close)
    df["Stoch_K"] = stoch_k
    df["Stoch_D"] = stoch_d

    return df


def get_latest_indicators(df: pd.DataFrame) -> dict:
    if df is None or df.empty:
        return {}

    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else latest

    prev_close = float(prev["Close"]) if float(prev["Close"]) != 0 else 1.0
    indicators = {
        "close": round(float(latest["Close"]), 2),
        "change": round(float(latest["Close"] - prev["Close"]), 2),
        "changePercent": round(float((latest["Close"] - prev["Close"]) / prev_close * 100), 2),
    }

    indicator_fields = [
        "RSI", "MACD", "MACD_Signal", "MACD_Hist",
        "SMA_20", "SMA_50", "SMA_200", "EMA_9", "EMA_12", "EMA_20", "EMA_21", "EMA_26",
        "BB_Upper", "BB_Middle", "BB_Lower", "BB_Width",
        "ATR", "Supertrend", "Supertrend_Dir",
        "ADX", "DI_Plus", "DI_Minus",
        "OBV", "MFI", "VWAP", "RVOL", "Stoch_K", "Stoch_D",
        "Ichimoku_Base", "Ichimoku_SpanA", "Ichimoku_SpanB"
    ]

    for field in indicator_fields:
        if field in latest.index and pd.notna(latest[field]):
            indicators[field] = round(float(latest[field]), 2)
        else:
            indicators[field] = None

    return indicators


def fibonacci_levels(df: pd.DataFrame) -> dict:
    if df is None or len(df) < 20:
        return {"levels": []}

    high = df["High"].max()
    low = df["Low"].min()
    diff = high - low

    levels = {
        "0.0": round(float(high), 2),
        "23.6": round(float(high - diff * 0.236), 2),
        "38.2": round(float(high - diff * 0.382), 2),
        "50.0": round(float(high - diff * 0.5), 2),
        "61.8": round(float(high - diff * 0.618), 2),
        "78.6": round(float(high - diff * 0.786), 2),
        "100.0": round(float(low), 2),
    }

    return {"levels": levels, "high": round(float(high), 2), "low": round(float(low), 2)}


def ichimoku_cloud(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df

    high = df["High"]
    low = df["Low"]
    close = df["Close"]

    nine_period_high = high.rolling(window=9).max()
    nine_period_low = low.rolling(window=9).min()
    df["Ichimoku_SpanA"] = ((nine_period_high + nine_period_low) / 2).shift(26)

    twenty_six_period_high = high.rolling(window=26).max()
    twenty_six_period_low = low.rolling(window=26).min()
    df["Ichimoku_Base"] = ((twenty_six_period_high + twenty_six_period_low) / 2)

    fifty_two_period_high = high.rolling(window=52).max()
    fifty_two_period_low = low.rolling(window=52).min()
    df["Ichimoku_SpanB"] = ((fifty_two_period_high + fifty_two_period_low) / 2).shift(26)

    df["Ichimoku_Lagging"] = close.shift(-26)

    return df


def calculate_support_resistance(df: pd.DataFrame, window: int = 20) -> dict:
    if df is None or len(df) < window:
        return {"support": [], "resistance": []}

    close = df["Close"].values
    highs = df["High"].values
    lows = df["Low"].values

    support_levels = []
    resistance_levels = []

    for i in range(window, len(close) - window):
        if all(lows[i] <= lows[j] for j in range(i - window, i + window + 1)):
            support_levels.append(round(float(lows[i]), 2))
        if all(highs[i] >= highs[j] for j in range(i - window, i + window + 1)):
            resistance_levels.append(round(float(highs[i]), 2))

    support_levels = sorted(set(support_levels), reverse=True)[:3]
    resistance_levels = sorted(set(resistance_levels))[:3]

    return {
        "support": support_levels,
        "resistance": resistance_levels
    }


# ---------------------------------------------------------------------------
# Extended indicators & unified snapshot for auto paper trading, screening,
# signal generation, and backtesting (single source of truth).
# ---------------------------------------------------------------------------

def supertrend(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int = 10,
    multiplier: float = 3.0,
):
    """Calculate Supertrend line and direction (+1 bullish, -1 bearish)."""
    n = len(close)
    if n == 0:
        return pd.Series(dtype=float, index=close.index), pd.Series(dtype=int, index=close.index)

    hl2 = (high + low) / 2.0
    atr_series = atr(high, low, close, length=period).bfill().fillna(0.0)
    upper_basic = hl2 + multiplier * atr_series
    lower_basic = hl2 - multiplier * atr_series

    upper_band = upper_basic.to_numpy(dtype=float).copy()
    lower_band = lower_basic.to_numpy(dtype=float).copy()
    closes = close.to_numpy(dtype=float)

    st = np.zeros(n, dtype=float)
    direction = np.ones(n, dtype=int)
    st[0] = lower_band[0]

    for i in range(1, n):
        if lower_band[i] > lower_band[i - 1] or closes[i - 1] < lower_band[i - 1]:
            pass
        else:
            lower_band[i] = lower_band[i - 1]

        if upper_band[i] < upper_band[i - 1] or closes[i - 1] > upper_band[i - 1]:
            pass
        else:
            upper_band[i] = upper_band[i - 1]

        prev_st = st[i - 1]
        if prev_st == upper_band[i - 1]:
            if closes[i] > upper_band[i]:
                direction[i] = 1
                st[i] = lower_band[i]
            else:
                direction[i] = -1
                st[i] = upper_band[i]
        else:
            if closes[i] < lower_band[i]:
                direction[i] = -1
                st[i] = upper_band[i]
            else:
                direction[i] = 1
                st[i] = lower_band[i]

    return (
        pd.Series(st, index=close.index),
        pd.Series(direction, index=close.index),
    )


def relative_volume(volume: pd.Series, length: int = 20) -> pd.Series:
    """Ratio of current bar volume to rolling mean volume."""
    avg = volume.rolling(window=length, min_periods=1).mean().replace(0, np.nan)
    return (volume / avg).fillna(0.0)


def bollinger_bandwidth(
    series: pd.Series,
    length: int = 20,
    std: float = 2.0,
    squeeze_threshold_pct: float = 1.5,
):
    """Return Bollinger Bands plus bandwidth % and squeeze boolean Series."""
    upper, middle, lower = bollinger_bands(series, length=length, std=std)
    width_pct = ((upper - lower) / middle.replace(0, np.nan)) * 100.0
    rolling_min = width_pct.rolling(window=max(length, 20), min_periods=5).min()
    is_squeeze = (width_pct <= squeeze_threshold_pct) | (
        rolling_min.notna() & (width_pct <= rolling_min * 1.15)
    )
    return upper, middle, lower, width_pct, is_squeeze.fillna(False)


def cpr(high: float, low: float, close: float) -> dict:
    """Calculate Central Pivot Range (CPR) and classic S1/R1/S2/R2 levels."""
    pivot = (high + low + close) / 3.0
    bc = (high + low) / 2.0
    tc = (pivot - bc) + pivot
    if bc > tc:
        bc, tc = tc, bc
    r1 = 2 * pivot - low
    s1 = 2 * pivot - high
    r2 = pivot + (high - low)
    s2 = pivot - (high - low)
    width_pct = ((tc - bc) / pivot * 100.0) if pivot > 0 else 0.0
    return {
        "pivot": round(float(pivot), 4),
        "bc": round(float(bc), 4),
        "tc": round(float(tc), 4),
        "r1": round(float(r1), 4),
        "s1": round(float(s1), 4),
        "r2": round(float(r2), 4),
        "s2": round(float(s2), 4),
        "width_pct": round(float(width_pct), 4),
        "is_narrow": width_pct < 0.25,
    }


def _safe_float(value) -> Optional[float]:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(f):
        return None
    return f


def _candles_to_df(candles: list) -> pd.DataFrame:
    if not candles:
        return pd.DataFrame()
    rows = []
    for c in candles:
        rows.append({
            "timestamp": c.get("timestamp") or c.get("time"),
            "Open": float(c.get("open", c.get("Open", c.get("close", 0.0)))),
            "High": float(c.get("high", c.get("High", c.get("close", 0.0)))),
            "Low": float(c.get("low", c.get("Low", c.get("close", 0.0)))),
            "Close": float(c.get("close", c.get("Close", 0.0))),
            "Volume": max(0.0, float(c.get("volume", c.get("Volume", 0.0)) or 0.0)),
        })
    return pd.DataFrame(rows)


def resample_ohlcv(candles: list, factor: int = 3) -> list:
    """Aggregate lower-timeframe candles into higher-timeframe bars (e.g., 5m x 3 = 15m)."""
    if not candles or factor <= 1:
        return list(candles or [])
    result = []
    for i in range(0, len(candles) - factor + 1, factor):
        chunk = candles[i : i + factor]
        result.append({
            "timestamp": chunk[0].get("timestamp") or chunk[0].get("time"),
            "open": float(chunk[0].get("open", chunk[0].get("close", 0.0))),
            "high": max(float(b.get("high", b.get("close", 0.0))) for b in chunk),
            "low": min(float(b.get("low", b.get("close", 0.0))) for b in chunk),
            "close": float(chunk[-1].get("close", 0.0)),
            "volume": sum(max(0.0, float(b.get("volume", 0.0) or 0.0)) for b in chunk),
        })
    return result


def compute_indicator_snapshot(
    candles: list,
    quote_vwap: float = 0.0,
    htf_candles: Optional[list] = None,
    orb_range: Optional[dict] = None,
    prev_day_ohlc: Optional[dict] = None,
    st_period: int = 10,
    st_multiplier: float = 3.0,
    rsi_length: int = 14,
    adx_length: int = 14,
    atr_length: int = 14,
) -> dict:
    """Compute a unified indicator snapshot shared by paper trading, signals, screener, and backtesting."""
    df = _candles_to_df(candles)
    if df.empty:
        return {"valid": False, "bar_count": 0}
    record_db_query("compute_indicator_snapshot", result_bytes=len(str(candles).encode()))

    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    volume = df["Volume"]

    ema9 = ema(close, 9)
    ema20 = ema(close, 20)
    ema21 = ema(close, 21)
    sma20 = sma(close, 20)
    sma50 = sma(close, 50)
    sma200 = sma(close, 200)
    rsi_s = rsi(close, rsi_length)
    macd_line, macd_sig, macd_hist = macd(close)
    bb_u, bb_m, bb_l, bb_w, bb_sq = bollinger_bandwidth(close, 20, 2.0)
    atr_s = atr(high, low, close, atr_length)
    st_line, st_dir = supertrend(high, low, close, period=st_period, multiplier=st_multiplier)
    adx_s, di_p, di_m = adx(high, low, close, adx_length)
    vwap_s = vwap(high, low, close, volume)
    rvol_s = relative_volume(volume, 20)
    mfi_s = mfi(high, low, close, volume, 14)
    stoch_k, stoch_d = stoch(high, low, close, 14, 3)
    obv_s = obv(close, volume)

    idx = -1
    prev_idx = -2 if len(df) >= 2 else -1

    ltp = _safe_float(close.iloc[idx]) or 0.0
    prev_close = _safe_float(close.iloc[prev_idx]) or ltp
    calc_vwap = _safe_float(vwap_s.iloc[idx])
    eff_vwap = float(quote_vwap) if (quote_vwap and quote_vwap > 0) else (calc_vwap or ltp)

    ema9_val = _safe_float(ema9.iloc[idx])
    ema21_val = _safe_float(ema21.iloc[idx])
    prev_ema9 = _safe_float(ema9.iloc[prev_idx])
    prev_ema21 = _safe_float(ema21.iloc[prev_idx])

    macd_val = _safe_float(macd_line.iloc[idx])
    macd_sig_val = _safe_float(macd_sig.iloc[idx])
    prev_macd = _safe_float(macd_line.iloc[prev_idx])
    prev_macd_sig = _safe_float(macd_sig.iloc[prev_idx])

    st_dir_val = int(st_dir.iloc[idx]) if len(st_dir) else 0
    prev_st_dir = int(st_dir.iloc[prev_idx]) if len(st_dir) else st_dir_val

    obv_val = _safe_float(obv_s.iloc[idx])
    prev_obv = _safe_float(obv_s.iloc[prev_idx])
    obv_rising = (obv_val is not None and prev_obv is not None and obv_val > prev_obv)

    # Higher timeframe trend (defaults to 3x resampling of 5m -> 15m when enough bars exist)
    htf_bars = htf_candles if htf_candles else (resample_ohlcv(candles, 3) if len(candles) >= 27 else [])
    htf_trend = "neutral"
    htf_ema9 = None
    htf_ema21 = None
    if len(htf_bars) >= 5:
        htf_df = _candles_to_df(htf_bars)
        h_close = htf_df["Close"]
        h_e9 = _safe_float(ema(h_close, min(9, len(htf_df))).iloc[-1])
        h_e21 = _safe_float(ema(h_close, min(21, len(htf_df))).iloc[-1])
        h_last = _safe_float(h_close.iloc[-1]) or 0.0
        htf_ema9 = round(h_e9, 4) if h_e9 is not None else None
        htf_ema21 = round(h_e21, 4) if h_e21 is not None else None
        if h_e9 is not None and h_e21 is not None:
            if h_e9 > h_e21 and h_last >= h_e9 * 0.999:
                htf_trend = "bullish"
            elif h_e9 < h_e21 and h_last <= h_e9 * 1.001:
                htf_trend = "bearish"

    # CPR levels (from prev_day_ohlc if provided, otherwise approximate from prior window)
    cpr_levels = None
    if prev_day_ohlc and all(k in prev_day_ohlc for k in ("high", "low", "close")):
        cpr_levels = cpr(float(prev_day_ohlc["high"]), float(prev_day_ohlc["low"]), float(prev_day_ohlc["close"]))
    elif len(df) >= 20:
        prior = df.iloc[:-1]
        cpr_levels = cpr(float(prior["High"].max()), float(prior["Low"].min()), float(prior["Close"].iloc[-1]))

    atr_val = _safe_float(atr_s.iloc[idx])
    atr_pct = round((atr_val / ltp) * 100.0, 4) if (atr_val and ltp > 0) else None

    return {
        "valid": True,
        "bar_count": len(df),
        "timestamp": df["timestamp"].iloc[idx],
        "close": round(ltp, 4),
        "prev_close": round(prev_close, 4),
        "volume": _safe_float(volume.iloc[idx]) or 0.0,
        "vwap": round(eff_vwap, 4) if eff_vwap else None,
        "ema_9": round(ema9_val, 4) if ema9_val is not None else None,
        "ema_20": round(_safe_float(ema20.iloc[idx]), 4) if _safe_float(ema20.iloc[idx]) is not None else None,
        "ema_21": round(ema21_val, 4) if ema21_val is not None else None,
        "prev_ema_9": round(prev_ema9, 4) if prev_ema9 is not None else None,
        "prev_ema_21": round(prev_ema21, 4) if prev_ema21 is not None else None,
        "sma_20": round(_safe_float(sma20.iloc[idx]), 4) if _safe_float(sma20.iloc[idx]) is not None else None,
        "sma_50": round(_safe_float(sma50.iloc[idx]), 4) if _safe_float(sma50.iloc[idx]) is not None else None,
        "sma_200": round(_safe_float(sma200.iloc[idx]), 4) if _safe_float(sma200.iloc[idx]) is not None else None,
        "rsi_14": round(_safe_float(rsi_s.iloc[idx]), 2) if _safe_float(rsi_s.iloc[idx]) is not None else None,
        "prev_rsi_14": round(_safe_float(rsi_s.iloc[prev_idx]), 2) if _safe_float(rsi_s.iloc[prev_idx]) is not None else None,
        "macd": round(macd_val, 4) if macd_val is not None else None,
        "macd_signal": round(macd_sig_val, 4) if macd_sig_val is not None else None,
        "macd_hist": round(_safe_float(macd_hist.iloc[idx]), 4) if _safe_float(macd_hist.iloc[idx]) is not None else None,
        "prev_macd": round(prev_macd, 4) if prev_macd is not None else None,
        "prev_macd_signal": round(prev_macd_sig, 4) if prev_macd_sig is not None else None,
        "supertrend": round(_safe_float(st_line.iloc[idx]), 4) if _safe_float(st_line.iloc[idx]) is not None else None,
        "supertrend_dir": st_dir_val,
        "prev_supertrend_dir": prev_st_dir,
        "adx_14": round(_safe_float(adx_s.iloc[idx]), 2) if _safe_float(adx_s.iloc[idx]) is not None else None,
        "di_plus": round(_safe_float(di_p.iloc[idx]), 2) if _safe_float(di_p.iloc[idx]) is not None else None,
        "di_minus": round(_safe_float(di_m.iloc[idx]), 2) if _safe_float(di_m.iloc[idx]) is not None else None,
        "atr_14": round(atr_val, 4) if atr_val is not None else None,
        "atr_pct": atr_pct,
        "bb_upper": round(_safe_float(bb_u.iloc[idx]), 4) if _safe_float(bb_u.iloc[idx]) is not None else None,
        "bb_middle": round(_safe_float(bb_m.iloc[idx]), 4) if _safe_float(bb_m.iloc[idx]) is not None else None,
        "bb_lower": round(_safe_float(bb_l.iloc[idx]), 4) if _safe_float(bb_l.iloc[idx]) is not None else None,
        "bb_width_pct": round(_safe_float(bb_w.iloc[idx]), 4) if _safe_float(bb_w.iloc[idx]) is not None else None,
        "bb_squeeze": bool(bb_sq.iloc[idx]) if len(bb_sq) else False,
        "rvol": round(_safe_float(rvol_s.iloc[idx]), 2) if _safe_float(rvol_s.iloc[idx]) is not None else None,
        "mfi_14": round(_safe_float(mfi_s.iloc[idx]), 2) if _safe_float(mfi_s.iloc[idx]) is not None else None,
        "stoch_k": round(_safe_float(stoch_k.iloc[idx]), 2) if _safe_float(stoch_k.iloc[idx]) is not None else None,
        "stoch_d": round(_safe_float(stoch_d.iloc[idx]), 2) if _safe_float(stoch_d.iloc[idx]) is not None else None,
        "obv": round(obv_val, 2) if obv_val is not None else None,
        "obv_rising": obv_rising,
        "htf_trend": htf_trend,
        "htf_ema_9": htf_ema9,
        "htf_ema_21": htf_ema21,
        "cpr": cpr_levels,
        "orb": orb_range or {},
    }
