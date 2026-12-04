import { useQuery } from '@tanstack/react-query';
import { api } from './client';

interface PortfolioRow {
  symbol: string;
  name: string;
  sector: string;
  quantity: number;
  buyPrice: number;
  invested: number;
  currentPrice: number | null;
  currentValue: number | null;
  pnl: number | null;
  pnlPercent: number | null;
  dayChange: number | null;
  dayChangePercent: number | null;
}

export function useLivePortfolio(enabled = true) {
  return useQuery({
    queryKey: ['live-portfolio'],
    enabled,
    queryFn: ({ signal }) => api.get<{
      holdings: PortfolioRow[];
      summary: { totalInvested: number; totalValue: number; totalPnl: number; totalReturn: number; totalDayPnl: number };
    }>('/portfolio/live-pnl', { signal }),
    refetchInterval: 10000,
    retry: false,
  });
}
