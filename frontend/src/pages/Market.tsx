import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { api } from '@/api/client';
import { queries } from '@/api/endpoints';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { ResearchSortHeader, ResearchTableRegion, useResearchSort } from '@/features/research/researchTable';
import { formatResearchPriceChange, formatResearchVolume } from '@/features/research/format';
import '@/features/research/research.css';
import { formatQuoteChange, formatQuotePrice, MARKET_INDEX_LABELS, useLiveQuotes } from '@/api/liveQuotes';

import * as React from 'react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Table, TableHeader, TableRow, TableHeaderCell, TableCell } from '@/components/ui/table';
import { Activity, TrendingUp, TrendingDown, DollarSign, ArrowUpRight, PieChart, BarChart2, Gauge, RefreshCw } from 'lucide-react';
import { cn } from '@/components/ui/cn';

interface MarketBreadth {
  session_date: string | null;
  as_of: string | null;
  covered: number;
  total: number;
  advances: number | null;
  declines: number | null;
  unchanged: number | null;
}

interface InstitutionalFlow {
  buyValue?: number;
  sellValue?: number;
  netValue?: number;
}

interface InstitutionalFlows {
  date?: string;
  fii?: InstitutionalFlow;
  dii?: InstitutionalFlow;
  error?: string;
}

function formatFlow(value: number | undefined) {
  return typeof value === 'number' && Number.isFinite(value)
    ? value.toLocaleString('en-IN', { maximumFractionDigits: 2 })
    : '—';
}

export function Market() {
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = React.useState<'indices' | 'breadth' | 'sectors' | 'flows'>('indices');

  const sectors = useQuery({
    ...queries.sectors(),
    enabled: activeTab === 'sectors',
    refetchInterval: activeTab === 'sectors' ? 60_000 : false,
  });
  const breadth = useQuery({
    queryKey: ['market', 'breadth'],
    queryFn: ({ signal }) => api.get<MarketBreadth>('/market/breadth', { signal }),
    refetchInterval: 60_000,
    retry: false,
  });
  const flows = useQuery({
    queryKey: ['market', 'institutional-flows'],
    queryFn: async ({ signal }) => {
      const result = await api.get<InstitutionalFlows>('/downstox/fii-dii', { signal });
      if (result.error) throw new Error(result.error);
      return result;
    },
    enabled: activeTab === 'flows',
    staleTime: 5 * 60_000,
    refetchInterval: activeTab === 'flows' ? 5 * 60_000 : false,
    retry: false,
  });
  const quotes = useLiveQuotes(Object.keys(MARKET_INDEX_LABELS));
  const indices = Object.entries(MARKET_INDEX_LABELS).flatMap(([symbol, name]) => {
    const quote = quotes.data?.[symbol];
    if (!quote) return [];
    return [{
      ...quote, symbol: name, name, changePct: quote.changePercent,
      high: quote.dayHigh, low: quote.dayLow,
      signal: quote.change > 0 ? 'BULLISH' : quote.change < 0 ? 'BEARISH' : 'NEUTRAL',
    }];
  });
  const indicesSort = useResearchSort<'symbol' | 'price' | 'change' | 'changePct' | 'volume'>('symbol');
  const sectorSort = useResearchSort<'name' | 'change' | 'stocks'>('change', 'desc');
  const sortedIndices = indicesSort.order(indices, (row, key) => row[key]);
  const sectorRows = (sectors.data ?? []).map(row => {
    const covered = (row.advancing ?? 0) + (row.declining ?? 0) + (row.unchanged ?? 0);
    return {
      name: row.sector ?? row.name ?? 'Unknown',
      change: covered ? row.changePct ?? row.change : undefined,
      stocks: row.stocks ?? row.stockCount ?? 0,
      covered,
      leader: row.topGainer?.symbol,
    };
  });
  const sortedSectors = sectorSort.order(sectorRows, (row, key) => row[key]);
  const breadthData = breadth.data;
  const advanceDecline = breadthData?.advances != null && breadthData.declines
    ? (breadthData.advances / breadthData.declines).toFixed(2)
    : '—';
  const advCount = breadthData?.advances ?? 0;
  const decCount = breadthData?.declines ?? 0;
  const unchCount = breadthData?.unchanged ?? 0;
  const totalBreadth = Math.max(1, advCount + decCount + unchCount);
  const advPct = breadthData?.advances != null ? (advCount / totalBreadth) * 100 : 0;
  const decPct = breadthData?.declines != null ? (decCount / totalBreadth) * 100 : 0;
  const unchPct = Math.max(0, 100 - advPct - decPct);
  const mood = breadthData?.advances == null || breadthData?.declines == null
    ? null
    : advPct >= 58
      ? { label: 'Risk-On', variant: 'success' as const }
      : decPct >= 58
        ? { label: 'Risk-Off', variant: 'destructive' as const }
        : { label: 'Balanced', variant: 'warning' as const };
  const isRefreshing = quotes.isFetching || breadth.isFetching || sectors.isFetching || flows.isFetching;
  const handleRefresh = () => {
    void quotes.refetch();
    void breadth.refetch();
    if (activeTab === 'sectors') void sectors.refetch();
    if (activeTab === 'flows') void flows.refetch();
  };
  const vix = quotes.data?.['^INDIAVIX'];
  const nseMood = useQuery({
    queryKey: ['nse-mcp', 'mood'],
    queryFn: ({ signal }) => api.get<{
      data?: {
        date?: string;
        india_vix?: { level?: number; change_1d_pct?: number };
        index_breadth?: { up?: number; down?: number; reading?: string; equity_indices?: number };
        stock_breadth?: { up?: number; down?: number; reading?: string; stocks?: number; up_pct?: number };
      };
    }>('/nse-mcp/mood', { signal }),
    staleTime: 300_000,
    retry: 1,
  });
  const nseValuation = useQuery({
    queryKey: ['nse-mcp', 'valuation-nifty50'],
    queryFn: ({ signal }) => api.get<{
      data?: {
        current?: { pe?: number; pb?: number; div_yield?: number };
        pe?: number | { current?: number; percentile?: number };
        pb?: number | { current?: number; percentile?: number };
        div_yield?: number | { current?: number; percentile?: number };
        div_yield_pct?: number | { current?: number; percentile?: number };
        date?: string;
      };
    }>('/nse-mcp/valuation/Nifty%2050', { signal }),
    staleTime: 900_000,
    retry: 1,
  });
  const metricValue = (v: unknown): number | string => {
    if (typeof v === 'number') return v;
    if (v && typeof v === 'object' && 'current' in v && typeof (v as { current?: unknown }).current === 'number') {
      return (v as { current: number }).current;
    }
    return '—';
  };
  const metricPercentile = (v: unknown): number | undefined => {
    if (v && typeof v === 'object' && 'percentile' in v && typeof (v as { percentile?: unknown }).percentile === 'number') {
      return (v as { percentile: number }).percentile;
    }
    return undefined;
  };
  const valData = nseValuation.data?.data;
  const peVal = valData?.current?.pe ?? metricValue(valData?.pe);
  const pbVal = valData?.current?.pb ?? metricValue(valData?.pb);
  const divYieldVal = valData?.current?.div_yield ?? metricValue(valData?.div_yield_pct ?? valData?.div_yield);
  const pePct = metricPercentile(valData?.pe);

  return (
    <div className="research-workspace space-y-4 md:space-y-6">
      {/* Header with tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Activity className="h-5 w-5 text-primary" />
          <h1 className="text-xl font-semibold">Market Pulse & Breadth</h1>
          <Badge variant={quotes.isError ? "warning" : "default"}>{quotes.isError ? 'Quotes unavailable' : quotes.isPending ? 'Loading quotes' : 'Quotes auto-refresh'}</Badge>
          {mood && <Badge variant={mood.variant} size="sm" dot>{mood.label}</Badge>}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={handleRefresh} disabled={isRefreshing}>
            <RefreshCw className={cn('h-3.5 w-3.5', isRefreshing && 'animate-spin')} />
            Refresh
          </Button>
          <div className="flex gap-1 bg-muted/50 p-1 rounded-lg" role="tablist" aria-label="Market sections">
          {[
            { id: 'indices', label: 'Indices', icon: BarChart2 },
            { id: 'breadth', label: 'Breadth', icon: PieChart },
            { id: 'sectors', label: 'Sectors', icon: Gauge },
            { id: 'flows', label: 'FII/DII', icon: DollarSign },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeTab === tab.id}
              onClick={() => setActiveTab(tab.id as typeof activeTab)}
              className={cn(
                'flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-md transition-colors',
                activeTab === tab.id
                  ? 'bg-primary text-on-primary shadow-1'
                  : 'text-muted-foreground hover:bg-muted hover:text-foreground'
              )}
            >
              <tab.icon className="h-3.5 w-3.5" />
              <span>{tab.label}</span>
            </button>
          ))}
          </div>
        </div>
      </div>

      {/* Always-visible breadth summary strip */}
      {breadthData?.advances != null && breadthData?.declines != null && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-muted/20 px-4 py-2 text-xs">
          <span className="font-medium text-bullish">Advances {advCount} ({advPct.toFixed(0)}%)</span>
          <span className="font-medium text-bearish">Declines {decCount} ({decPct.toFixed(0)}%)</span>
          <span className="text-muted-foreground">A/D {advanceDecline}</span>
          <div className="h-2 min-w-[140px] flex-1 overflow-hidden rounded-full bg-muted flex">
            <div className="transition-all" style={{ width: `${advPct}%`, backgroundColor: '#22c55e' }} />
            <div className="bg-muted-foreground/40 transition-all" style={{ width: `${unchPct}%` }} />
            <div className="transition-all" style={{ width: `${decPct}%`, backgroundColor: '#ef4444' }} />
          </div>
          {breadthData.session_date && <span className="text-muted-foreground">Session {breadthData.session_date}</span>}
        </div>
      )}

      {/* Market Indices Tab */}
      {activeTab === 'indices' && (
        <div className="space-y-4">
          {/* Top Row: Key Indices Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 md:gap-4">
            {indices.slice(0, 4).map((index) => (
              <Card
                key={index.symbol}
                className="cursor-pointer hover:shadow-2 hover:border-primary/40 transition-all"
                onClick={() => navigate(`/chart?symbol=${encodeURIComponent(index.name)}`)}
              >
                <CardBody className="p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <h3 className="text-sm font-semibold text-foreground truncate">{index.name}</h3>
                        <Badge
                          variant={index.signal === 'BULLISH' ? 'success' : index.signal === 'BEARISH' ? 'destructive' : 'warning'}
                          size="sm"
                          dot
                        >
                          {index.signal}
                        </Badge>
                      </div>
                      <p className="text-2xl font-bold font-mono mt-1.5 tabular-nums">
                        ₹{index.price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                      </p>
                    </div>
                    <div className="text-right shrink-0">
                      <p className={cn(
                        'text-sm font-semibold font-mono tabular-nums',
                        index.changePct >= 0 ? 'text-bullish' : 'text-bearish'
                      )}>
                        {index.changePct >= 0 ? '+' : ''}{index.changePct.toFixed(2)}%
                      </p>
                      <p className={cn(
                        'text-xs font-mono mt-0.5 tabular-nums',
                        index.change >= 0 ? 'text-bullish' : 'text-bearish'
                      )}>
                        {formatResearchPriceChange(index.change)}
                      </p>
                    </div>
                  </div>

                  <div className="mt-3 pt-2.5 border-t border-border/50 flex items-center justify-between text-[11px] font-mono">
                    <span className="text-muted-foreground">H <span className="text-foreground">{formatQuotePrice(index.high)}</span></span>
                    <span className="text-muted-foreground">L <span className="text-foreground">{formatQuotePrice(index.low)}</span></span>
                  </div>
                </CardBody>
              </Card>
            ))}
          </div>

          {/* Full Indices Table */}
          <Card>
            <CardHeader className="p-4 pb-2 flex flex-row items-center justify-between">
              <CardTitle className="text-base font-semibold">All Indices</CardTitle>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <TrendingUp className="h-3 w-3 text-bullish" />
                <span>{indices.filter(i => i.changePct > 0).length} Up</span>
                <TrendingDown className="h-3 w-3 text-bearish ml-2" />
                <span>{indices.filter(i => i.changePct < 0).length} Down</span>
              </div>
            </CardHeader>
            <CardBody className="p-0">
              <ResearchTableRegion label="All indices, scroll for more columns">
              <Table aria-label="All indices">
                <TableHeader>
                  <TableRow>
                    <ResearchSortHeader direction={indicesSort.key === 'symbol' ? indicesSort.direction : undefined} onSort={() => indicesSort.select('symbol')}>Index</ResearchSortHeader>
                    <ResearchSortHeader numeric direction={indicesSort.key === 'price' ? indicesSort.direction : undefined} onSort={() => indicesSort.select('price', 'desc')}>Last price</ResearchSortHeader>
                    <ResearchSortHeader numeric direction={indicesSort.key === 'change' ? indicesSort.direction : undefined} onSort={() => indicesSort.select('change', 'desc')}>Change</ResearchSortHeader>
                    <ResearchSortHeader numeric direction={indicesSort.key === 'changePct' ? indicesSort.direction : undefined} onSort={() => indicesSort.select('changePct', 'desc')}>Change %</ResearchSortHeader>
                    <TableHeaderCell>High / Low</TableHeaderCell>
                    <ResearchSortHeader numeric direction={indicesSort.key === 'volume' ? indicesSort.direction : undefined} onSort={() => indicesSort.select('volume', 'desc')}>Volume</ResearchSortHeader>
                    <TableHeaderCell>Signal</TableHeaderCell>
                  </TableRow>
                </TableHeader>
                <tbody>
                  {quotes.isError && !indices.length && <TableRow><TableCell colSpan={7}>
                    <span role="status">Index quotes unavailable.</span> <button className="underline" onClick={() => void quotes.refetch()}>Retry</button>
                  </TableCell></TableRow>}
                  {sortedIndices.map((index) => (
                    <TableRow key={index.symbol} hover className="cursor-pointer" onClick={() => navigate(`/chart?symbol=${encodeURIComponent(index.name)}`)}>
                      <TableCell className="font-semibold text-foreground">{formatStockSymbol(index.symbol)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatQuotePrice(index.price)}</TableCell>
                      <TableCell className={cn('text-right tabular-nums', index.change >= 0 ? 'text-bullish' : 'text-bearish')}>
                        {formatResearchPriceChange(index.change)}
                      </TableCell>
                      <TableCell className={cn('text-right tabular-nums font-semibold', index.changePct >= 0 ? 'text-bullish' : 'text-bearish')}>
                        {formatQuoteChange(index.changePct)}
                      </TableCell>
                      <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground">
                        {formatQuotePrice(index.high)} / {formatQuotePrice(index.low)}
                      </TableCell>
                      <TableCell className="text-right tabular-nums text-muted-foreground">{formatResearchVolume(index.volume)}</TableCell>
                      <TableCell>
                        <Badge
                          variant={index.signal === 'BULLISH' ? 'success' : index.signal === 'BEARISH' ? 'destructive' : 'warning'}
                          size="sm"
                          dot
                        >
                          {index.signal}
                        </Badge>
                      </TableCell>
                    </TableRow>
                  ))}
                </tbody>
              </Table>
              </ResearchTableRegion>
            </CardBody>
          </Card>
        </div>
      )}

      {activeTab === 'breadth' && (
        <div className="space-y-4">
          <p role="status" className="text-sm text-muted-foreground">
            {breadth.isError ? 'Could not refresh market breadth. ' : ''}
            {breadth.isPending ? 'Loading market breadth…' : breadthData?.session_date
              ? `Tracked NSE stocks · ${breadthData.covered} of ${breadthData.total} covered · Latest quote session ${breadthData.session_date}`
              : breadthData ? 'Market breadth unavailable for tracked NSE stocks.' : ''}
            {breadthData?.as_of && <> · Latest trade <time dateTime={breadthData.as_of}>
              {new Date(breadthData.as_of).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata' })} IST
            </time></>}
          </p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: 'Advances', value: breadthData?.advances, icon: TrendingUp, color: 'text-bullish' },
              { label: 'Declines', value: breadthData?.declines, icon: TrendingDown, color: 'text-bearish' },
              { label: 'Unchanged', value: breadthData?.unchanged, icon: PieChart, color: 'text-muted-foreground' },
              { label: 'A/D ratio', value: advanceDecline, icon: ArrowUpRight, color: 'text-primary' },
            ].map(({ label, value, icon: Icon, color }) => (
              <Card key={label}>
                <CardBody className="flex items-center justify-between p-4">
                  <div>
                    <p className="text-xs font-medium text-muted-foreground">{label}</p>
                    <p className={cn('mt-1 font-mono text-2xl font-bold', color)}>{value ?? '—'}</p>
                  </div>
                  <Icon className={cn('h-6 w-6', color)} aria-hidden="true" />
                </CardBody>
              </Card>
            ))}
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {breadthData?.advances != null && breadthData?.declines != null && (
              <Card>
                <CardHeader className="p-4 pb-2">
                  <CardTitle className="text-base font-semibold">Advance / Decline Split</CardTitle>
                </CardHeader>
                <CardBody className="space-y-3 p-4">
                  <div className="h-4 w-full overflow-hidden rounded-full bg-muted flex">
                    <div className="transition-all" style={{ width: `${advPct}%`, backgroundColor: '#22c55e' }} />
                    <div className="bg-muted-foreground/40 transition-all" style={{ width: `${unchPct}%` }} />
                    <div className="transition-all" style={{ width: `${decPct}%`, backgroundColor: '#ef4444' }} />
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-center text-xs">
                    <div className="rounded bg-success/10 p-2">
                      <p className="font-semibold text-bullish">{advPct.toFixed(1)}%</p>
                      <p className="text-muted-foreground">Advancing ({advCount})</p>
                    </div>
                    <div className="rounded bg-muted/50 p-2">
                      <p className="font-semibold text-foreground">{unchPct.toFixed(1)}%</p>
                      <p className="text-muted-foreground">Unchanged ({unchCount})</p>
                    </div>
                    <div className="rounded bg-destructive/10 p-2">
                      <p className="font-semibold text-bearish">{decPct.toFixed(1)}%</p>
                      <p className="text-muted-foreground">Declining ({decCount})</p>
                    </div>
                  </div>
                </CardBody>
              </Card>
            )}
            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="text-base font-semibold">India VIX</CardTitle>
              </CardHeader>
              <CardBody className="p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-xs text-muted-foreground">Current VIX</p>
                    <h3 className="text-3xl font-bold font-mono text-foreground">{vix?.price ?? '—'}</h3>
                  </div>
                  {vix && <Badge variant={vix.changePercent <= 0 ? 'success' : 'destructive'} size="sm">
                    {formatQuoteChange(vix.changePercent)}
                  </Badge>}
                </div>
                <div className="grid grid-cols-2 gap-4 text-center">
                  <div className="rounded bg-muted/50 p-2">
                    <p className="text-xs text-muted-foreground">Day high</p>
                    <p className="font-mono font-semibold">{vix?.dayHigh ?? '—'}</p>
                  </div>
                  <div className="rounded bg-muted/50 p-2">
                    <p className="text-xs text-muted-foreground">Day low</p>
                    <p className="font-mono font-semibold">{vix?.dayLow ?? '—'}</p>
                  </div>
                </div>
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {/* Sectors Tab */}
      {activeTab === 'sectors' && (
        <Card>
          <CardHeader className="p-4 pb-2 flex flex-row items-center justify-between">
            <CardTitle className="text-base font-semibold">Sector Performance</CardTitle>
            <span role="status" className="text-xs text-muted-foreground">
              {sectors.isError ? 'Could not refresh sectors' : sectors.isPending ? 'Loading sectors…' : 'Tracked NSE stocks'}
            </span>
          </CardHeader>
          <CardBody className="p-0">
            <ResearchTableRegion label="Sector performance, scroll for more columns">
            <Table aria-label="Sector performance">
              <TableHeader>
                <TableRow>
                  <ResearchSortHeader direction={sectorSort.key === 'name' ? sectorSort.direction : undefined} onSort={() => sectorSort.select('name')}>Sector</ResearchSortHeader>
                  <ResearchSortHeader numeric direction={sectorSort.key === 'change' ? sectorSort.direction : undefined} onSort={() => sectorSort.select('change', 'desc')}>Change %</ResearchSortHeader>
                  <ResearchSortHeader numeric direction={sectorSort.key === 'stocks' ? sectorSort.direction : undefined} onSort={() => sectorSort.select('stocks', 'desc')}>Quote coverage</ResearchSortHeader>
                  <TableHeaderCell>Top mover</TableHeaderCell>
                  <TableHeaderCell>Signal</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <tbody>
                {!sectors.isPending && !sortedSectors.length && <TableRow>
                  <TableCell colSpan={5}>Sector data unavailable.</TableCell>
                </TableRow>}
                {sortedSectors.map((sector) => (
                  <TableRow key={sector.name} hover className="cursor-pointer" onClick={() => navigate('/screener')}>
                    <TableCell className="font-semibold text-foreground">{sector.name}</TableCell>
                    <TableCell className={cn('text-right tabular-nums font-semibold', sector.change === undefined ? 'text-muted-foreground' : sector.change >= 0 ? 'text-bullish' : 'text-bearish')}>
                      {sector.change === undefined ? '—' : formatQuoteChange(sector.change)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums text-muted-foreground">{sector.covered} / {sector.stocks}</TableCell>
                    <TableCell className="font-mono text-sm">
                      {sector.leader ? (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(sector.leader!))}`);
                          }}
                          className="hover:text-primary transition-colors"
                        >
                          {formatStockSymbol(sector.leader)}
                        </button>
                      ) : '—'}
                    </TableCell>
                    <TableCell>
                      {sector.change === undefined ? '—' : <Badge
                        variant={sector.change > 0.5 ? 'success' : sector.change < -0.5 ? 'destructive' : 'warning'}
                        size="sm"
                        dot
                      >
                        {sector.change > 0.5 ? 'BULLISH' : sector.change < -0.5 ? 'BEARISH' : 'NEUTRAL'}
                      </Badge>}
                    </TableCell>
                  </TableRow>
                ))}
              </tbody>
            </Table>
            </ResearchTableRegion>
          </CardBody>
        </Card>
      )}

      {activeTab === 'flows' && (
        <div className="space-y-4">
          <p role="status" className="text-sm text-muted-foreground">
            {flows.isError ? 'Could not refresh institutional flows. ' : ''}
            {flows.isPending ? 'Loading institutional flows…' : flows.data?.date
              ? `Downstox · Latest reported session ${flows.data.date} · ₹ crore`
              : flows.data ? 'Dated institutional flows unavailable.' : ''}
          </p>
          {flows.data?.date && <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {[
              { label: 'FII', flow: flows.data.fii },
              { label: 'DII', flow: flows.data.dii },
            ].map(({ label, flow }) => (
              <Card key={label}>
                <CardHeader className="p-4 pb-2">
                  <CardTitle className="text-base font-semibold">{label} cash flows</CardTitle>
                </CardHeader>
                <CardBody className="grid grid-cols-3 gap-4 p-4">
                  {[
                    { label: 'Buy value', value: flow?.buyValue },
                    { label: 'Sell value', value: flow?.sellValue },
                    { label: 'Net value', value: flow?.netValue },
                  ].map(item => (
                    <div key={item.label} className="rounded-lg bg-muted/50 p-3">
                      <p className="text-xs text-muted-foreground">{item.label}</p>
                      <p className="font-mono text-lg font-bold tabular-nums">{formatFlow(item.value)}</p>
                    </div>
                  ))}
                </CardBody>
              </Card>
            ))}
          </div>}
        </div>
      )}
      {nseMood.data?.data && (
        <Card>
          <CardHeader className="p-4 pb-2">
            <CardTitle className="text-base font-semibold">
              NSE Official Market Mood &amp; Valuation
              {nseMood.data.data.date && <span className="ml-2 text-xs font-normal text-muted-foreground">({nseMood.data.data.date})</span>}
            </CardTitle>
          </CardHeader>
          <CardBody className="grid grid-cols-2 gap-3 p-4 sm:grid-cols-4">
            <div className="rounded-lg bg-muted/40 p-3">
              <p className="text-xs text-muted-foreground">India VIX</p>
              <p className="font-mono text-lg font-bold tabular-nums">{nseMood.data.data.india_vix?.level ?? '—'}</p>
              {nseMood.data.data.india_vix?.change_1d_pct != null && (
                <p className={cn('font-mono text-xs', nseMood.data.data.india_vix.change_1d_pct <= 0 ? 'text-bullish' : 'text-destructive')}>
                  {nseMood.data.data.india_vix.change_1d_pct >= 0 ? '+' : ''}{nseMood.data.data.india_vix.change_1d_pct}% (1D)
                </p>
              )}
            </div>
            <div className="rounded-lg bg-muted/40 p-3">
              <p className="text-xs text-muted-foreground">Index Breadth</p>
              <p className="font-mono text-sm font-semibold">
                {nseMood.data.data.index_breadth?.up ?? 0} up / {nseMood.data.data.index_breadth?.down ?? 0} down
              </p>
              <p className="text-xs capitalize text-muted-foreground">{nseMood.data.data.index_breadth?.reading ?? '—'}</p>
            </div>
            <div className="rounded-lg bg-muted/40 p-3">
              <p className="text-xs text-muted-foreground">NSE Equity Breadth</p>
              <p className="font-mono text-sm font-semibold">
                {nseMood.data.data.stock_breadth?.up ?? 0} up / {nseMood.data.data.stock_breadth?.down ?? 0} down
              </p>
              <p className="text-xs text-muted-foreground">
                {nseMood.data.data.stock_breadth?.up_pct ?? 0}% advancing · {nseMood.data.data.stock_breadth?.stocks ?? 0} stocks
              </p>
            </div>
            <div className="rounded-lg bg-muted/40 p-3">
              <p className="text-xs text-muted-foreground">Nifty 50 Valuation</p>
              <p className="font-mono text-sm font-semibold">
                P/E {peVal} · P/B {pbVal}
              </p>
              <p className="text-xs text-muted-foreground">
                Div Yield {divYieldVal}%{pePct !== undefined ? ` · P/E ${pePct}th pct` : ''}
              </p>
            </div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

export default Market;
