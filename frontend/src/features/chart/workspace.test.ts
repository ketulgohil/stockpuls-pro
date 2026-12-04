import type { Logical, UTCTimestamp } from 'lightweight-charts';
import { describe, expect, it } from 'vitest';
import { applyQuoteToBar, sanitizeWorkspace, type Drawing, type Indicator } from './workspace';

describe('saved chart workspaces', () => {
  it('retains chart preferences and user-created content when newer fields are absent', () => {
    const indicator: Indicator = { id: 'rsi', kind: 'RSI', period: 14, color: '#5681d4', visible: true };
    const drawing: Drawing = {
      id: 'support', kind: 'horizontal', symbol: 'RELIANCE', resolution: '1d',
      points: [{ time: '2026-12-04', price: 1300 }], color: '#bd845c', visible: true, locked: true,
      createdAt: '2026-12-04T10:00:00Z', updatedAt: '2026-12-04T10:00:00Z',
    };
    const saved = {
      version: 1, symbol: 'RELIANCE', resolution: '1d', chartType: 'bars', priceScale: 'logarithmic',
      theme: 'light', visible: { 'RELIANCE:1d': { from: 3 as Logical, to: 19 as Logical } },
      indicators: [indicator], paneHeights: { rsi: 150 }, drawings: [drawing],
    } as const;
    const workspace = sanitizeWorkspace({ ...saved, indicators: [indicator], drawings: [drawing] });
    expect(workspace).toMatchObject(saved);
    expect(workspace.paneSymbols).toEqual([]);
  });
});

describe('live candle updates', () => {
  const time = 1796352300 as UTCTimestamp;
  const history = { time, open: 100, high: 108, low: 97, close: 102, volume: 400 };

  it('reuses unchanged candles and updates the OHLC for a new quote', () => {
    expect(applyQuoteToBar(history, time, 102)).toBe(history);
    expect(applyQuoteToBar(history, time, 109)).toEqual({ ...history, high: 109, close: 109 });
    expect(applyQuoteToBar(history, time, 96)).toEqual({ ...history, low: 96, close: 96 });
  });

  it('starts the next candle without copying the previous candle volume', () => {
    const next = (time + 300) as UTCTimestamp;
    expect(applyQuoteToBar(history, next, 110)).toEqual({ time: next, open: 110, high: 110, low: 110, close: 110 });
  });
});
