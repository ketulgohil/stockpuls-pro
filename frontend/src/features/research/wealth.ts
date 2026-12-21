import { queryOptions } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { PortfolioRow } from '@/api/livePortfolio';

interface Sale {
  symbol: string;
  quantity: number;
  price: number | null;
  realizedPnl: number | null;
  soldAt: string;
}

interface Dividend {
  symbol: string;
  amount: number;
  date: string;
  note?: string;
}

export const wealthSalesOptions = queryOptions({
  queryKey: ['wealth', 'sales'],
  queryFn: ({ signal }) => api.get<{ trades: Sale[] }>('/portfolio/realized', { signal }),
  retry: false,
});

export const wealthDividendsOptions = queryOptions({
  queryKey: ['wealth', 'dividends'],
  queryFn: ({ signal }) => api.get<{ dividends: Dividend[] }>('/portfolio/dividends', { signal }),
  retry: false,
});

export function summarizeWealth(holdings: PortfolioRow[]) {
  let invested = 0;
  let pricedCost = 0;
  let value = 0;
  let pricedCount = 0;
  const sectors = new Map<string, number>();
  for (const holding of holdings) {
    invested += holding.invested;
    if (holding.currentValue == null || !Number.isFinite(holding.currentValue)) continue;
    pricedCount++;
    pricedCost += holding.invested;
    value += holding.currentValue;
    const sector = !holding.sector || holding.sector === 'Others' ? 'Unclassified' : holding.sector;
    sectors.set(sector, (sectors.get(sector) ?? 0) + holding.currentValue);
  }

  return {
    invested, value, pricedCount, pnl: value - pricedCost,
    returnPct: pricedCost > 0 ? (value - pricedCost) / pricedCost * 100 : null,
    sectors: [...sectors].sort((a, b) => b[1] - a[1]),
  };
}

export function wealthActivity(sales: Sale[], dividends: Dividend[]) {
  return [
    ...sales.map(sale => ({
      date: sale.soldAt?.slice(0, 10), symbol: sale.symbol, kind: 'Sale' as const,
      amount: sale.price == null ? null : sale.quantity * sale.price,
      pnl: sale.realizedPnl, quantity: sale.quantity, note: '',
    })),
    ...dividends.map(dividend => ({
      date: dividend.date?.slice(0, 10), symbol: dividend.symbol, kind: 'Dividend' as const,
      amount: dividend.amount, pnl: null, quantity: null, note: dividend.note,
    })),
  ].sort((a, b) => (b.date ?? '').localeCompare(a.date ?? ''));
}
