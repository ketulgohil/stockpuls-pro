"""Canonical numerical parity tests between backend core/indicators.py and frontend chart indicators."""

import math
import pandas as pd
import pytest

from core.indicators import (
    atr,
    bollinger_bands,
    ema,
    macd,
    mfi,
    obv,
    rsi,
    sma,
    stoch,
    vwap,
)

# Shared 40-bar single-session fixture (mirrored in frontend/src/features/chart/indicators.test.ts)
CANONICAL_CLOSES = [
    100.0, 102.0, 101.0, 104.0, 107.0, 105.0, 106.0, 109.0, 111.0, 108.0,
    107.0, 109.0, 112.0, 114.0, 113.0, 115.0, 114.0, 116.0, 118.0, 117.0,
    115.0, 116.0, 119.0, 121.0, 120.0, 122.0, 124.0, 123.0, 125.0, 126.0,
    124.0, 125.0, 127.0, 129.0, 128.0, 130.0, 131.0, 129.0, 132.0, 134.0,
]
CANONICAL_HIGHS = [c + 1.5 for c in CANONICAL_CLOSES]
CANONICAL_LOWS = [c - 1.5 for c in CANONICAL_CLOSES]
CANONICAL_VOLUMES = [1000.0 + (i % 5) * 250.0 for i in range(len(CANONICAL_CLOSES))]


def test_canonical_indicator_parity():
    c = pd.Series(CANONICAL_CLOSES)
    h = pd.Series(CANONICAL_HIGHS)
    l = pd.Series(CANONICAL_LOWS)
    v = pd.Series(CANONICAL_VOLUMES)

    assert sma(c, 5).iloc[-1] == pytest.approx(131.2, abs=1e-9)
    assert ema(c, 5).iloc[-1] == pytest.approx(131.3304276911, abs=1e-9)

    rsi5 = rsi(c, 5)
    assert rsi5.iloc[:5].isna().all()
    assert rsi5.iloc[5] == pytest.approx(72.7272727273, abs=1e-9)
    assert rsi5.iloc[-1] == pytest.approx(78.7105357875, abs=1e-9)

    upper, mid, lower = bollinger_bands(c, 5, 2.0)
    assert mid.iloc[-1] == pytest.approx(131.2, abs=1e-9)
    assert upper.iloc[-1] == pytest.approx(134.6409301068, abs=1e-9)
    assert lower.iloc[-1] == pytest.approx(127.7590698932, abs=1e-9)

    # Explicit ddof=1 still available if requested
    upper_s, _, _ = bollinger_bands(c, 5, 2.0, ddof=1)
    assert upper_s.iloc[-1] > upper.iloc[-1]

    atr5 = atr(h, l, c, 5)
    assert atr5.iloc[:4].isna().all()
    assert atr5.iloc[4] == pytest.approx(3.7, abs=1e-9)
    assert atr5.iloc[-1] == pytest.approx(3.5394607533, abs=1e-9)

    m_line, sig_line, hist = macd(c, 12, 26, 9)
    assert m_line.iloc[-1] == pytest.approx(5.1795362135, abs=1e-9)
    assert sig_line.iloc[-1] == pytest.approx(4.9428516832, abs=1e-9)
    assert hist.iloc[-1] == pytest.approx(0.2366845302, abs=1e-9)

    assert obv(c, v).iloc[-1] == pytest.approx(19500.0, abs=1e-9)
    assert mfi(h, l, c, v, 5).iloc[-1] == pytest.approx(80.3802281369, abs=1e-9)
    assert vwap(h, l, c, v).iloc[-1] == pytest.approx(117.6041666667, abs=1e-9)

    st_k, st_d = stoch(h, l, c, 5, 3)
    assert st_k.iloc[-1] == pytest.approx(81.25, abs=1e-9)
    assert st_d.iloc[-1] == pytest.approx(67.1626984127, abs=1e-9)


def test_rsi_mfi_stoch_edge_cases():
    flat = pd.Series([100.0] * 20)
    up = pd.Series([100.0 + i for i in range(20)])
    vol = pd.Series([500.0] * 20)

    # RSI: flat -> 50.0, monotonic up -> 100.0
    assert rsi(flat, 14).iloc[-1] == 50.0
    assert rsi(up, 14).iloc[-1] == 100.0

    # MFI: flat -> 50.0, monotonic up -> 100.0
    assert mfi(flat, flat, flat, vol, 14).iloc[-1] == 50.0
    assert mfi(up + 1.0, up - 1.0, up, vol, 14).iloc[-1] == 100.0

    # Stochastic: flat range -> 50.0
    sk, sd = stoch(flat, flat, flat, 14, 3)
    assert sk.iloc[-1] == 50.0
    assert sd.iloc[-1] == 50.0
    assert not math.isnan(sk.iloc[-1])


def test_atr_wilder_warmup_matches_frontend():
    # Matches frontend indicators.test.ts: [bar(0,10), bar(1,12), bar(2,15), bar(3,12)] with period=2
    closes = pd.Series([10.0, 12.0, 15.0, 12.0])
    highs = closes + 1.0
    lows = closes - 1.0
    vals = atr(highs, lows, closes, 2).dropna().tolist()
    assert vals == pytest.approx([2.5, 3.25, 3.625], abs=1e-12)
