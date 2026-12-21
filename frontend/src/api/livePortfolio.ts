import { queryOptions, useQuery } from '@tanstack/react-query';
import { api, ApiError } from './client';

export interface PortfolioRow {
  symbol: string;
  name: string;
  sector: string;
  quantity: number;
  buyPrice: number;
  invested: number;
  currentPrice: number | null;
  tradeTimestamp?: string | null;
  currentValue: number | null;
  pnl: number | null;
  pnlPercent: number | null;
  dayChange: number | null;
  dayChangePercent: number | null;
}

export const livePortfolioOptions = queryOptions({
  queryKey: ['live-portfolio'],
  queryFn: ({ signal }) => api.get<{
    holdings: PortfolioRow[];
    summary: { totalInvested: number; totalValue: number; totalPnl: number; totalReturn: number; totalDayPnl: number };
  }>('/portfolio/live-pnl', { signal }),
  refetchInterval: query => query.state.error instanceof ApiError && query.state.error.status === 401 ? false : 10000,
  retry: false,
});

export function useLivePortfolio(enabled = true) {
  return useQuery({ ...livePortfolioOptions, enabled });
}
