import { describe, expect, it } from 'vitest';
import { performanceReport, type PerformanceTrade } from './performance';

function trade(id: string, time: string, pnl: number, symbol = 'TEST'): PerformanceTrade {
  return {
    id, symbol, closedAt: Date.parse(time), pnl, side: 'Long',
    quantity: 10, entryPrice: 100, exitPrice: 100 + pnl / 10,
  };
}

describe('paper trade performance', () => {
  const now = Date.parse('2026-12-07T17:00:00+05:30');

  it('uses IST exit sessions, tracks daily drawdown, and distinguishes breakeven trades', () => {
    const report = performanceReport([
      trade('win', '2026-12-05T23:58:00+05:30', 100),
      trade('loss', '2026-12-06T00:02:00+05:30', -150),
      trade('flat', '2026-12-06T15:00:00+05:30', 0),
      trade('recovery', '2026-12-07T10:00:00+05:30', 75),
    ], 0, '', now);
    expect(report.sessions.map(row => [row.day, row.cumulative, row.drawdown])).toEqual([
      ['2026-12-05', 100, 0], ['2026-12-06', -50, -150], ['2026-12-07', 25, -75],
    ]);
    expect(report).toMatchObject({ wins: 2, losses: 1, flat: 1, maxDrawdown: 150, winRate: 50, total: 25 });
    expect(report.profitFactor).toBeCloseTo(175 / 150);
    expect(report.symbols[0]).toMatchObject({ count: 4, tradedValue: 4000, pnl: 25 });
  });

  it('filters closed trades by symbol and exchange date, and leaves profit factor undefined without losses', () => {
    const report = performanceReport([
      trade('previous', '2026-12-06T23:59:00+05:30', -10),
      trade('current', '2026-12-07T00:01:00+05:30', 20),
      trade('other', '2026-12-07T00:02:00+05:30', 500, 'OTHER'),
      trade('future', '2026-12-07T23:00:00+05:30', 100),
    ], 1, 'TEST', now);
    expect(report.trades.map(row => row.id)).toEqual(['current']);
    expect(report.profitFactor).toBeNull();
  });
});
