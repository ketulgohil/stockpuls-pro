import { describe, expect, it } from 'vitest';
import type { LogicalRange, UTCTimestamp } from 'lightweight-charts';
import { reconcileVisibleRange } from './history';
import type { ChartBar } from './workspace';

function bars(...timestamps: number[]): ChartBar[] {
  return timestamps.map(time => ({
    time: time as UTCTimestamp, open: 2, high: 3, low: 1, close: 2, volume: 0,
  }));
}

const visible = { from: 0.25, to: 2.75 } as LogicalRange;

describe('reconcileVisibleRange', () => {
  it('keeps the visible candle anchored when reconnect fills an earlier gap', () => {
    expect(reconcileVisibleRange(bars(1, 3, 4, 5), bars(1, 2, 3, 4, 5), visible))
      .toEqual({ from: 1.25, to: 3.75 });
  });

  it('keeps the viewport steady when history only appends new candles', () => {
    expect(reconcileVisibleRange(bars(1, 2, 3, 4), bars(1, 2, 3, 4, 5), visible)).toEqual(visible);
  });

  it('falls back when the next response contains none of the visible candles', () => {
    expect(reconcileVisibleRange(bars(1, 2, 3), bars(4, 5, 6), visible)).toBeUndefined();
  });
});
