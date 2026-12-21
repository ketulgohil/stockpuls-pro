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
});
