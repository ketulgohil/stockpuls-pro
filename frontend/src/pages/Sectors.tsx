import { formatStockSymbol } from '@/lib/stockSymbol';
import { formatQuoteChange } from '@/api/liveQuotes';
import { formatResearchMarketCap } from '@/features/research/format';
import '@/features/research/research.css';

import { useMemo, useState } from 'react';
import { Layers, TrendingUp, TrendingDown, BarChart2, Search, RefreshCw } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';
import { useQuery } from '@tanstack/react-query';
import { queries, type SectorPerformance } from '@/api/endpoints';

interface Sector {
  id: string;
  name: string;
  performance: number;
  marketCap: number;
  peRatio: number;
  stocksCount: number;
  advancing: number | null;
  declining: number | null;
  unchanged: number;
  topStock: string;
  topStockChange?: number;
  topStockSymbol: string;
  topLoser: string | null;
  topLoserChange: number | null;
  description: string;
}

const getPerformanceColor = (perf: number): string => {
  if (perf > 1) return 'text-bullish';
  if (perf < -1) return 'text-bearish';
  if (perf > 0) return 'text-bullish';
  if (perf < 0) return 'text-bearish';
  return 'text-muted-foreground';
};

const getPerformanceBg = (perf: number): string => {
  if (perf > 1) return 'bg-bullish/10 border-bullish/20';
  if (perf < -1) return 'bg-destructive/10 border-destructive/20';
  if (perf > 0) return 'bg-bullish/5 border-bullish/10';
  if (perf < 0) return 'bg-destructive/5 border-destructive/10';
  return 'bg-muted border-border/50';
};

export function Sectors() {
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState<'performance' | 'marketCap' | 'name'>('performance');

  const { data: sectors = [], isLoading, error, refetch, dataUpdatedAt } = useQuery({
    ...queries.sectors(),
    select: (data: SectorPerformance[]): Sector[] => data.map(s => {
      const name = s.sector || s.name || 'Unknown';
      const performance = Number(s.changePct ?? s.change ?? 0);
      const stocksCount = Number(s.stocks ?? s.stockCount ?? s.symbols?.length ?? 0);
      const advancing = typeof s.advancing === 'number' ? s.advancing : null;
      const declining = typeof s.declining === 'number' ? s.declining : null;
      const unchanged = typeof s.unchanged === 'number' ? s.unchanged : 0;
      const fallbackTop = s.symbols?.[0] ? formatStockSymbol(s.symbols[0]) : 'N/A';
      const topStockSymbol = s.topGainer?.symbol || fallbackTop;
      const topStockChange = typeof s.topGainer?.changePct === 'number' ? s.topGainer.changePct : undefined;
      const description =
        advancing !== null && declining !== null
          ? `Adv: ${advancing}, Dec: ${declining}`
          : s.symbols?.length
            ? s.symbols.slice(0, 3).map(sym => formatStockSymbol(sym)).join(', ')
            : `${stocksCount} stocks`;

      return {
        id: name,
        name,
        performance,
        marketCap: Number(s.marketCap ?? 0),
        peRatio: Number(s.peRatio ?? 0),
        stocksCount,
        advancing,
        declining,
        unchanged,
        topStock: topStockSymbol,
        topStockChange,
        topStockSymbol,
        topLoser: s.topLoser?.symbol ?? null,
        topLoserChange: typeof s.topLoser?.changePct === 'number' ? s.topLoser.changePct : null,
        description,
      };
    }),
    refetchInterval: 60000,
  });

  const rankById = useMemo(() => {
    const ranked = [...sectors].sort((a, b) => b.performance - a.performance);
    return new Map(ranked.map((s, idx) => [s.id, idx + 1]));
  }, [sectors]);

  const filteredSectors = useMemo(() => {
    let result = [...sectors];

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(s =>
        s.name.toLowerCase().includes(query) ||
        s.topStock.toLowerCase().includes(query) ||
        s.topStockSymbol.toLowerCase().includes(query)
      );
    }

    result.sort((a, b) => sortBy === 'name' ? a.name.localeCompare(b.name) : (b[sortBy] ?? -Infinity) - (a[sortBy] ?? -Infinity));

    return result;
  }, [sectors, searchQuery, sortBy]);

  return (
    <div className="research-workspace space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Layers className="h-6 w-6 text-primary" aria-hidden="true" />
            Sector Performance
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Sector rotation tracker, industry group relative strength, and top stock momentum
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={() => refetch()} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false }) + ' IST' : '—'}
          </span>
        </div>
      </div>

      {/* Search & Controls */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-col sm:flex-row gap-md items-start sm:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <Input
                type="text"
                aria-label="Search sectors or top stocks"
                placeholder="Search sectors or top stocks…"
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                className="pl-10 h-9"
              />
            </div>
            <div className="flex flex-wrap items-center gap-sm text-sm text-muted-foreground">
              <label className="flex items-center gap-2">Sort by
                <select className="rounded-md border bg-card px-2 py-1"
                  value={sortBy} onChange={event => setSortBy(event.target.value as typeof sortBy)}>
                  <option value="performance">Change %</option>
                  <option value="marketCap">Market cap</option>
                  <option value="name">Sector name</option>
                </select>
              </label>
              <span>{filteredSectors.length} of {sectors.length} sectors</span>
              <Badge variant="default" className="text-xs">
                NSE
              </Badge>
            </div>
          </div>
        </CardBody>
      </Card>

      {error && (
        <Card className="card-dashboard border-destructive/30">
          <CardBody className="p-lg flex items-center gap-md">
            <svg className="h-5 w-5 text-destructive flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
            <p className="text-sm text-destructive" role="status">Sector data unavailable.</p>
            <Button variant="ghost" size="sm" onClick={() => refetch()} className="ml-auto">Retry</Button>
          </CardBody>
        </Card>
      )}

      {/* Sector Grid */}
      {!error && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-md">
          {isLoading ? (
            [...Array(8)].map((_, i) => (
              <Card key={i} className="card-dashboard animate-pulse">
                <CardBody className="p-lg space-y-sm">
                  <div className="h-6 w-3/4 skeleton rounded" />
                  <div className="h-8 w-24 skeleton rounded-full" />
                  <div className="h-4 w-1/2 skeleton rounded" />
                  <div className="h-4 w-1/3 skeleton rounded mt-2" />
                </CardBody>
              </Card>
            ))
          ) : filteredSectors.length === 0 ? (
            <div className="col-span-full">
              <Card className="card-dashboard">
                <CardBody className="p-lg flex flex-col items-center justify-center py-12 text-center">
                  <Search className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                  <p className="text-muted-foreground">No sectors match your search</p>
                  <p className="text-xs text-muted-foreground/70 mt-xs">Try adjusting your search terms</p>
                </CardBody>
              </Card>
            </div>
          ) : (
            filteredSectors.map((sector, index) => (
              <Card
                key={sector.id}
                className={cn('card-dashboard transition-[box-shadow] duration-base hover:shadow-3', getPerformanceBg(sector.performance))}
                style={{ animationDelay: `${index * 40}ms` }}
              >
                <CardBody className="p-lg space-y-md">
                  {/* Sector Header */}
                  <div className="flex items-start justify-between gap-md">
                    <div className="flex-1 min-w-0">
                      <h3 className="font-semibold text-foreground truncate">{sector.name}</h3>
                      <p className="text-xs text-muted-foreground mt-xs line-clamp-1">{sector.description}</p>
                    </div>
                    <Badge
                      variant={sector.performance > 0 ? 'success' : sector.performance < 0 ? 'destructive' : 'default'}
                      size="sm"
                      className={cn('font-mono', getPerformanceColor(sector.performance))}
                    >
                      {formatQuoteChange(sector.performance)}
                    </Badge>
                  </div>

                  {/* Top Stock */}
                  <div className="flex items-center justify-between p-sm bg-muted/30 rounded-lg border border-border/50">
                    <div className="flex items-center gap-sm min-w-0">
                      <div className={cn('w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0', (sector.topStockChange ?? 0) >= 0 ? 'bg-bullish/10' : 'bg-bearish/10')}>
                        {(sector.topStockChange ?? 0) >= 0 ? (
                          <TrendingUp className={cn('h-4 w-4', (sector.topStockChange ?? 0) >= 0 ? 'text-bullish' : 'text-bearish')} aria-hidden="true" />
                        ) : (
                          <TrendingDown className={cn('h-4 w-4', (sector.topStockChange ?? 0) >= 0 ? 'text-bullish' : 'text-bearish')} aria-hidden="true" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <p className="font-medium text-foreground truncate">{formatStockSymbol(sector.topStock)}</p>
                        <p className="text-xs text-muted-foreground font-mono">{formatStockSymbol(sector.topStockSymbol)}</p>
                      </div>
                    </div>
                    <div className="text-right">
                      <p className={cn('font-semibold font-mono text-sm', getPerformanceColor(sector.topStockChange ?? 0))}>
                        {formatQuoteChange(sector.topStockChange)}
                      </p>
                      <p className="text-[10px] text-muted-foreground">{sector.topStockChange === undefined ? 'Sector member' : 'Top Performer'}</p>
                    </div>
                  </div>

                  {/* Metrics Grid */}
                  <div className="grid grid-cols-2 gap-sm text-xs">
                    <div>
                      <p className="text-muted-foreground">{sector.marketCap > 0 ? 'Market Cap' : 'Top Laggard'}</p>
                      <p className="font-mono text-foreground">
                        {sector.marketCap > 0
                          ? formatResearchMarketCap(sector.marketCap)
                          : sector.topLoser
                            ? `${sector.topLoser} (${formatQuoteChange(sector.topLoserChange ?? 0)})`
                            : '—'}
                      </p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">P/E Ratio</p>
                      <p className="font-mono text-foreground">{sector.peRatio > 0 ? `${sector.peRatio.toFixed(1)}x` : '—'}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Stocks</p>
                      <p className="font-mono text-foreground">{sector.stocksCount}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Rank</p>
                      <p className="font-mono text-foreground">#{rankById.get(sector.id) ?? '—'}</p>
                    </div>
                  </div>

                  {/* Breadth Bar */}
                  {sector.advancing !== null && sector.declining !== null && (sector.advancing + sector.declining + sector.unchanged) > 0 && (() => {
                    const total = sector.advancing + sector.declining + sector.unchanged;
                    const advPct = (sector.advancing / total) * 100;
                    const unchPct = (sector.unchanged / total) * 100;
                    const decPct = (sector.declining / total) * 100;
                    return (
                      <div className="pt-1 space-y-1" aria-label={`${sector.name} breadth: ${sector.advancing} advancing, ${sector.declining} declining`}>
                        <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden flex">
                          {advPct > 0 && <div className="bg-bullish h-full" style={{ width: `${advPct}%` }} />}
                          {unchPct > 0 && <div className="bg-muted-foreground/40 h-full" style={{ width: `${unchPct}%` }} />}
                          {decPct > 0 && <div className="bg-bearish h-full" style={{ width: `${decPct}%` }} />}
                        </div>
                      </div>
                    );
                  })()}
                </CardBody>
              </Card>
            ))
          )}
        </div>
      )}

      {/* Summary Stats */}
      {!error && !isLoading && sectors.length > 0 && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <BarChart2 className="h-4 w-4 text-primary" />
              Market Breadth Summary
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-md">
              <div className="text-center p-md bg-bullish/5 rounded-lg border border-bullish/10">
                <div className="text-2xl font-bold font-mono text-bullish">
                  {sectors.filter(s => s.performance > 0).length}
                </div>
                <div className="text-xs text-muted-foreground mt-xs">Advancing</div>
              </div>
              <div className="text-center p-md bg-destructive/5 rounded-lg border border-destructive/10">
                <div className="text-2xl font-bold font-mono text-destructive">
                  {sectors.filter(s => s.performance < 0).length}
                </div>
                <div className="text-xs text-muted-foreground mt-xs">Declining</div>
              </div>
              <div className="text-center p-md bg-warning/5 rounded-lg border border-warning/10">
                <div className="text-2xl font-bold font-mono text-warning">
                  {sectors.filter(s => s.performance === 0).length}
                </div>
                <div className="text-xs text-muted-foreground mt-xs">Unchanged</div>
              </div>
              <div className="text-center p-md bg-info/5 rounded-lg border border-info/10">
                <div className="text-2xl font-bold font-mono text-info">
                  {formatQuoteChange(sectors.reduce((sum, s) => sum + s.performance, 0) / (sectors.length || 1))}
                </div>
                <div className="text-xs text-muted-foreground mt-xs">Avg Performance</div>
              </div>
            </div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}


export default Sectors;