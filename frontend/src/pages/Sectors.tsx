'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Layers, TrendingUp, TrendingDown, BarChart2, Search, RefreshCw } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';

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

const MOCK_SECTORS: Sector[] = [
  {
    id: 'banking',
    name: 'Banking',
    performance: 2.45,
    marketCap: 45_200_00_00_00_000,
    peRatio: 12.8,
    stocksCount: 42,
    topStock: 'ICICI Bank',
    topStockChange: 3.20,
    topStockSymbol: 'ICICIBANK',
    description: 'Private banks leading with strong credit growth and improving asset quality',
  },
  {
    id: 'it',
    name: 'Information Technology',
    performance: 1.85,
    marketCap: 38_500_00_00_00_000,
    peRatio: 24.5,
    stocksCount: 28,
    topStock: 'TCS',
    topStockChange: 2.15,
    topStockSymbol: 'TCS',
    description: 'Large-cap IT showing relative strength on weaker rupee and deal wins',
  },
  {
    id: 'energy',
    name: 'Oil, Gas & Consumable Fuels',
    performance: 3.12,
    marketCap: 22_800_00_00_00_000,
    peRatio: 8.2,
    stocksCount: 15,
    topStock: 'Reliance Industries',
    topStockChange: 2.45,
    topStockSymbol: 'RELIANCE',
    description: 'Energy sector benefiting from refining margin expansion and petchem recovery',
  },
  {
    id: 'auto',
    name: 'Automobile & Auto Components',
    performance: -0.85,
    marketCap: 18_900_00_00_00_000,
    peRatio: 18.4,
    stocksCount: 35,
    topStock: 'Mahindra & Mahindra',
    topStockChange: 1.25,
    topStockSymbol: 'M&M',
    description: 'Mixed signals - PV segment strong, CV cycle turning, EV transition uncertainty',
  },
  {
    id: 'fmcg',
    name: 'Fast Moving Consumer Goods',
    performance: -1.20,
    marketCap: 16_700_00_00_00_000,
    peRatio: 42.3,
    stocksCount: 22,
    topStock: 'Hindustan Unilever',
    topStockChange: -0.45,
    topStockSymbol: 'HINDUNILVR',
    description: 'Rural demand concerns weighing; premiumization story intact long-term',
  },
  {
    id: 'pharma',
    name: 'Pharmaceuticals',
    performance: 1.35,
    marketCap: 14_200_00_00_00_000,
    peRatio: 22.1,
    stocksCount: 48,
    topStock: 'Sun Pharma',
    topStockChange: 2.80,
    topStockSymbol: 'SUNPHARMA',
    description: 'US generics pricing stabilizing; domestic formulations growth steady',
  },
  {
    id: 'metals',
    name: 'Metals & Mining',
    performance: 0.65,
    marketCap: 12_500_00_00_00_000,
    peRatio: 9.8,
    stocksCount: 18,
    topStock: 'Tata Steel',
    topStockChange: 1.95,
    topStockSymbol: 'TATASTEEL',
    description: 'China stimulus hopes driving base metals; steel spreads improving',
  },
  {
    id: 'cement',
    name: 'Construction Materials',
    performance: -0.40,
    marketCap: 8_900_00_00_00_000,
    peRatio: 26.5,
    stocksCount: 14,
    topStock: 'UltraTech Cement',
    topStockChange: 0.85,
    topStockSymbol: 'ULTRACEMCO',
    description: 'Infrastructure capex pick-up supportive; pricing power returning',
  },
  {
    id: 'telecom',
    name: 'Telecommunication',
    performance: 2.10,
    marketCap: 7_800_00_00_00_000,
    peRatio: 15.2,
    stocksCount: 4,
    topStock: 'Bharti Airtel',
    topStockChange: 2.45,
    topStockSymbol: 'BHARTIARTL',
    description: 'Tariff hikes flowing through; 5G capex peaking; FCF inflection',
  },
  {
    id: 'realty',
    name: 'Real Estate',
    performance: 1.75,
    marketCap: 6_500_00_00_00_000,
    peRatio: 38.7,
    stocksCount: 12,
    topStock: 'DLF',
    topStockChange: 3.10,
    topStockSymbol: 'DLF',
    description: 'Residential upcycle strong; commercial leasing recovery underway',
  },
  {
    id: 'capital_goods',
    name: 'Capital Goods',
    performance: 0.95,
    marketCap: 5_800_00_00_00_000,
    peRatio: 32.4,
    stocksCount: 25,
    topStock: 'Larsen & Toubro',
    topStockChange: 1.45,
    topStockSymbol: 'LT',
    description: 'Order inflows robust; government capex driving execution visibility',
  },
  {
    id: 'chemicals',
    name: 'Chemicals',
    performance: -2.30,
    marketCap: 4_900_00_00_00_000,
    peRatio: 28.9,
    stocksCount: 30,
    topStock: 'Pidilite Industries',
    topStockChange: -0.20,
    topStockSymbol: 'PIDILITIND',
    description: 'Global destocking cycle; China overcapacity; specialty chem resilient',
  },
];

const formatMarketCap = (cap: number): string => {
  if (cap >= 1_00_00_00_00_000) {
    return `₹${(cap / 1_00_00_00_00_000).toFixed(1)}L Cr`;
  }
  if (cap >= 1_00_00_00_000) {
    return `₹${(cap / 1_00_00_00_000).toFixed(1)}K Cr`;
  }
  return `₹${cap.toLocaleString()}`;
};

const getPerformanceColor = (perf: number): string => {
  if (perf > 1) return 'text-bullish';
  if (perf < -1) return 'text-bearish';
  if (perf > 0) return 'text-bullish/70';
  if (perf < 0) return 'text-bearish/70';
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
  const [sectors, setSectors] = useState<Sector[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise(resolve => setTimeout(resolve, 400));
      setSectors(MOCK_SECTORS);
      setLastUpdated(new Date());
    } catch {
      setError('Failed to load sector data. Please try again.');
      setSectors([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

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

    // Default sort by performance descending
    result.sort((a, b) => b.performance - a.performance);

    return result;
  }, [sectors, searchQuery]);

  return (
    <div className="space-y-lg md:space-y-xl">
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
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })}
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
                placeholder="Search sectors, top stocks..."
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                className="pl-10 h-9"
              />
            </div>
            <div className="flex items-center gap-sm text-sm text-muted-foreground">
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
            <p className="text-sm text-destructive">{error}</p>
            <Button variant="ghost" size="sm" onClick={fetchData} className="ml-auto">Retry</Button>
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
                className={cn('card-dashboard transition-all duration-base hover:shadow-3', getPerformanceBg(sector.performance))}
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
                      {sector.performance >= 0 ? '+' : ''}{sector.performance.toFixed(2)}%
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
                        {sector.topStockChange >= 0 ? '+' : ''}{sector.topStockChange.toFixed(2)}%
                      </p>
                      <p className="text-[10px] text-muted-foreground">Top Performer</p>
                    </div>
                  </div>

                  {/* Metrics Grid */}
                  <div className="grid grid-cols-2 gap-sm text-xs">
                    <div>
                      <p className="text-muted-foreground">Market Cap</p>
                      <p className="font-mono text-foreground">{formatMarketCap(sector.marketCap)}</p>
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
                      <p className="font-mono text-foreground">#{MOCK_SECTORS.findIndex(s => s.id === sector.id) + 1}</p>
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
                  {(sectors.reduce((sum, s) => sum + s.performance, 0) / sectors.length).toFixed(2)}%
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