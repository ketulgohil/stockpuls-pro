import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { RefreshCw, Search, TrendingUp } from 'lucide-react';
import { api } from '@/api/client';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';

interface EligibleSignal {
  strategy: string;
  mode: string;
  entry_price?: number | null;
  stop_loss?: number | null;
  target?: number | null;
  result?: string | null;
}

interface EligibleStock {
  symbol: string;
  ltp: number | null;
  change_percent: number | null;
  indicators: string[];
  video_watch: boolean;
  session_date: string | null;
  reference_levels: {
    close?: number;
    high20?: number;
    ma20?: number;
    rsi?: number;
    run_pct?: number;
    range5_pct?: number;
  };
  signals: EligibleSignal[];
}

interface EligibleResponse {
  session_date: string | null;
  total: number;
  all_count: number;
  counts: Record<string, number>;
  labels: Record<string, string>;
  modes: Record<string, string>;
  stocks: EligibleStock[];
}

const FILTER_ORDER = [
  'agp123r',
  'breakout_20d',
  'bull_flag',
  'reclaim_ma20',
  'oversold_bounce',
  'confluence',
  'orb',
  'video_watch',
];

export function EligibleStocks() {
  const navigate = useNavigate();
  const [selectedIndicator, setSelectedIndicator] = useState<string>('all');
  const [search, setSearch] = useState('');

  const { data, isLoading, isError, refetch, isFetching } = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<EligibleResponse>('/api/paper/eligible-stocks'),
    refetchInterval: 30_000,
    staleTime: 15_000,
  });

  const filtered = useMemo(() => {
    const stocks = data?.stocks ?? [];
    const q = search.trim().toUpperCase();
    return stocks.filter(stock => {
      if (selectedIndicator !== 'all' && !stock.indicators.includes(selectedIndicator)) {
        return false;
      }
      if (q && !stock.symbol.includes(q)) {
        return false;
      }
      return true;
    });
  }, [data, selectedIndicator, search]);

  const filterKeys = useMemo(() => {
    const counts = data?.counts ?? {};
    const extras = Object.keys(counts).filter(k => !FILTER_ORDER.includes(k));
    return [...FILTER_ORDER, ...extras].filter(k => (counts[k] ?? 0) > 0 || k === 'agp123r');
  }, [data]);

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 overflow-y-auto pr-1">
      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-foreground">Eligible Stocks by Indicator</h2>
            <p className="text-xs text-muted-foreground">
              {data?.session_date
                ? `Latest completed discovery session: ${data.session_date} · ${data.all_count} eligible stocks`
                : 'Scanning daily discovery setups, video watchlist, and live trial signals.'}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <div className="relative w-44">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <Input
                value={search}
                onChange={e => setSearch(e.target.value)}
                placeholder="Filter symbol…"
                className="h-8 pl-8 text-xs"
              />
            </div>
            <Button variant="outline" size="sm" onClick={() => void refetch()} disabled={isFetching}>
              <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => setSelectedIndicator('all')}
            className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
              selectedIndicator === 'all'
                ? 'bg-primary text-primary-foreground'
                : 'bg-muted text-muted-foreground hover:text-foreground'
            }`}
          >
            All ({data?.all_count ?? 0})
          </button>
          {filterKeys.map(key => {
            const count = data?.counts?.[key] ?? 0;
            const label = data?.labels?.[key] ?? key;
            const mode = data?.modes?.[key];
            return (
              <button
                key={key}
                type="button"
                onClick={() => setSelectedIndicator(key)}
                className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                  selectedIndicator === key
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-muted text-muted-foreground hover:text-foreground'
                }`}
              >
                {label} ({count}){mode === 'live' ? ' · paper active' : mode === 'shadow' ? ' · shadow' : ''}
              </button>
            );
          })}
        </div>
      </Card>

      <Card className="p-0 overflow-hidden">
        {isLoading ? (
          <p className="p-6 text-center text-sm text-muted-foreground">Loading eligible stocks…</p>
        ) : isError ? (
          <p className="p-6 text-center text-sm text-warning">Could not load eligible stocks. Check that the backend is running.</p>
        ) : filtered.length === 0 ? (
          <div className="p-8 text-center text-sm text-muted-foreground">
            {selectedIndicator === 'agp123r'
              ? 'No live AGP123R bullish retest signals right now (market is closed or no confirmed 1-2-3 retest on the latest 5m bar). Check back during market hours (09:15–15:30 IST) or pick another indicator filter.'
              : 'No stocks match the selected filter.'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/50 text-muted-foreground">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Symbol</th>
                  <th className="px-4 py-2.5 font-medium">LTP</th>
                  <th className="px-4 py-2.5 font-medium">Eligible Indicators</th>
                  <th className="px-4 py-2.5 font-medium">RSI</th>
                  <th className="px-4 py-2.5 font-medium">20d High</th>
                  <th className="px-4 py-2.5 font-medium">MA20</th>
                  <th className="px-4 py-2.5 font-medium text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map(stock => (
                  <tr key={stock.symbol} className="hover:bg-muted/30">
                    <td className="px-4 py-2.5 font-mono font-semibold text-foreground">
                      <div className="flex items-center gap-1.5">
                        {stock.symbol}
                        {stock.video_watch && (
                          <Badge variant="default" size="sm">Video</Badge>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-foreground">
                      {stock.ltp !== null ? `₹${stock.ltp.toLocaleString('en-IN', { maximumFractionDigits: 2 })}` : '—'}
                      {stock.change_percent !== null && (
                        <span className={`ml-1.5 text-[11px] ${stock.change_percent >= 0 ? 'text-success' : 'text-destructive'}`}>
                          {stock.change_percent >= 0 ? '+' : ''}{stock.change_percent.toFixed(2)}%
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-wrap gap-1">
                        {stock.indicators.map(tag => (
                          <span
                            key={tag}
                            className="rounded bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary"
                          >
                            {data?.labels?.[tag] ?? tag}
                          </span>
                        ))}
                      </div>
                      {stock.signals.length > 0 && (
                        <p className="mt-1 text-[11px] text-muted-foreground">
                          {stock.signals.map(s =>
                            `${s.strategy}: ${s.mode}${s.stop_loss && s.target ? ` (SL ₹${s.stop_loss.toFixed(1)} · T ₹${s.target.toFixed(1)})` : ''}`
                          ).join(' · ')}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-muted-foreground">
                      {stock.reference_levels.rsi !== undefined ? stock.reference_levels.rsi.toFixed(1) : '—'}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-muted-foreground">
                      {stock.reference_levels.high20 !== undefined ? `₹${stock.reference_levels.high20.toFixed(1)}` : '—'}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-muted-foreground">
                      {stock.reference_levels.ma20 !== undefined ? `₹${stock.reference_levels.ma20.toFixed(1)}` : '—'}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => navigate(`/chart?symbol=${encodeURIComponent(stock.symbol)}`)}
                      >
                        <TrendingUp className="h-3.5 w-3.5" />
                        Chart
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
