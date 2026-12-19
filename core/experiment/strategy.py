"""Frozen Stage 2 entry rules for the paper-trading experiment.

Ten indicators from ``core/indicators.py`` are evaluated on completed
five-minute bars.  History across sessions is used for rolling indicators;
session VWAP is computed only from today's completed bars, and the entry
trigger compares the latest close with the prior three highs from the same
session.  No intrabar/forming-bar data is read and the signal bar's close is
never used as the fill price by the execution engine.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence

import pandas as pd

from core.indicators import (
    adx,
    atr,
    bollinger_bands,
    ema,
    macd,
    obv,
    rsi,
    sma,
    stoch,
    vwap,
)
from core.trader_core.calendar import IST

from .bars import Bar

STRATEGY_VERSION = "exp-v1"
ENTRY_WINDOW_START = time(9, 30)
ENTRY_WINDOW_END = time(14, 55)


@dataclass(frozen=True)
class StrategyConfig:
    version: str = STRATEGY_VERSION
    ema_fast: int = 9
    ema_slow: int = 21
    sma_length: int = 50
    adx_length: int = 14
    adx_min: float = 20.0
    rsi_length: int = 14
    rsi_min: float = 50.0
    rsi_max: float = 70.0
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    stoch_k: int = 14
    stoch_d: int = 3
    stoch_max_k: float = 80.0
    obv_lookback: int = 5
    bollinger_length: int = 20
    bollinger_std: float = 2.0
    atr_length: int = 14
    trigger_lookback: int = 3
    min_secondary_passes: int = 2

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "ema_fast": self.ema_fast,
            "ema_slow": self.ema_slow,
            "sma_length": self.sma_length,
            "adx_length": self.adx_length,
            "adx_min": self.adx_min,
            "rsi_length": self.rsi_length,
            "rsi_min": self.rsi_min,
            "rsi_max": self.rsi_max,
            "macd_fast": self.macd_fast,
            "macd_slow": self.macd_slow,
            "macd_signal": self.macd_signal,
            "stoch_k": self.stoch_k,
            "stoch_d": self.stoch_d,
            "stoch_max_k": self.stoch_max_k,
            "obv_lookback": self.obv_lookback,
            "bollinger_length": self.bollinger_length,
            "bollinger_std": self.bollinger_std,
            "atr_length": self.atr_length,
            "trigger_lookback": self.trigger_lookback,
            "min_secondary_passes": self.min_secondary_passes,
        }


DEFAULT_STRATEGY = StrategyConfig()


def _to_ist(value: datetime) -> datetime:
    return value.replace(tzinfo=IST) if value.tzinfo is None else value.astimezone(IST)


def _float_or_none(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


@dataclass
class SignalEvaluation:
    symbol: str
    bar_start: str
    bar_end: str
    strategy_version: str
    qualified: bool
    close: float
    atr: Optional[float]
    indicators: Dict[str, Optional[float]] = field(default_factory=dict)
    checks: Dict[str, bool] = field(default_factory=dict)
    missing_inputs: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    trigger_high: Optional[float] = None
    trigger_pass: bool = False
    indicator_values: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "bar_start": self.bar_start,
            "bar_end": self.bar_end,
            "strategy_version": self.strategy_version,
            "qualified": self.qualified,
            "close": self.close,
            "atr": self.atr,
            "trigger_high": self.trigger_high,
            "trigger_pass": self.trigger_pass,
            "indicators": self.indicators,
            "checks": self.checks,
            "missing_inputs": self.missing_inputs,
            "reasons": self.reasons,
        }


class StrategyEvaluator:
    """Stateless, deterministic implementation of the frozen entry rules."""

    def __init__(self, config: Optional[StrategyConfig] = None) -> None:
        self.config = config or DEFAULT_STRATEGY

    @staticmethod
    def in_entry_window(bar_end: datetime) -> bool:
        current = _to_ist(bar_end)
        return ENTRY_WINDOW_START <= current.time() <= ENTRY_WINDOW_END

    def evaluate(
        self,
        symbol: str,
        bars: Sequence[Bar],
        *,
        session_date: Optional[date] = None,
    ) -> Optional[SignalEvaluation]:
        """Evaluate the latest completed bar for one symbol.

        Returns ``None`` if there are no bars.  Callers must pass completed
        bars only; the evaluator never looks past the final bar.
        """
        ordered = sorted((b for b in bars if b.is_complete and
                          (session_date is None or b.start.date() <= session_date)),
                         key=lambda b: b.start)
        if not ordered:
            return None
        cfg = self.config
        latest = ordered[-1]
        latest_date = latest.start.astimezone(IST).date() if latest.start.tzinfo else latest.start.date()
        day = session_date or latest_date

        close = pd.Series([float(b.close) for b in ordered], dtype=float)
        high = pd.Series([float(b.high) for b in ordered], dtype=float)
        low = pd.Series([float(b.low) for b in ordered], dtype=float)
        volume = pd.Series([float(b.volume) for b in ordered], dtype=float)

        ema_fast = ema(close, cfg.ema_fast)
        ema_slow = ema(close, cfg.ema_slow)
        sma_val = sma(close, cfg.sma_length)
        adx_val, _, _ = adx(high, low, close, cfg.adx_length)
        rsi_val = rsi(close, cfg.rsi_length)
        _, _, macd_hist = macd(close, cfg.macd_fast, cfg.macd_slow, cfg.macd_signal)
        stoch_k, stoch_d = stoch(high, low, close, cfg.stoch_k, cfg.stoch_d)
        obv_val = obv(close, volume)
        bb_upper, _, _ = bollinger_bands(close, cfg.bollinger_length, cfg.bollinger_std)
        atr_val = atr(high, low, close, cfg.atr_length)

        session_mask = [b.start.date() == day for b in ordered]
        if any(session_mask):
            today_high = high[[i for i, flag in enumerate(session_mask) if flag]].reset_index(drop=True)
            today_low = low[[i for i, flag in enumerate(session_mask) if flag]].reset_index(drop=True)
            today_close = close[[i for i, flag in enumerate(session_mask) if flag]].reset_index(drop=True)
            today_volume = volume[[i for i, flag in enumerate(session_mask) if flag]].reset_index(drop=True)
            vwap_val = vwap(today_high, today_low, today_close, today_volume).iloc[-1]
        else:
            vwap_val = float("nan")

        def last(series: pd.Series, offset: int = 0) -> Optional[float]:
            idx = len(series) - 1 - offset
            if idx < 0:
                return None
            return _float_or_none(series.iloc[idx])

        close_val = _float_or_none(close.iloc[-1])
        assert close_val is not None
        ema_fast_v = last(ema_fast)
        ema_slow_v = last(ema_slow)
        sma_v = last(sma_val)
        adx_v = last(adx_val)
        rsi_v = last(rsi_val)
        hist_v = last(macd_hist)
        hist_prev_v = last(macd_hist, 1)
        k_v = last(stoch_k)
        d_v = last(stoch_d)
        obv_v = last(obv_val)
        obv_prev_v = last(obv_val, cfg.obv_lookback)
        bb_up_v = last(bb_upper)
        atr_v = last(atr_val)
        vwap_v = _float_or_none(vwap_val)

        session_bars = [b for b in ordered if b.start.date() == day]
        trigger_bars = session_bars[-(cfg.trigger_lookback + 1):-1]
        trigger_high = (
            max(float(b.high) for b in trigger_bars)
            if len(trigger_bars) >= cfg.trigger_lookback
            else None
        )

        indicators: Dict[str, Optional[float]] = {
            "ema9": ema_fast_v,
            "ema21": ema_slow_v,
            "sma50": sma_v,
            "session_vwap": vwap_v,
            "adx14": adx_v,
            "rsi14": rsi_v,
            "macd_hist": hist_v,
            "macd_hist_prev": hist_prev_v,
            "stoch_k": k_v,
            "stoch_d": d_v,
            "obv": obv_v,
            "obv_5_ago": obv_prev_v,
            "bollinger_upper": bb_up_v,
            "atr14": atr_v,
            "close": close_val,
            "trigger_high_prev3": trigger_high,
        }

        missing: List[str] = []
        checks: Dict[str, bool] = {}

        def require(name: str, value: Optional[float]) -> Optional[float]:
            if value is None:
                missing.append(name)
            return value

        checks["ema_9_above_21"] = (
            require("ema9", ema_fast_v) is not None
            and require("ema21", ema_slow_v) is not None
            and ema_fast_v > ema_slow_v  # type: ignore[operator]
        )
        checks["close_above_sma50"] = (
            require("sma50", sma_v) is not None and close_val > sma_v  # type: ignore[operator]
        )
        checks["close_above_vwap"] = (
            require("session_vwap", vwap_v) is not None and close_val > vwap_v  # type: ignore[operator]
        )
        checks["adx_at_least_20"] = (
            require("adx14", adx_v) is not None and adx_v >= cfg.adx_min  # type: ignore[operator]
        )

        rsi_ok = rsi_v is not None and cfg.rsi_min <= rsi_v <= cfg.rsi_max
        if rsi_v is None:
            missing.append("rsi14")
        macd_ok = hist_v is not None and hist_prev_v is not None and hist_v > 0 and hist_v > hist_prev_v
        if hist_v is None:
            missing.append("macd_hist")
        if hist_prev_v is None:
            missing.append("macd_hist_prev")
        stoch_ok = k_v is not None and d_v is not None and k_v > d_v and k_v < cfg.stoch_max_k
        if k_v is None:
            missing.append("stoch_k")
        if d_v is None:
            missing.append("stoch_d")
        checks["rsi_50_to_70"] = rsi_ok
        checks["macd_hist_positive_rising"] = macd_ok
        checks["stoch_k_above_d_below_80"] = stoch_ok
        secondary_passes = sum(1 for flag in (rsi_ok, macd_ok, stoch_ok) if flag)
        checks["two_of_rsi_macd_stoch"] = secondary_passes >= cfg.min_secondary_passes

        checks["obv_rising_vs_5_ago"] = (
            require("obv", obv_v) is not None
            and require("obv_5_ago", obv_prev_v) is not None
            and obv_v > obv_prev_v  # type: ignore[operator]
        )
        checks["close_at_or_below_upper_band"] = (
            require("bollinger_upper", bb_up_v) is not None and close_val <= bb_up_v  # type: ignore[operator]
        )
        checks["atr_positive_finite"] = (
            require("atr14", atr_v) is not None and atr_v > 0  # type: ignore[operator]
        )
        if trigger_high is None:
            missing.append("trigger_bars")
            checks["trigger_above_prior_3_highs"] = False
        else:
            checks["trigger_above_prior_3_highs"] = close_val > trigger_high

        votes = {"rsi_50_to_70", "macd_hist_positive_rising", "stoch_k_above_d_below_80"}
        reasons = [name for name, ok in checks.items() if not ok and name not in votes]
        for name in missing:
            reason = "missing_input:%s" % name
            if reason not in reasons:
                reasons.append(reason)
        qualified = not reasons
        rounded_indicators = {
            key: (round(value, 6) if value is not None else None)
            for key, value in indicators.items()
        }
        return SignalEvaluation(
            symbol=str(symbol).upper().replace(".NS", "").replace(".BO", "").strip(),
            bar_start=latest.start.isoformat(),
            bar_end=latest.end.isoformat(),
            strategy_version=cfg.version,
            qualified=bool(qualified),
            close=close_val,
            atr=atr_v,
            indicators=rounded_indicators,
            checks=checks,
            missing_inputs=sorted(set(missing)),
            reasons=reasons,
            trigger_high=trigger_high,
            trigger_pass=checks["trigger_above_prior_3_highs"],
            indicator_values={k: v for k, v in indicators.items() if v is not None},
        )


def evaluate_entry(
    symbol: str,
    bars: Sequence[Bar],
    config: Optional[StrategyConfig] = None,
    *,
    session_date: Optional[date] = None,
) -> Optional[SignalEvaluation]:
    return StrategyEvaluator(config).evaluate(symbol, bars, session_date=session_date)
