import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useNavigate, useParams } from 'react-router-dom';
import { BarChart, Crosshair, Flame, History, Radio, RefreshCw, Zap } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { FeedTime } from '@/features/feeds/FeedEntry';
import { PositionStateBadge, TradeModeBadge } from '@/features/trading/tradeLabels';
import '@/features/trading/trading.css';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { cn, formatCompactCurrency } from '@/components/ui/cn';
import { useAppStore } from '@/stores/useAppStore';

const SUB_TABS = [
  { id: 'scanner', label: 'Daily Scanner', icon: Flame },
  { id: 'orb', label: 'ORB Tracker (15m)', icon: Crosshair },
  { id: 'signals', label: 'Confluence Signals', icon: Radio },
  { id: 'paper', label: 'Intraday Paper Desk', icon: BarChart },
  { id: 'backtest', label: 'ORB Backtest', icon: History },
];

const SETUP_LABELS: Record<string, string> = {
  breakout_20d: '20-session breakout',
  bull_flag: 'Bull flag',
  reclaim_ma20: 'MA20 reclaim',
  oversold: 'Oversold watchlist',
  oversold_bounce: 'Oversold bounce',
};

interface DailyScan {
  last_session_date: string | null;
  last_run_at: string | null;
  reason: string | null;
  counts: { requested?: number; fetched?: number };
  setups: Array<{
    symbol: string; setup_tags: string[];
    liquidity: { price?: number; volume?: number };
  }>;
}

interface IntradayStatus {
  session_date: string;
  session_open: boolean;
  quotes_available: number;
}

interface OrbScan extends IntradayStatus {
  ranges_available: number;
  breakouts: Array<{
    symbol: string; orb_high: number; orb_low: number; entry_price: number;
    target_1: number; target_2: number; timestamp: string;
  }>;
}

interface SignalScan extends IntradayStatus {
  symbols_ready: number;
  signals: Array<{
    symbol: string; ltp: number; invalidation_sl: number; confluence_score: number;
    rsi: number; signal_bar: string;
  }>;
}

interface Replay {
  sessions: string[];
  comparison: Array<{ fills: number; gross_pnl: number; estimated_costs: number; net_pnl: number; max_drawdown: number }>;
}

function PanelStatus({ text }: { text: string }) {
  return <p className="text-sm text-muted-foreground" role="status">{text}</p>;
}

const formatNumber = (value: number): string => value.toLocaleString('en-IN');

export function UpstoxIntraday() {
  const { subTab } = useParams<{ subTab?: string }>();
  const navigate = useNavigate();
  const { setActiveSubTab } = useAppStore();
  const currentSubTab = subTab || 'scanner';
  const [symbol, setSymbol] = useState('RELIANCE');
  const daily = useQuery({
    queryKey: ['upstox', 'daily-discovery'],
    queryFn: ({ signal }) => api.get<DailyScan>('/paper/auto-trial/discovery', { signal }),
    enabled: currentSubTab === 'scanner', refetchInterval: 60_000, retry: false,
  });
  const eligibleMeta = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{ stocks: Array<{ symbol: string; video_watch: boolean }> }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
  });
  const videoSymbols = new Set(
    (eligibleMeta.data?.stocks ?? []).filter(s => s.video_watch).map(s => formatStockSymbol(s.symbol).toUpperCase()),
  );
  const orb = useQuery({
    queryKey: ['upstox', 'orb'],
    queryFn: ({ signal }) => api.get<OrbScan>('/upstox/scanner/orb', { signal }),
    enabled: currentSubTab === 'orb', refetchInterval: 15_000, retry: false,
  });
  const confluence = useQuery({
    queryKey: ['upstox', 'confluence'],
    queryFn: ({ signal }) => api.get<SignalScan>('/upstox/scanner/signals', { signal }),
    enabled: currentSubTab === 'signals', refetchInterval: 15_000, retry: false,
  });
  const paper = useQuery({
    queryKey: ['upstox-paper-positions'],
    enabled: currentSubTab === 'paper',
    queryFn: ({ signal }) => api.get<{ positions: Array<{
      id: string; symbol: string; quantity: number; entry_price: number; stop_loss: number;
      target: number; status: string; created_at?: string;
    }> }>('/upstox/paper/portfolio', { signal }),
    refetchInterval: 10_000,
    retry: false,
  });
  const replay = useMutation({
    mutationFn: (ticker: string) => api.post<Replay>('/timemachine/replay', {
      symbols: [ticker], strategies: ['orb'],
    }, { timeout: 45_000 }),
  });
  const openPositions = (paper.data?.positions ?? []).filter(position => position.status === 'OPEN');
  const quotes = useLiveQuotes(currentSubTab === 'paper' ? openPositions.map(row => row.symbol) : []);
  const positions = openPositions.map(position => {
    const mark = quotes.data?.[position.symbol.toUpperCase()]?.price ?? NaN;
    const pnl = (mark - position.entry_price) * position.quantity;
    return {
      id: position.id, symbol: position.symbol, side: 'LONG', qty: position.quantity,
      entryPrice: position.entry_price, currentPrice: mark, pnl,
      pnlPct: pnl / (position.entry_price * position.quantity) * 100,
      stopLoss: position.stop_loss, target: position.target, entryTime: position.created_at ?? '—',
      setup: 'Paper position',
    };
  });
  const source = currentSubTab === 'scanner' ? daily : currentSubTab === 'orb' ? orb
    : currentSubTab === 'signals' ? confluence : currentSubTab === 'paper' ? paper : null;
  const result = replay.data?.comparison[0];
  const tabContent = {
    scanner: (
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <PanelStatus text={daily.isPending ? 'Loading daily setups…'
            : daily.isError ? (daily.error instanceof ApiError && daily.error.status === 401
              ? 'Connect your API key in Paper Trading → Auto Trade to view daily setups.'
              : 'Could not refresh daily setups.')
            : daily.data?.last_session_date
              ? `Completed session ${daily.data.last_session_date} · Candles received for ${daily.data.counts.fetched ?? 0} of ${daily.data.counts.requested ?? 0} stocks`
              : 'Waiting for the first completed-session scan.'} />
          <Button size="sm" variant="outline" onClick={() => navigate('/paper-trading/eligible')}>
            View all Eligible Stocks (incl. AGP123R)
          </Button>
        </div>
        {daily.data?.reason && <PanelStatus text={daily.data.reason} />}
        {daily.data?.last_session_date && !daily.data.setups.length && <PanelStatus text="No qualifying daily setups." />}
        <ul className="divide-y divide-border">
          {daily.data?.setups.map(row => (
            <li key={row.symbol} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <strong>{formatStockSymbol(row.symbol)}</strong>
              {videoSymbols.has(formatStockSymbol(row.symbol).toUpperCase()) && <Badge variant="default" size="sm">Video</Badge>}
              <span>Close {formatQuotePrice(row.liquidity.price)}</span>
              {row.setup_tags.map(tag => <Badge key={tag} size="sm">{SETUP_LABELS[tag] ?? tag}</Badge>)}
              <Button size="sm" variant="outline" className="ml-auto" onClick={() => navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(row.symbol))}`)}>
                Chart
              </Button>
            </li>
          ))}
        </ul>
      </div>
    ),
    orb: (
      <div className="space-y-3">
        <PanelStatus text={orb.isPending ? 'Loading opening-range breakouts…'
          : orb.isError ? 'Could not refresh ORB breakouts.'
          : !orb.data?.session_open ? 'NSE regular session is closed.'
          : !orb.data.quotes_available ? 'Waiting for fresh Upstox quotes.'
          : !orb.data.ranges_available ? 'Waiting for complete opening-range candles.'
          : `${orb.data.session_date} · ${orb.data.ranges_available} opening ranges · ${orb.data.breakouts.length} qualifying breakouts`} />
        <ul className="divide-y divide-border">
          {orb.data?.breakouts.map(row => (
            <li key={row.symbol} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <strong>{formatStockSymbol(row.symbol)}</strong>
              {videoSymbols.has(formatStockSymbol(row.symbol).toUpperCase()) && <Badge variant="default" size="sm">Video</Badge>}
              <span>Range {formatQuotePrice(row.orb_low)}–{formatQuotePrice(row.orb_high)}</span>
              <span>Signal close {formatQuotePrice(row.entry_price)}</span>
              <span>Targets {formatQuotePrice(row.target_1)} / {formatQuotePrice(row.target_2)}</span>
              <FeedTime value={row.timestamp} />
              <Button size="sm" variant="outline" className="ml-auto" onClick={() => navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(row.symbol))}`)}>
                Chart
              </Button>
            </li>
          ))}
        </ul>
      </div>
    ),
    signals: (
      <div className="space-y-3">
        <PanelStatus text={confluence.isPending ? 'Loading confluence signals…'
          : confluence.isError ? 'Could not refresh confluence signals.'
          : !confluence.data?.session_open ? 'NSE regular session is closed.'
          : !confluence.data.quotes_available ? 'Waiting for fresh Upstox quotes.'
          : !confluence.data.symbols_ready ? 'Waiting for 20 completed five-minute candles.'
          : `${confluence.data.session_date} · ${confluence.data.symbols_ready} stocks evaluated · ${confluence.data.signals.length} qualified`} />
        <ul className="divide-y divide-border">
          {confluence.data?.signals.map(row => (
            <li key={row.symbol} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <strong>{formatStockSymbol(row.symbol)}</strong>
              {videoSymbols.has(formatStockSymbol(row.symbol).toUpperCase()) && <Badge variant="default" size="sm">Video</Badge>}
              <Badge variant="success" size="sm">{row.confluence_score} / 100</Badge>
              <span>Signal close {formatQuotePrice(row.ltp)}</span>
              <span>Invalidation {formatQuotePrice(row.invalidation_sl)}</span>
              <span>RSI {row.rsi.toFixed(1)}</span>
              <FeedTime value={row.signal_bar} />
              <Button size="sm" variant="outline" className="ml-auto" onClick={() => navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(row.symbol))}`)}>
                Chart
              </Button>
            </li>
          ))}
        </ul>
      </div>
    ),
    paper: (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <div>
              <CardTitle className="text-base font-semibold">Upstox paper positions</CardTitle>
              <p className="text-xs text-muted-foreground">Positions in the Upstox intraday paper ledger.</p>
            </div>
            <div className="flex items-center gap-sm">
              <Button variant="outline" size="sm" onClick={() => navigate('/paper-trading/orders')}>Open paper order ticket</Button>
              <TradeModeBadge mode="paper" />
            </div>
          </CardHeader>
          <CardBody className="p-0">
            {positions.length === 0 ? (
              <div className="h-[300px] flex flex-col items-center justify-center text-center">
                <Zap className="h-12 w-12 text-muted-foreground/50 mb-md" />
                <p className="text-muted-foreground" role="status">{paper.isError ? 'Paper positions unavailable' : paper.isPending ? 'Loading positions…' : 'No open positions'}</p>
                {paper.isError ? <Button size="sm" variant="outline" onClick={() => void paper.refetch()}>Retry paper positions</Button>
                  : !paper.isPending && <p className="mt-1 text-xs text-muted-foreground">Open positions in this paper ledger appear here.</p>}
              </div>
            ) : (
              <div className="trading-table" role="region" aria-label="Upstox paper positions" tabIndex={0}>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Side</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Qty</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Entry</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Current</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">P&L</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">P&L %</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">SL</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Target</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Entry Time</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Setup</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">State</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {positions.map((pos, index) => (
                      <tr key={pos.id} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                        <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(pos.symbol)}</td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant="success" size="sm" dot>{pos.side}</Badge>
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm">{formatNumber(pos.qty)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatCompactCurrency(pos.entryPrice)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatQuotePrice(pos.currentPrice)}</td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-sm" style={{ color: pos.pnl >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>{formatQuotePrice(pos.pnl)}</td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-sm" style={{ color: pos.pnlPct >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>{formatQuoteChange(pos.pnlPct)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-destructive">{formatCompactCurrency(pos.stopLoss)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatCompactCurrency(pos.target)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{pos.entryTime}</td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant="default" size="sm" className="text-[10px]">{pos.setup}</Badge>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <PositionStateBadge status="OPEN" />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardBody>
        </Card>
      </div>
    ),
    backtest: (
      <div className="space-y-4">
        <form className="flex flex-wrap items-end gap-3" onSubmit={event => {
          event.preventDefault();
          if (symbol.trim()) replay.mutate(symbol.trim().toUpperCase());
        }}>
          <label className="flex flex-col gap-1 text-sm">
            NSE symbol
            <input className="rounded border border-border bg-background px-3 py-2" value={symbol}
              onChange={event => setSymbol(event.target.value)} required maxLength={30} />
          </label>
          <Button type="submit" disabled={replay.isPending || !symbol.trim()}>
            {replay.isPending ? 'Running replay…' : 'Run ORB replay'}
          </Button>
        </form>
        <PanelStatus text={replay.isError
          ? (replay.error instanceof ApiError && replay.error.status === 401
            ? 'Connect your API key in Paper Trading → Auto Trade to run a replay.'
            : 'Replay unavailable. Check the symbol and market-data coverage.')
          : replay.data
            ? `${replay.variables} · ${replay.data.sessions.length} sessions · ${replay.data.sessions[0]} to ${replay.data.sessions.at(-1)}`
            : 'Uses available five-minute candles from the latest 60-day window.'} />
        {result && <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-5">
          {[
            ['Fills', String(result.fills)], ['Gross P&L', formatQuotePrice(result.gross_pnl)],
            ['Estimated costs', formatQuotePrice(result.estimated_costs)], ['Net P&L', formatQuotePrice(result.net_pnl)],
            ['Max drawdown', formatQuotePrice(result.max_drawdown)],
          ].map(([label, value]) => <div key={label} className="rounded bg-muted/40 p-3">
            <dt className="text-muted-foreground">{label}</dt><dd className="font-mono font-semibold">{value}</dd>
          </div>)}
        </dl>}
      </div>
    ),
  };

  return (
    <div className="trading-workspace space-y-lg md:space-y-xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-sm text-2xl font-bold text-foreground">
          <Zap className="h-6 w-6 text-warning" aria-hidden="true" /> Upstox Intraday Terminal
        </h1>
        {source && <Button variant="outline" size="sm" onClick={() => void source.refetch()} disabled={source.isFetching}>
          <RefreshCw className={cn('h-4 w-4', source.isFetching && 'animate-spin')} aria-hidden="true" />
          Refresh
        </Button>}
      </div>
      {/* Sub-tab Navigation Strip */}
      <div role="tablist" aria-label="Upstox intraday sections" className="flex items-center gap-1 overflow-x-auto p-1 rounded-lg bg-card border border-border">
        {SUB_TABS.map((tab) => {
          const Icon = tab.icon;
          const isActive = currentSubTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => {
                setActiveSubTab('upstox', tab.id);
                navigate(`/upstox/${tab.id}`);
              }}
              className={cn(
                'flex items-center gap-2 min-h-[44px] sm:min-h-0 px-3 py-2 rounded-md text-sm font-medium transition-colors whitespace-nowrap shrink-0',
                isActive
                  ? 'bg-primary text-on-primary font-semibold shadow-1'
                  : 'text-muted-foreground hover:bg-muted hover:text-foreground'
              )}
            >
              <Icon className="h-4 w-4" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      <Card className="card-dashboard">
        <CardHeader className="p-0 px-lg pb-lg">
          <CardTitle className="text-base font-semibold">
            {SUB_TABS.find(tab => tab.id === currentSubTab)?.label}
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          {tabContent[currentSubTab as keyof typeof tabContent]}
        </CardBody>
      </Card>
    </div>
  );
}

export default UpstoxIntraday;
