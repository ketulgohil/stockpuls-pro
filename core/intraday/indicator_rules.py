"""Shared indicator-driven strategy rule engine, market regime detector, and exit evaluator.

This module is the single source of truth used by:
- Automated paper trading (PaperTrialDesk)
- Historical backtesting (backtest_indicator_strategy)
- Stock screening and signal scoring

All example strategy templates are fully configurable (conditions, weights,
thresholds, timeframes, exits, stop-loss, trailing stop, and mode).
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

MARKET_REGIMES = (
    "STRONG_BULLISH_TREND",
    "STRONG_BEARISH_TREND",
    "SIDEWAYS",
    "LOW_VOL_CONSOLIDATION",
    "HIGH_VOL_BREAKOUT",
    "HIGH_VOLATILITY",
    "CONFLICTING",
    "INSUFFICIENT_DATA",
)

SELECTION_MODES = ("fixed", "multi", "regime_auto")

# Human-readable catalog exposed to the strategy builder UI and API.
CONDITION_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "price_vs_vwap",
        "label": "Price vs VWAP",
        "category": "trend",
        "indicators": ["close", "vwap"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 15,
        "description": "LONG: close > VWAP. SHORT: close < VWAP.",
    },
    {
        "id": "ema_9_21_trend",
        "label": "EMA 9 / EMA 21 Trend",
        "category": "trend",
        "indicators": ["ema_9", "ema_21"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 15,
        "description": "LONG: EMA 9 > EMA 21. SHORT: EMA 9 < EMA 21.",
    },
    {
        "id": "price_above_ema_9",
        "label": "Price vs EMA 9",
        "category": "trend",
        "indicators": ["close", "ema_9"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 10,
        "description": "LONG: close > EMA 9. SHORT: close < EMA 9.",
    },
    {
        "id": "rsi_momentum",
        "label": "RSI 14 Momentum Band",
        "category": "momentum",
        "indicators": ["rsi_14"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 15,
        "params": {"long_min": 55.0, "long_max": 70.0, "short_min": 30.0, "short_max": 45.0},
        "description": "LONG: RSI within [long_min, long_max]. SHORT: within [short_min, short_max].",
    },
    {
        "id": "rsi_mean_reversion",
        "label": "RSI Mean Reversion Zone",
        "category": "mean_reversion",
        "indicators": ["rsi_14"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 25,
        "params": {"oversold": 32.0, "overbought": 68.0},
        "description": "LONG: RSI <= oversold. SHORT: RSI >= overbought.",
    },
    {
        "id": "supertrend",
        "label": "Supertrend Direction",
        "category": "trend",
        "indicators": ["supertrend", "supertrend_dir"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 15,
        "description": "LONG: Supertrend bullish (+1). SHORT: bearish (-1).",
    },
    {
        "id": "adx_strength",
        "label": "ADX Trend Strength",
        "category": "trend_strength",
        "indicators": ["adx_14"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 10,
        "params": {"min_adx": 25.0},
        "description": "ADX >= min_adx confirms a trending market.",
    },
    {
        "id": "relative_volume",
        "label": "Relative Volume (RVOL)",
        "category": "volume",
        "indicators": ["rvol"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 10,
        "params": {"min_rvol": 1.5},
        "description": "Current bar volume >= min_rvol x 20-bar average.",
    },
    {
        "id": "macd_alignment",
        "label": "MACD Line vs Signal",
        "category": "momentum",
        "indicators": ["macd", "macd_signal", "macd_hist"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 10,
        "description": "LONG: MACD > Signal. SHORT: MACD < Signal.",
    },
    {
        "id": "htf_trend",
        "label": "Higher-Timeframe Trend",
        "category": "mtf",
        "indicators": ["htf_trend", "htf_ema_9", "htf_ema_21"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 10,
        "description": "Confirms alignment with 15m higher-timeframe EMA 9/21 trend.",
    },
    {
        "id": "bb_squeeze",
        "label": "Bollinger Band Squeeze",
        "category": "volatility",
        "indicators": ["bb_upper", "bb_middle", "bb_lower", "bb_width_pct", "bb_squeeze"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 25,
        "description": "Low-volatility squeeze or breakout beyond upper/lower band.",
    },
    {
        "id": "bb_mean_reversion",
        "label": "Bollinger Band Reversion",
        "category": "mean_reversion",
        "indicators": ["close", "bb_lower", "bb_upper"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 30,
        "description": "LONG: close <= BB lower. SHORT: close >= BB upper.",
    },
    {
        "id": "cpr_breakout",
        "label": "CPR Breakout",
        "category": "levels",
        "indicators": ["cpr", "close"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 25,
        "description": "LONG: close > CPR TC. SHORT: close < CPR BC.",
    },
    {
        "id": "mfi_flow",
        "label": "MFI Money Flow",
        "category": "volume",
        "indicators": ["mfi_14"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 10,
        "params": {"long_min": 50.0, "short_max": 50.0},
        "description": "LONG: MFI >= long_min. SHORT: MFI <= short_max.",
    },
    {
        "id": "stoch_momentum",
        "label": "Stochastic %K vs %D",
        "category": "momentum",
        "indicators": ["stoch_k", "stoch_d"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 10,
        "description": "LONG: %K > %D. SHORT: %K < %D.",
    },
    {
        "id": "obv_trend",
        "label": "OBV Rising/Falling",
        "category": "volume",
        "indicators": ["obv", "obv_rising"],
        "directions": ["LONG", "SHORT"],
        "default_weight": 10,
        "description": "LONG: OBV rising. SHORT: OBV falling.",
    },
]

EXIT_CONDITION_CATALOG: List[Dict[str, str]] = [
    {"id": "ema_crossover", "label": "EMA 9/21 reversal crossover"},
    {"id": "supertrend_reversal", "label": "Supertrend direction flip"},
    {"id": "vwap_breach", "label": "VWAP breakdown / breakout against position"},
    {"id": "rsi_deterioration", "label": "RSI momentum deterioration"},
    {"id": "macd_reversal", "label": "MACD signal reversal"},
    {"id": "htf_reversal", "label": "Higher-timeframe trend reversal"},
    {"id": "regime_change", "label": "Market regime turns against position"},
    {"id": "alignment_decay", "label": "Alignment score falls below exit threshold"},
    {"id": "max_holding", "label": "Maximum holding period exceeded"},
]

REGIME_STRATEGY_MAP: Dict[str, List[str]] = {
    "STRONG_BULLISH_TREND": ["vwap_ema_trend", "supertrend_trend", "mtf_trend", "rsi_macd_momentum"],
    "STRONG_BEARISH_TREND": ["vwap_ema_trend", "supertrend_trend", "mtf_trend", "rsi_macd_momentum"],
    "SIDEWAYS": ["mean_reversion_bb"],
    "LOW_VOL_CONSOLIDATION": ["bb_squeeze_breakout"],
    "HIGH_VOL_BREAKOUT": ["volume_breakout", "cpr_breakout", "bb_squeeze_breakout"],
    "HIGH_VOLATILITY": [],
    "CONFLICTING": [],
    "INSUFFICIENT_DATA": [],
}

DEFAULT_STRATEGY_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "vwap_ema_trend": {
        "strategy_id": "vwap_ema_trend",
        "label": "VWAP + EMA + Supertrend Trend",
        "version": 1,
        "enabled": True,
        "mode": "shadow",
        "direction": "LONG",
        "timeframe": "5m",
        "htf_timeframe": "15m",
        "min_alignment_score": 80,
        "exit_alignment_threshold": 40,
        "entry_conditions": [
            {"id": "price_vs_vwap", "enabled": True, "weight": 15, "params": {}},
            {"id": "ema_9_21_trend", "enabled": True, "weight": 15, "params": {}},
            {"id": "rsi_momentum", "enabled": True, "weight": 15, "params": {"long_min": 55.0, "long_max": 70.0, "short_min": 30.0, "short_max": 45.0}},
            {"id": "supertrend", "enabled": True, "weight": 15, "params": {}},
            {"id": "adx_strength", "enabled": True, "weight": 10, "params": {"min_adx": 25.0}},
            {"id": "relative_volume", "enabled": True, "weight": 15, "params": {"min_rvol": 1.5}},
            {"id": "htf_trend", "enabled": True, "weight": 15, "params": {}},
        ],
        "exit_conditions": ["supertrend_reversal", "ema_crossover", "vwap_breach", "htf_reversal", "max_holding"],
        "stop_loss_type": "atr",
        "stop_loss_atr_mult": 1.5,
        "reward_risk": 2.0,
        "trailing_stop_enabled": True,
        "trailing_stop_atr_mult": 2.0,
        "max_holding_minutes": 180,
        "risk_per_trade_pct": 1.0,
        "max_positions": 3,
        "max_trades_per_day": 5,
    },
    "supertrend_trend": {
        "strategy_id": "supertrend_trend",
        "label": "Supertrend + ADX + RVOL",
        "version": 1,
        "enabled": True,
        "mode": "shadow",
        "direction": "LONG",
        "timeframe": "5m",
        "htf_timeframe": "15m",
        "min_alignment_score": 75,
        "exit_alignment_threshold": 35,
        "entry_conditions": [
            {"id": "supertrend", "enabled": True, "weight": 40, "params": {}},
            {"id": "adx_strength", "enabled": True, "weight": 25, "params": {"min_adx": 22.0}},
            {"id": "relative_volume", "enabled": True, "weight": 20, "params": {"min_rvol": 1.3}},
            {"id": "htf_trend", "enabled": True, "weight": 15, "params": {}},
        ],
        "exit_conditions": ["supertrend_reversal", "regime_change"],
        "stop_loss_type": "atr",
        "stop_loss_atr_mult": 1.5,
        "reward_risk": 2.2,
        "trailing_stop_enabled": True,
        "trailing_stop_atr_mult": 2.0,
        "max_holding_minutes": 240,
        "risk_per_trade_pct": 1.0,
        "max_positions": 3,
        "max_trades_per_day": 4,
    },
    "rsi_macd_momentum": {
        "strategy_id": "rsi_macd_momentum",
        "label": "RSI + MACD Momentum",
        "version": 1,
        "enabled": True,
        "mode": "shadow",
        "direction": "LONG",
        "timeframe": "5m",
        "htf_timeframe": "15m",
        "min_alignment_score": 75,
        "exit_alignment_threshold": 35,
        "entry_conditions": [
            {"id": "rsi_momentum", "enabled": True, "weight": 30, "params": {"long_min": 52.0, "long_max": 72.0, "short_min": 28.0, "short_max": 48.0}},
            {"id": "macd_alignment", "enabled": True, "weight": 35, "params": {}},
            {"id": "ema_9_21_trend", "enabled": True, "weight": 20, "params": {}},
            {"id": "mfi_flow", "enabled": True, "weight": 15, "params": {"long_min": 50.0, "short_max": 50.0}},
        ],
        "exit_conditions": ["macd_reversal", "rsi_deterioration", "ema_crossover"],
        "stop_loss_type": "atr",
        "stop_loss_atr_mult": 1.5,
        "reward_risk": 2.0,
        "trailing_stop_enabled": True,
        "trailing_stop_atr_mult": 2.0,
        "max_holding_minutes": 150,
        "risk_per_trade_pct": 0.75,
        "max_positions": 2,
        "max_trades_per_day": 4,
    },
    "bb_squeeze_breakout": {
        "strategy_id": "bb_squeeze_breakout",
        "label": "Bollinger Band Squeeze Breakout",
        "version": 1,
        "enabled": True,
        "mode": "shadow",
        "direction": "LONG",
        "timeframe": "5m",
        "htf_timeframe": "15m",
        "min_alignment_score": 75,
        "exit_alignment_threshold": 35,
        "entry_conditions": [
            {"id": "bb_squeeze", "enabled": True, "weight": 35, "params": {}},
            {"id": "relative_volume", "enabled": True, "weight": 25, "params": {"min_rvol": 1.5}},
            {"id": "ema_9_21_trend", "enabled": True, "weight": 20, "params": {}},
            {"id": "obv_trend", "enabled": True, "weight": 20, "params": {}},
        ],
        "exit_conditions": ["vwap_breach", "ema_crossover", "max_holding"],
        "stop_loss_type": "atr",
        "stop_loss_atr_mult": 1.4,
        "reward_risk": 2.5,
        "trailing_stop_enabled": True,
        "trailing_stop_atr_mult": 1.8,
        "max_holding_minutes": 180,
        "risk_per_trade_pct": 0.75,
        "max_positions": 2,
        "max_trades_per_day": 3,
    },
    "mean_reversion_bb": {
        "strategy_id": "mean_reversion_bb",
        "label": "Mean Reversion (BB + RSI)",
        "version": 1,
        "enabled": True,
        "mode": "shadow",
        "direction": "LONG",
        "timeframe": "5m",
        "htf_timeframe": "15m",
        "min_alignment_score": 70,
        "exit_alignment_threshold": 30,
        "entry_conditions": [
            {"id": "bb_mean_reversion", "enabled": True, "weight": 45, "params": {}},
            {"id": "rsi_mean_reversion", "enabled": True, "weight": 35, "params": {"oversold": 32.0, "overbought": 68.0}},
            {"id": "stoch_momentum", "enabled": True, "weight": 20, "params": {}},
        ],
        "exit_conditions": ["max_holding", "regime_change"],
        "stop_loss_type": "atr",
        "stop_loss_atr_mult": 1.5,
        "reward_risk": 1.8,
        "trailing_stop_enabled": False,
        "trailing_stop_atr_mult": 2.0,
        "max_holding_minutes": 120,
        "risk_per_trade_pct": 0.5,
        "max_positions": 2,
        "max_trades_per_day": 3,
    },
    "cpr_breakout": {
        "strategy_id": "cpr_breakout",
        "label": "CPR Breakout + Volume",
        "version": 1,
        "enabled": True,
        "mode": "shadow",
        "direction": "LONG",
        "timeframe": "5m",
        "htf_timeframe": "15m",
        "min_alignment_score": 75,
        "exit_alignment_threshold": 35,
        "entry_conditions": [
            {"id": "cpr_breakout", "enabled": True, "weight": 40, "params": {}},
            {"id": "price_vs_vwap", "enabled": True, "weight": 20, "params": {}},
            {"id": "relative_volume", "enabled": True, "weight": 25, "params": {"min_rvol": 1.4}},
            {"id": "supertrend", "enabled": True, "weight": 15, "params": {}},
        ],
        "exit_conditions": ["vwap_breach", "supertrend_reversal", "max_holding"],
        "stop_loss_type": "atr",
        "stop_loss_atr_mult": 1.5,
        "reward_risk": 2.2,
        "trailing_stop_enabled": True,
        "trailing_stop_atr_mult": 2.0,
        "max_holding_minutes": 180,
        "risk_per_trade_pct": 0.75,
        "max_positions": 2,
        "max_trades_per_day": 3,
    },
    "volume_breakout": {
        "strategy_id": "volume_breakout",
        "label": "Volume Breakout + Trend",
        "version": 1,
        "enabled": True,
        "mode": "shadow",
        "direction": "LONG",
        "timeframe": "5m",
        "htf_timeframe": "15m",
        "min_alignment_score": 75,
        "exit_alignment_threshold": 35,
        "entry_conditions": [
            {"id": "relative_volume", "enabled": True, "weight": 35, "params": {"min_rvol": 1.8}},
            {"id": "price_vs_vwap", "enabled": True, "weight": 20, "params": {}},
            {"id": "price_above_ema_9", "enabled": True, "weight": 15, "params": {}},
            {"id": "obv_trend", "enabled": True, "weight": 15, "params": {}},
            {"id": "supertrend", "enabled": True, "weight": 15, "params": {}},
        ],
        "exit_conditions": ["supertrend_reversal", "vwap_breach", "max_holding"],
        "stop_loss_type": "atr",
        "stop_loss_atr_mult": 1.5,
        "reward_risk": 2.2,
        "trailing_stop_enabled": True,
        "trailing_stop_atr_mult": 2.0,
        "max_holding_minutes": 180,
        "risk_per_trade_pct": 0.75,
        "max_positions": 2,
        "max_trades_per_day": 4,
    },
    "mtf_trend": {
        "strategy_id": "mtf_trend",
        "label": "Multi-Timeframe Trend Alignment",
        "version": 1,
        "enabled": True,
        "mode": "shadow",
        "direction": "LONG",
        "timeframe": "5m",
        "htf_timeframe": "15m",
        "min_alignment_score": 80,
        "exit_alignment_threshold": 40,
        "entry_conditions": [
            {"id": "htf_trend", "enabled": True, "weight": 30, "params": {}},
            {"id": "ema_9_21_trend", "enabled": True, "weight": 20, "params": {}},
            {"id": "supertrend", "enabled": True, "weight": 20, "params": {}},
            {"id": "adx_strength", "enabled": True, "weight": 15, "params": {"min_adx": 22.0}},
            {"id": "price_vs_vwap", "enabled": True, "weight": 15, "params": {}},
        ],
        "exit_conditions": ["htf_reversal", "supertrend_reversal", "ema_crossover"],
        "stop_loss_type": "atr",
        "stop_loss_atr_mult": 1.6,
        "reward_risk": 2.4,
        "trailing_stop_enabled": True,
        "trailing_stop_atr_mult": 2.2,
        "max_holding_minutes": 240,
        "risk_per_trade_pct": 1.0,
        "max_positions": 3,
        "max_trades_per_day": 4,
    },
}


def default_strategy_configs() -> Dict[str, Dict[str, Any]]:
    return copy.deepcopy(DEFAULT_STRATEGY_TEMPLATES)


REGIME_CLASSIFIER_VERSION = "regime_v2"


def _build_regime_snapshot(
    *,
    regime: str,
    heuristic_score: float,
    reasons: List[str],
    feature_values: Dict[str, Any],
    missing_features: List[str],
    trend_strength: str,
    volatility_state: str,
    data_quality: str,
    scope: str = "instrument",
    instrument_id: Optional[str] = None,
    timeframe: Optional[str] = None,
    as_of: Optional[str] = None,
    previous_regime: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "regime": regime,
        "confidence": heuristic_score,
        "heuristic_score": heuristic_score,
        "recommended_strategies": list(REGIME_STRATEGY_MAP.get(regime, [])),
        "reasons": reasons,
        "classifier_version": REGIME_CLASSIFIER_VERSION,
        "scope": scope,
        "instrument_id": instrument_id,
        "timeframe": timeframe,
        "as_of": as_of,
        "trend_strength": trend_strength,
        "volatility_state": volatility_state,
        "feature_values": feature_values,
        "missing_features": missing_features,
        "data_quality": data_quality,
        "previous_regime": previous_regime,
    }


def detect_market_regime(
    snapshot: Dict[str, Any],
    *,
    scope: str = "instrument",
    instrument_id: Optional[str] = None,
    timeframe: Optional[str] = None,
    as_of: Optional[str] = None,
    previous_regime: Optional[str] = None,
    require_confirm: bool = False,
    confirmed: bool = True,
) -> Dict[str, Any]:
    """Classify the current market regime from a unified indicator snapshot.

    Returns both legacy fields (``regime``, ``confidence``, ``recommended_strategies``,
    ``reasons``) and structured v2 evidence fields. ``heuristic_score`` is an
    uncalibrated rule score, not a probability.
    """
    resolved_as_of = as_of or (snapshot.get("as_of") if isinstance(snapshot, dict) else None)
    if not snapshot or not snapshot.get("valid") or (snapshot.get("bar_count") or 0) < 15:
        return _build_regime_snapshot(
            regime="INSUFFICIENT_DATA",
            heuristic_score=0.0,
            reasons=["Fewer than 15 completed bars available"],
            feature_values={},
            missing_features=["adx_14", "atr_pct", "rvol", "supertrend_dir", "ema_9", "ema_21", "vwap", "htf_trend"],
            trend_strength="unknown",
            volatility_state="unknown",
            data_quality="insufficient",
            scope=scope,
            instrument_id=instrument_id,
            timeframe=timeframe,
            as_of=resolved_as_of,
            previous_regime=previous_regime,
        )

    adx_val = snapshot.get("adx_14")
    atr_pct_raw = snapshot.get("atr_pct")
    rvol_raw = snapshot.get("rvol")
    st_dir_raw = snapshot.get("supertrend_dir")
    ema9 = snapshot.get("ema_9")
    ema21 = snapshot.get("ema_21")
    close = snapshot.get("close")
    vwap_raw = snapshot.get("vwap")
    bb_squeeze = bool(snapshot.get("bb_squeeze"))
    htf_raw = snapshot.get("htf_trend")

    tracked_inputs = {
        "adx_14": adx_val,
        "atr_pct": atr_pct_raw,
        "rvol": rvol_raw,
        "supertrend_dir": st_dir_raw,
        "ema_9": ema9,
        "ema_21": ema21,
        "vwap": vwap_raw,
        "htf_trend": htf_raw,
    }
    missing_features = [k for k, v in tracked_inputs.items() if v is None]
    feature_values = {
        "close": close,
        "adx_14": adx_val,
        "atr_pct": atr_pct_raw,
        "rvol": rvol_raw,
        "supertrend_dir": st_dir_raw,
        "ema_9": ema9,
        "ema_21": ema21,
        "vwap": vwap_raw,
        "bb_squeeze": bb_squeeze,
        "htf_trend": htf_raw,
    }
    data_quality = "partial" if missing_features else "ok"

    atr_pct = float(atr_pct_raw) if atr_pct_raw is not None else 0.0
    rvol = float(rvol_raw) if rvol_raw is not None else 0.0
    st_dir = st_dir_raw or 0
    close_val = float(close) if close is not None else 0.0
    vwap = float(vwap_raw) if vwap_raw is not None else close_val
    htf = htf_raw or "neutral"

    if atr_pct_raw is None:
        volatility_state = "unknown"
    elif atr_pct >= 2.5:
        volatility_state = "high"
    elif bb_squeeze or atr_pct <= 0.6:
        volatility_state = "low"
    else:
        volatility_state = "normal"

    if adx_val is None:
        trend_strength = "unknown"
    elif adx_val >= 22:
        trend_strength = "strong"
    elif adx_val < 20:
        trend_strength = "weak"
    else:
        trend_strength = "moderate"

    def _finish(regime: str, score: float, reasons: List[str]) -> Dict[str, Any]:
        final_regime = regime
        final_reasons = list(reasons)
        if (
            require_confirm
            and not confirmed
            and previous_regime
            and previous_regime in REGIME_STRATEGY_MAP
            and regime != previous_regime
        ):
            final_regime = previous_regime
            final_reasons.append(f"Transition to {regime} pending confirmation; holding {previous_regime}")
        return _build_regime_snapshot(
            regime=final_regime,
            heuristic_score=score,
            reasons=final_reasons,
            feature_values=feature_values,
            missing_features=missing_features,
            trend_strength=trend_strength,
            volatility_state=volatility_state,
            data_quality=data_quality,
            scope=scope,
            instrument_id=instrument_id,
            timeframe=timeframe,
            as_of=resolved_as_of,
            previous_regime=previous_regime,
        )

    if atr_pct >= 2.5:
        return _finish("HIGH_VOLATILITY", 0.8, [f"Elevated ATR ({atr_pct:.2f}% of price)"])

    if bb_squeeze and rvol >= 1.5:
        return _finish("HIGH_VOL_BREAKOUT", 0.78, [f"Bollinger squeeze with RVOL {rvol:.2f}x"])

    if bb_squeeze and (adx_val is None or adx_val < 20):
        return _finish("LOW_VOL_CONSOLIDATION", 0.75, ["Bollinger Band squeeze with weak ADX"])

    bullish_votes = sum([
        bool(ema9 is not None and ema21 is not None and ema9 > ema21),
        st_dir == 1,
        bool(vwap and close_val > vwap),
        htf == "bullish",
    ])
    bearish_votes = sum([
        bool(ema9 is not None and ema21 is not None and ema9 < ema21),
        st_dir == -1,
        bool(vwap and close_val < vwap),
        htf == "bearish",
    ])

    if adx_val is not None and adx_val >= 22:
        if bullish_votes >= 3:
            return _finish(
                "STRONG_BULLISH_TREND",
                min(0.95, 0.55 + bullish_votes * 0.1),
                [f"ADX {adx_val:.1f}, {bullish_votes}/4 bullish trend signals"],
            )
        if bearish_votes >= 3:
            return _finish(
                "STRONG_BEARISH_TREND",
                min(0.95, 0.55 + bearish_votes * 0.1),
                [f"ADX {adx_val:.1f}, {bearish_votes}/4 bearish trend signals"],
            )

    if adx_val is not None and adx_val < 20:
        return _finish("SIDEWAYS", 0.7, [f"Weak trend strength (ADX {adx_val:.1f})"])

    return _finish("CONFLICTING", 0.5, [f"Mixed signals (bull={bullish_votes}, bear={bearish_votes})"])


def _eval_condition(
    cond_id: str,
    snapshot: Dict[str, Any],
    direction: str,
    params: Dict[str, Any],
) -> Tuple[bool, str]:
    close = snapshot.get("close")
    vwap = snapshot.get("vwap")
    ema9 = snapshot.get("ema_9")
    ema21 = snapshot.get("ema_21")
    rsi = snapshot.get("rsi_14")
    st_dir = snapshot.get("supertrend_dir")
    adx_val = snapshot.get("adx_14")
    rvol = snapshot.get("rvol")
    macd_val = snapshot.get("macd")
    macd_sig = snapshot.get("macd_signal")
    htf = snapshot.get("htf_trend")
    bb_l = snapshot.get("bb_lower")
    bb_u = snapshot.get("bb_upper")
    bb_sq = bool(snapshot.get("bb_squeeze"))
    cpr_lvl = snapshot.get("cpr") or {}
    mfi_val = snapshot.get("mfi_14")
    stoch_k = snapshot.get("stoch_k")
    stoch_d = snapshot.get("stoch_d")
    obv_rising = snapshot.get("obv_rising")

    is_long = direction == "LONG"

    if cond_id == "price_vs_vwap":
        if close is None or vwap is None or vwap <= 0:
            return False, "VWAP unavailable"
        ok = close > vwap if is_long else close < vwap
        op = ">" if is_long else "<"
        return ok, f"Price {close:.2f} {op} VWAP {vwap:.2f}"

    if cond_id == "ema_9_21_trend":
        if ema9 is None or ema21 is None:
            return False, "EMA 9/21 unavailable"
        ok = ema9 > ema21 if is_long else ema9 < ema21
        op = ">" if is_long else "<"
        return ok, f"EMA9 {ema9:.2f} {op} EMA21 {ema21:.2f}"

    if cond_id == "price_above_ema_9":
        if close is None or ema9 is None:
            return False, "EMA9 unavailable"
        ok = close > ema9 if is_long else close < ema9
        op = ">" if is_long else "<"
        return ok, f"Price {close:.2f} {op} EMA9 {ema9:.2f}"

    if cond_id == "rsi_momentum":
        if rsi is None:
            return False, "RSI unavailable"
        if is_long:
            lo = float(params.get("long_min", 55.0))
            hi = float(params.get("long_max", 70.0))
            return lo <= rsi <= hi, f"RSI {rsi:.1f} in [{lo:.0f}, {hi:.0f}]"
        lo = float(params.get("short_min", 30.0))
        hi = float(params.get("short_max", 45.0))
        return lo <= rsi <= hi, f"RSI {rsi:.1f} in [{lo:.0f}, {hi:.0f}]"

    if cond_id == "rsi_mean_reversion":
        if rsi is None:
            return False, "RSI unavailable"
        if is_long:
            os_lvl = float(params.get("oversold", 32.0))
            return rsi <= os_lvl, f"RSI {rsi:.1f} <= {os_lvl:.0f}"
        ob_lvl = float(params.get("overbought", 68.0))
        return rsi >= ob_lvl, f"RSI {rsi:.1f} >= {ob_lvl:.0f}"

    if cond_id == "supertrend":
        target = 1 if is_long else -1
        label = "bullish" if st_dir == 1 else "bearish" if st_dir == -1 else "neutral"
        return st_dir == target, f"Supertrend {label}"

    if cond_id == "adx_strength":
        min_adx = float(params.get("min_adx", 25.0))
        if adx_val is None:
            return False, "ADX unavailable"
        return adx_val >= min_adx, f"ADX {adx_val:.1f} >= {min_adx:.0f}"

    if cond_id == "relative_volume":
        min_rvol = float(params.get("min_rvol", 1.5))
        if rvol is None:
            return False, "RVOL unavailable"
        return rvol >= min_rvol, f"RVOL {rvol:.2f}x >= {min_rvol:.2f}x"

    if cond_id == "macd_alignment":
        if macd_val is None or macd_sig is None:
            return False, "MACD unavailable"
        ok = macd_val > macd_sig if is_long else macd_val < macd_sig
        op = ">" if is_long else "<"
        return ok, f"MACD {macd_val:.2f} {op} Signal {macd_sig:.2f}"

    if cond_id == "htf_trend":
        want = "bullish" if is_long else "bearish"
        return htf == want, f"HTF trend is {htf} (want {want})"

    if cond_id == "bb_squeeze":
        if is_long:
            ok = bb_sq or (close is not None and bb_u is not None and close > bb_u)
            return ok, "BB squeeze or upper breakout"
        ok = bb_sq or (close is not None and bb_l is not None and close < bb_l)
        return ok, "BB squeeze or lower breakdown"

    if cond_id == "bb_mean_reversion":
        if close is None or bb_l is None or bb_u is None:
            return False, "Bollinger Bands unavailable"
        if is_long:
            return close <= bb_l, f"Price {close:.2f} <= BB Lower {bb_l:.2f}"
        return close >= bb_u, f"Price {close:.2f} >= BB Upper {bb_u:.2f}"

    if cond_id == "cpr_breakout":
        if close is None or not cpr_lvl:
            return False, "CPR unavailable"
        if is_long:
            tc = cpr_lvl.get("tc")
            return bool(tc is not None and close > tc), f"Price {close:.2f} > CPR TC {tc}"
        bc = cpr_lvl.get("bc")
        return bool(bc is not None and close < bc), f"Price {close:.2f} < CPR BC {bc}"

    if cond_id == "mfi_flow":
        if mfi_val is None:
            return False, "MFI unavailable"
        if is_long:
            lo = float(params.get("long_min", 50.0))
            return mfi_val >= lo, f"MFI {mfi_val:.1f} >= {lo:.0f}"
        hi = float(params.get("short_max", 50.0))
        return mfi_val <= hi, f"MFI {mfi_val:.1f} <= {hi:.0f}"

    if cond_id == "stoch_momentum":
        if stoch_k is None or stoch_d is None:
            return False, "Stochastic unavailable"
        ok = stoch_k > stoch_d if is_long else stoch_k < stoch_d
        op = ">" if is_long else "<"
        return ok, f"Stoch %K {stoch_k:.1f} {op} %D {stoch_d:.1f}"

    if cond_id == "obv_trend":
        ok = bool(obv_rising) if is_long else not bool(obv_rising)
        return ok, f"OBV {'rising' if obv_rising else 'falling'}"

    return False, f"Unknown condition: {cond_id}"


def evaluate_alignment_score(
    strategy: Dict[str, Any],
    snapshot: Dict[str, Any],
    direction: str = "LONG",
) -> Dict[str, Any]:
    """Compute weighted alignment score (0-100) plus passed/failed condition details."""
    conditions = [c for c in strategy.get("entry_conditions", []) if c.get("enabled", True)]
    total_weight = sum(float(c.get("weight", 0)) for c in conditions)
    if total_weight <= 0 or not snapshot or not snapshot.get("valid"):
        return {
            "score": 0.0,
            "passed_conditions": [],
            "failed_conditions": [],
            "direction": direction,
        }

    earned = 0.0
    passed: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []

    for cond in conditions:
        cid = cond["id"]
        weight = float(cond.get("weight", 0))
        params = cond.get("params") or {}
        ok, detail = _eval_condition(cid, snapshot, direction, params)
        record = {"id": cid, "weight": weight, "passed": ok, "detail": detail}
        if ok:
            earned += weight
            passed.append(record)
        else:
            failed.append(record)

    score = round((earned / total_weight) * 100.0, 1)
    return {
        "score": score,
        "passed_conditions": passed,
        "failed_conditions": failed,
        "direction": direction,
    }


def evaluate_strategy_entry(
    strategy: Dict[str, Any],
    snapshot: Dict[str, Any],
    direction: Optional[str] = None,
) -> Dict[str, Any]:
    """Evaluate a configurable indicator strategy against a symbol snapshot."""
    regime_info = detect_market_regime(snapshot)
    allowed_dir = direction or strategy.get("direction", "LONG")
    bull = evaluate_alignment_score(strategy, snapshot, "LONG")
    bear = evaluate_alignment_score(strategy, snapshot, "SHORT")

    if allowed_dir == "BOTH":
        chosen_dir = "LONG" if bull["score"] >= bear["score"] else "SHORT"
        chosen = bull if chosen_dir == "LONG" else bear
    elif allowed_dir == "SHORT":
        chosen_dir = "SHORT"
        chosen = bear
    else:
        chosen_dir = "LONG"
        chosen = bull

    min_score = float(strategy.get("min_alignment_score", 80))
    qualified = bool(snapshot.get("valid") and chosen["score"] >= min_score)

    entry_price = float(snapshot.get("close") or 0.0)
    atr_val = float(snapshot.get("atr_14") or 0.0)
    rr = float(strategy.get("reward_risk", 2.0))
    sl_mult = float(strategy.get("stop_loss_atr_mult", 1.5))

    if atr_val > 0:
        stop_dist = atr_val * sl_mult
    else:
        stop_dist = entry_price * 0.015

    if chosen_dir == "LONG":
        stop_loss = max(0.01, entry_price - stop_dist)
        target = entry_price + rr * (entry_price - stop_loss)
    else:
        stop_loss = entry_price + stop_dist
        target = max(0.01, entry_price - rr * (stop_loss - entry_price))

    passed_names = [c["id"] for c in chosen["passed_conditions"]]
    failed_names = [c["id"] for c in chosen["failed_conditions"]]
    explanation = (
        f"{strategy.get('label', strategy.get('strategy_id'))} {chosen_dir}: "
        f"score {chosen['score']:.1f}/{min_score:.0f} "
        f"(regime: {regime_info['regime']}, passed: {len(passed_names)}, failed: {len(failed_names)})"
    )

    return {
        "strategy": strategy["strategy_id"],
        "strategy_version": f"{strategy['strategy_id']}-v{strategy.get('version', 1)}",
        "direction": chosen_dir,
        "qualified": qualified,
        "alignment_score": chosen["score"],
        "bullish_score": bull["score"],
        "bearish_score": bear["score"],
        "min_alignment_score": min_score,
        "market_regime": regime_info["regime"],
        "regime_confidence": regime_info["confidence"],
        "passed_conditions": chosen["passed_conditions"],
        "failed_conditions": chosen["failed_conditions"],
        "entry_price": round(entry_price, 4),
        "stop_loss": round(stop_loss, 4),
        "target_1": round(target, 4),
        "reward_risk": rr,
        "bar_time": snapshot.get("timestamp"),
        "indicator_values": _compact_indicators(snapshot),
        "explanation": explanation,
    }


def _compact_indicators(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    keys = (
        "close", "vwap", "ema_9", "ema_20", "ema_21", "rsi_14",
        "macd", "macd_signal", "macd_hist", "supertrend", "supertrend_dir",
        "adx_14", "di_plus", "di_minus", "atr_14", "atr_pct",
        "bb_upper", "bb_middle", "bb_lower", "bb_width_pct", "bb_squeeze",
        "rvol", "mfi_14", "stoch_k", "stoch_d", "obv_rising", "htf_trend",
    )
    return {k: snapshot.get(k) for k in keys if k in snapshot}


def compute_trailing_stop(
    position: Dict[str, Any],
    ltp: float,
    atr_value: Optional[float] = None,
    atr_mult: float = 2.0,
    trail_pct: Optional[float] = None,
) -> Optional[float]:
    """Compute a new trailing stop that ONLY tightens (never widens)."""
    current_sl = float(position.get("stop_loss") or 0.0)
    direction = position.get("direction", "LONG")
    if ltp <= 0:
        return None

    if atr_value and atr_value > 0:
        distance = float(atr_value) * float(atr_mult)
    elif trail_pct and trail_pct > 0:
        distance = ltp * (float(trail_pct) / 100.0)
    else:
        return None

    if direction == "SHORT":
        candidate = ltp + distance
        if current_sl <= 0 or candidate < current_sl:
            return round(candidate, 4)
    else:
        candidate = ltp - distance
        if candidate > current_sl and candidate < ltp:
            return round(candidate, 4)
    return None


def evaluate_indicator_exits(
    position: Dict[str, Any],
    strategy: Optional[Dict[str, Any]],
    snapshot: Dict[str, Any],
    now: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """Check configured indicator-based exit rules for an open position."""
    if not strategy or not snapshot or not snapshot.get("valid"):
        return None

    exits = set(strategy.get("exit_conditions") or [])
    if not exits:
        return None

    direction = position.get("direction", "LONG")
    is_long = direction != "SHORT"
    close = snapshot.get("close")
    vwap = snapshot.get("vwap")
    ema9 = snapshot.get("ema_9")
    ema21 = snapshot.get("ema_21")
    prev_ema9 = snapshot.get("prev_ema_9")
    prev_ema21 = snapshot.get("prev_ema_21")
    st_dir = snapshot.get("supertrend_dir")
    rsi = snapshot.get("rsi_14")
    macd_val = snapshot.get("macd")
    macd_sig = snapshot.get("macd_signal")
    htf = snapshot.get("htf_trend")

    def _hit(reason: str, explanation: str) -> Dict[str, Any]:
        return {
            "reason": reason,
            "explanation": explanation,
            "indicator_values": _compact_indicators(snapshot),
        }

    # 1. Supertrend reversal
    if "supertrend_reversal" in exits:
        if (is_long and st_dir == -1) or (not is_long and st_dir == 1):
            return _hit(
                "SUPERTREND_REVERSAL_EXIT",
                f"Supertrend flipped against {direction} position",
            )

    # 2. EMA 9/21 reversal crossover
    if "ema_crossover" in exits and None not in (ema9, ema21, prev_ema9, prev_ema21):
        if is_long and prev_ema9 >= prev_ema21 and ema9 < ema21:
            return _hit(
                "EMA_CROSSOVER_EXIT",
                f"Bearish EMA 9/21 crossover ({ema9:.2f} < {ema21:.2f})",
            )
        if not is_long and prev_ema9 <= prev_ema21 and ema9 > ema21:
            return _hit(
                "EMA_CROSSOVER_EXIT",
                f"Bullish EMA 9/21 crossover ({ema9:.2f} > {ema21:.2f})",
            )

    # 3. VWAP breach
    if "vwap_breach" in exits and close is not None and vwap is not None and vwap > 0:
        if is_long and close < vwap:
            return _hit("VWAP_BREAKDOWN_EXIT", f"Price {close:.2f} closed below VWAP {vwap:.2f}")
        if not is_long and close > vwap:
            return _hit("VWAP_BREAKOUT_EXIT", f"Price {close:.2f} closed above VWAP {vwap:.2f}")

    # 4. RSI momentum deterioration
    if "rsi_deterioration" in exits and rsi is not None:
        if is_long and rsi < 45.0:
            return _hit("RSI_MOMENTUM_EXIT", f"RSI deteriorated to {rsi:.1f} (< 45)")
        if not is_long and rsi > 55.0:
            return _hit("RSI_MOMENTUM_EXIT", f"RSI deteriorated to {rsi:.1f} (> 55)")

    # 5. MACD reversal
    if "macd_reversal" in exits and macd_val is not None and macd_sig is not None:
        if is_long and macd_val < macd_sig:
            return _hit("MACD_REVERSAL_EXIT", f"MACD {macd_val:.2f} crossed below Signal {macd_sig:.2f}")
        if not is_long and macd_val > macd_sig:
            return _hit("MACD_REVERSAL_EXIT", f"MACD {macd_val:.2f} crossed above Signal {macd_sig:.2f}")

    # 6. Higher-timeframe trend reversal
    if "htf_reversal" in exits:
        if (is_long and htf == "bearish") or (not is_long and htf == "bullish"):
            return _hit("HTF_TREND_REVERSAL_EXIT", f"Higher-timeframe trend reversed to {htf}")

    # 7. Market regime change
    if "regime_change" in exits:
        regime = detect_market_regime(snapshot)["regime"]
        if (is_long and regime == "STRONG_BEARISH_TREND") or (not is_long and regime == "STRONG_BULLISH_TREND"):
            return _hit("MARKET_REGIME_EXIT", f"Market regime shifted to {regime}")

    # 8. Alignment score decay
    if "alignment_decay" in exits:
        threshold = float(strategy.get("exit_alignment_threshold", 35.0))
        score = evaluate_alignment_score(strategy, snapshot, direction)["score"]
        if score < threshold:
            return _hit("ALIGNMENT_DECAY_EXIT", f"Alignment score fell to {score:.1f} (< {threshold:.0f})")

    # 9. Maximum holding period
    if "max_holding" in exits and now is not None and position.get("created_at"):
        max_minutes = int(strategy.get("max_holding_minutes") or 0)
        if max_minutes > 0:
            try:
                created = datetime.fromisoformat(str(position["created_at"]).replace("Z", "+00:00"))
                if created.tzinfo is not None and now.tzinfo is None:
                    now_cmp = now.replace(tzinfo=created.tzinfo)
                elif created.tzinfo is None and now.tzinfo is not None:
                    created = created.replace(tzinfo=now.tzinfo)
                    now_cmp = now
                else:
                    now_cmp = now
                held_min = (now_cmp - created).total_seconds() / 60.0
                if held_min >= max_minutes:
                    return _hit(
                        "MAX_HOLDING_PERIOD_EXIT",
                        f"Held {held_min:.0f}m >= max {max_minutes}m",
                    )
            except (TypeError, ValueError):
                pass

    return None


def select_strategies_for_regime(
    strategy_configs: Dict[str, Dict[str, Any]],
    regime: str,
    selection_mode: str = "multi",
    fixed_strategy_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Select active indicator strategies according to selection mode.

    If a strategy defines an explicit ``allowed_regimes`` list, it acts as an
    opt-in filter (never grants approval or bypasses eligibility checks).
    """
    enabled = [s for s in strategy_configs.values() if s.get("enabled", True)]

    def _regime_permitted(cfg: Dict[str, Any]) -> bool:
        allowed_regimes = cfg.get("allowed_regimes")
        if allowed_regimes is None:
            return True
        return regime in set(allowed_regimes)

    if selection_mode == "fixed":
        if fixed_strategy_id and fixed_strategy_id in strategy_configs:
            target = strategy_configs[fixed_strategy_id]
            return [target] if target.get("enabled", True) and _regime_permitted(target) else []
        return [s for s in enabled if _regime_permitted(s)][:1]
    if selection_mode == "regime_auto":
        allowed = set(REGIME_STRATEGY_MAP.get(regime, []))
        return [s for s in enabled if s["strategy_id"] in allowed and _regime_permitted(s)]
    return [s for s in enabled if _regime_permitted(s)]
