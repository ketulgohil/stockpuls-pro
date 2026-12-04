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
import { queries } from '@/api/endpoints';

interface Sector {
  id: string;
  name: string;
  performance: number;
  marketCap: number;
  peRatio: number;
  stocksCount: number;
  topStock: string;
  topStockChange: number;
  topStockSymbol: string;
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
    ...(queries.sectors() as unknown as { queryKey: readonly unknown[]; queryFn: () => Promise<Sector[]> }),
    refetchInterval: 60000,
  });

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

    result.sort((a, b) => sortBy === 'name' ? a.name.localeCompare(b.name) : b[sortBy] - a[sortBy]);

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
                      <div className={cn('w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0', sector.topStockChange >= 0 ? 'bg-bullish/10' : 'bg-bearish/10')}>
                        {sector.topStockChange >= 0 ? (
                          <TrendingUp className={cn('h-4 w-4', sector.topStockChange >= 0 ? 'text-bullish' : 'text-bearish')} aria-hidden="true" />
                        ) : (
                          <TrendingDown className={cn('h-4 w-4', sector.topStockChange >= 0 ? 'text-bullish' : 'text-bearish')} aria-hidden="true" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <p className="font-medium text-foreground truncate">{sector.topStock}</p>
                        <p className="text-xs text-muted-foreground font-mono">{sector.topStockSymbol}</p>
                      </div>
                    </div>
                    <div className="text-right">
                      <p className={cn('font-semibold font-mono text-sm', getPerformanceColor(sector.topStockChange))}>
                        {formatQuoteChange(sector.topStockChange)}
                      </p>
                      <p className="text-[10px] text-muted-foreground">Top Performer</p>
                    </div>
                  </div>

                  {/* Metrics Grid */}
                  <div className="grid grid-cols-2 gap-sm text-xs">
                    <div>
                      <p className="text-muted-foreground">Market Cap</p>
                      <p className="font-mono text-foreground">{formatResearchMarketCap(sector.marketCap)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">P/E Ratio</p>
                      <p className="font-mono text-foreground">{sector.peRatio.toFixed(1)}x</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Stocks</p>
                      <p className="font-mono text-foreground">{sector.stocksCount}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Rank</p>
                      <p className="font-mono text-foreground">#{sectors.findIndex(s => s.id === sector.id) + 1}</p>
                    </div>
                  </div>

                  {/* Sparkline Placeholder */}
                  <div className="h-16 relative pt-2">
                    <canvas
                      className="w-full h-full"
                      aria-label={`${sector.name} performance sparkline`}
                      width={300}
                      height={64}
                    />
                  </div>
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
                  {sectors.reduce((sum, s) => sum + s.performance, 0) / sectors.length > 0 ? '+' : ''}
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