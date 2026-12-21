import { describe, expect, it } from 'vitest';
import type { PortfolioRow } from '@/api/livePortfolio';
import { summarizeWealth, wealthActivity } from './wealth';

const holding: PortfolioRow = {
  symbol: 'INFY.NS', name: 'INFY', sector: 'IT', quantity: 2, buyPrice: 100,
  invested: 200, currentPrice: 120, currentValue: 240, pnl: 40, pnlPercent: 20, dayChange: null, dayChangePercent: null,
};

describe('wealth ledger', () => {
  it('keeps unpriced cost basis out of market value and return calculations', () => {
    expect(summarizeWealth([
      holding,
      { ...holding, symbol: 'TCS.NS', invested: 300, currentPrice: null, currentValue: null, pnl: null, pnlPercent: null },
    ])).toEqual({ invested: 500, value: 240, pricedCount: 1, pnl: 40, returnPct: 20, sectors: [['IT', 240]] });
  });

  it('retains an unavailable sale price and orders its activity alongside recorded dividends', () => {
    const activity = wealthActivity(
      [{ symbol: 'INFY.NS', quantity: 3, price: null, realizedPnl: null, soldAt: '2026-12-07T10:20:00' }],
      [{ symbol: 'TCS.NS', amount: 105, date: '2026-12-06', note: 'Dividend credited' }],
    );
    expect(activity.map(row => [row.date, row.kind, row.amount])).toEqual([
      ['2026-12-07', 'Sale', null], ['2026-12-06', 'Dividend', 105],
    ]);
  });
});
