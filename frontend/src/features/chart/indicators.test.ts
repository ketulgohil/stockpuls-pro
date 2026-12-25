import type { UTCTimestamp } from 'lightweight-charts';
import { describe, expect, it } from 'vitest';
import { indicatorData, indicatorPeriod, separatePaneIndicators, volumeProfile } from './indicators';
import { INDICATOR_KINDS, normalizeChartSymbol, type ChartBar, type IndicatorKind } from './workspace';

const start = Date.parse('2026-11-02T09:15:00+05:30') / 1000;
const bar = (index: number, close: number, volume = 100): ChartBar => ({
  time: (start + index * 60) as UTCTimestamp, open: close, high: close + 1, low: close - 1, close, volume,
});
const study = (kind: IndicatorKind, bars: ChartBar[], period = indicatorPeriod(kind)) =>
  indicatorData(bars, { kind, period, id: kind, visible: true, color: '#111111' });

describe('chart indicator calculations', () => {
  it('returns finite chart series for each enabled time series study', () => {
    const bars = Array.from({ length: 100 }, (_, i) => ({
      ...bar(i, 50 + i / 3 + Math.sin(i)), time: new Date((start + i * 86_400) * 1000).toISOString().slice(0, 10),
      open_interest: 1500 + i,
    }));
    for (const kind of INDICATOR_KINDS) {
      if (kind === 'Volume Profile' || kind === 'VWAP') continue;
      for (const series of study(kind, bars)) {
        expect(series.length, kind).toBeGreaterThan(0);
        expect(series.every(point => Number.isFinite(point.value)), kind).toBe(true);
      }
    }
    expect(study('VWAP', [bar(0, 10), bar(1, 20, 300)])[0].at(-1)?.value).toBe(17.5);
  });

  it('uses the finished session for pivots and resets VWAP on the next exchange day', () => {
    const bars = [bar(0, 10), bar(1, 12), bar(1440, 50), bar(1441, 80)];
    expect(study('Pivot Points', bars)[0].map(point => point.value)).toEqual([34 / 3, 34 / 3]);
    expect(study('VWAP', bars)[0].map(point => point.value)).toEqual([10, 11, 50, 65]);
  });

  it('uses Wilder warmup and draws OI only when supplied by history', () => {
    const bars = [bar(0, 10), bar(1, 12), bar(2, 15), bar(3, 12)];
    expect(study('ATR', bars, 2)[0].map(point => point.value)).toEqual([2.5, 3.25, 3.625]);
    expect(study('Open Interest', bars)[0]).toEqual([]);
    expect(study('Open Interest', [{ ...bars[0], open_interest: 0 }])[0][0].value).toBe(0);
    expect(separatePaneIndicators.has('Open Interest')).toBe(true);
    expect(normalizeChartSymbol('nse_fo|12345')).toBe('NSE_FO|12345');
  });

  it('allocates all traded volume across price bins, including a flat candle', () => {
    const bins = volumeProfile([bar(0, 10), bar(1, 13, 200), { ...bar(2, 14, 50), high: 14, low: 14 }]);
    expect(bins.reduce((sum, bin) => sum + bin.volume, 0)).toBeCloseTo(350);
    expect(volumeProfile([bar(0, 10, 0)])).toEqual([]);
  });

  it('matches canonical backend indicator parity fixture', () => {
    const closes = [
      100.0, 102.0, 101.0, 104.0, 107.0, 105.0, 106.0, 109.0, 111.0, 108.0,
      107.0, 109.0, 112.0, 114.0, 113.0, 115.0, 114.0, 116.0, 118.0, 117.0,
      115.0, 116.0, 119.0, 121.0, 120.0, 122.0, 124.0, 123.0, 125.0, 126.0,
      124.0, 125.0, 127.0, 129.0, 128.0, 130.0, 131.0, 129.0, 132.0, 134.0,
    ];
    const bars: ChartBar[] = closes.map((close, i) => ({
      time: (start + i * 60) as UTCTimestamp,
      open: close,
      high: close + 1.5,
      low: close - 1.5,
      close,
      volume: 1000 + (i % 5) * 250,
    }));

    expect(study('SMA', bars, 5)[0].at(-1)?.value).toBeCloseTo(131.2, 9);
    expect(study('EMA', bars, 5)[0].at(-1)?.value).toBeCloseTo(131.3304276911, 9);

    const rsi5 = study('RSI', bars, 5)[0];
    expect(rsi5[0].value).toBeCloseTo(72.7272727273, 9);
    expect(rsi5.at(-1)?.value).toBeCloseTo(78.7105357875, 9);

    const [bbMid, bbUpper, bbLower] = study('Bands', bars, 5);
    expect(bbMid.at(-1)?.value).toBeCloseTo(131.2, 9);
    expect(bbUpper.at(-1)?.value).toBeCloseTo(134.6409301068, 9);
    expect(bbLower.at(-1)?.value).toBeCloseTo(127.7590698932, 9);

    const atr5 = study('ATR', bars, 5)[0];
    expect(atr5[0].value).toBeCloseTo(3.7, 9);
    expect(atr5.at(-1)?.value).toBeCloseTo(3.5394607533, 9);

    const [macdLine, macdSignal, macdHist] = study('MACD', bars);
    expect(macdLine.at(-1)?.value).toBeCloseTo(5.1795362135, 9);
    expect(macdSignal.at(-1)?.value).toBeCloseTo(4.9428516832, 9);
    expect(macdHist.at(-1)?.value).toBeCloseTo(0.2366845302, 9);

    expect(study('OBV', bars)[0].at(-1)?.value).toBeCloseTo(19500.0, 9);
    expect(study('MFI', bars, 5)[0].at(-1)?.value).toBeCloseTo(80.3802281369, 9);
    expect(study('VWAP', bars)[0].at(-1)?.value).toBeCloseTo(117.6041666667, 9);

    const [stochK, stochD] = study('Stochastic', bars, 5);
    expect(stochK.at(-1)?.value).toBeCloseTo(81.25, 9);
    expect(stochD.at(-1)?.value).toBeCloseTo(67.1626984127, 9);
  });
});
