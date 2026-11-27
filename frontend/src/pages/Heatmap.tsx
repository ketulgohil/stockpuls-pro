'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Grid, Loader2, Search, RefreshCw, ChevronDown, TrendingUp, TrendingDown } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';

type HeatmapFilter = 'nifty50' | 'banknifty' | 'all';

interface HeatmapStock {
  symbol: string;
  name: string;
  sector: string;
  price: number;
  change: number;
  changePercent: number;
  volume: number;
  marketCap: number;
  isNifty50: boolean;
  isBankNifty: boolean;
}

const MOCK_HEATMAP_DATA: HeatmapStock[] = [
  // NIFTY 50 heavyweights
  { symbol: 'RELIANCE', name: 'Reliance Industries', sector: 'Energy', price: 2980.40, change: 62.75, changePercent: 2.15, volume: 45_00_000, marketCap: 20_15_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'TCS', name: 'Tata Consultancy Services', sector: 'IT', price: 4120.10, change: 74.85, changePercent: 1.85, volume: 12_00_000, marketCap: 14_90_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', sector: 'Banking', price: 1742.60, change: 16.45, changePercent: 0.95, volume: 85_00_000, marketCap: 9_75_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', sector: 'Banking', price: 1245.80, change: 38.60, changePercent: 3.20, volume: 1_20_00_000, marketCap: 8_65_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'INFY', name: 'Infosys', sector: 'IT', price: 1845.00, change: -13.90, changePercent: -0.75, volume: 9_00_000, marketCap: 7_65_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'HINDUNILVR', name: 'Hindustan Unilever', sector: 'FMCG', price: 2580.30, change: -37.80, changePercent: -1.45, volume: 5_00_000, marketCap: 6_05_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'ITC', name: 'ITC', sector: 'FMCG', price: 468.20, change: 0.55, changePercent: 0.12, volume: 2_10_00_000, marketCap: 5_80_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'SBIN', name: 'State Bank of India', sector: 'Banking', price: 785.50, change: 21.40, changePercent: 2.80, volume: 2_40_00_000, marketCap: 7_00_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel', sector: 'Telecom', price: 1180.75, change: 28.15, changePercent: 2.45, volume: 4_50_00_000, marketCap: 6_65_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'KOTAKBANK', name: 'Kotak Mahindra Bank', sector: 'Banking', price: 1945.30, change: -5.85, changePercent: -0.30, volume: 18_00_000, marketCap: 3_85_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'LT', name: 'Larsen & Toubro', sector: 'Capital Goods', price: 3420.50, change: 42.30, changePercent: 1.25, volume: 8_00_000, marketCap: 4_75_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'AXISBANK', name: 'Axis Bank', sector: 'Banking', price: 1180.20, change: 18.75, changePercent: 1.61, volume: 65_00_000, marketCap: 3_65_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance', sector: 'Financial Services', price: 7850.60, change: 125.40, changePercent: 1.62, volume: 4_00_000, marketCap: 4_85_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'ASIANPAINT', name: 'Asian Paints', sector: 'Consumer Durables', price: 3120.80, change: -18.90, changePercent: -0.60, volume: 3_50_000, marketCap: 3_00_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'MARUTI', name: 'Maruti Suzuki', sector: 'Auto', price: 12850.00, change: 156.70, changePercent: 1.23, volume: 2_80_000, marketCap: 3_88_00_00_00_000, isNifty50: true, isBankNifty: false },
  // Additional NIFTY 50
  { symbol: 'SUNPHARMA', name: 'Sun Pharma', sector: 'Pharma', price: 1485.30, change: 41.20, changePercent: 2.85, volume: 55_00_000, marketCap: 3_55_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'TITAN', name: 'Titan Company', sector: 'Consumer Durables', price: 3680.00, change: 58.40, changePercent: 1.61, volume: 3_00_000, marketCap: 3_27_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'ULTRACEMCO', name: 'UltraTech Cement', sector: 'Cement', price: 11850.00, change: 105.60, changePercent: 0.90, volume: 1_80_000, marketCap: 3_42_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'NESTLEIND', name: 'Nestle India', sector: 'FMCG', price: 2680.00, change: -12.40, changePercent: -0.46, volume: 80_000, marketCap: 2_58_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'POWERGRID', name: 'Power Grid Corp', sector: 'Power', price: 318.50, change: 4.20, changePercent: 1.34, volume: 1_20_00_000, marketCap: 2_95_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'NTPC', name: 'NTPC', sector: 'Power', price: 358.70, change: -2.10, changePercent: -0.58, volume: 1_80_00_000, marketCap: 3_48_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'ONGC', name: 'ONGC', sector: 'Energy', price: 285.00, change: 5.80, changePercent: 2.08, volume: 3_00_00_000, marketCap: 3_59_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'COALINDIA', name: 'Coal India', sector: 'Metals & Mining', price: 485.00, change: 8.90, changePercent: 1.87, volume: 2_50_00_000, marketCap: 2_98_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'TATASTEEL', name: 'Tata Steel', sector: 'Metals & Mining', price: 168.50, change: 3.20, changePercent: 1.94, volume: 4_00_00_000, marketCap: 2_08_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'JSWSTEEL', name: 'JSW Steel', sector: 'Metals & Mining', price: 945.00, change: -5.60, changePercent: -0.59, volume: 1_50_00_000, marketCap: 2_30_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'HINDALCO', name: 'Hindalco', sector: 'Metals & Mining', price: 645.00, change: 12.80, changePercent: 2.02, volume: 1_20_00_000, marketCap: 1_45_00_00_00_000, isNifty50: true, isBankNifty: false },
  // Bank Nifty components (additional)
  { symbol: 'INDUSINDBK', name: 'IndusInd Bank', sector: 'Banking', price: 1485.00, change: 32.50, changePercent: 2.24, volume: 35_00_000, marketCap: 1_15_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'FEDERALBNK', name: 'Federal Bank', sector: 'Banking', price: 178.50, change: 4.20, changePercent: 2.41, volume: 1_20_00_000, marketCap: 42_00_00_00_000, isNifty50: false, isBankNifty: true },
  { symbol: 'BANKBARODA', name: 'Bank of Baroda', sector: 'Banking', price: 245.00, change: -1.80, changePercent: -0.73, volume: 80_00_000, marketCap: 50_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'PNB', name: 'Punjab National Bank', sector: 'Banking', price: 118.50, change: 2.40, changePercent: 2.07, volume: 2_00_00_000, marketCap: 1_30_00_00_00_000, isNifty50: false, isBankNifty: true },
  { symbol: 'IDFCFIRSTB', name: 'IDFC First Bank', sector: 'Banking', price: 88.50, change: 1.20, changePercent: 1.37, volume: 3_00_00_000, marketCap: 58_00_00_00_000, isNifty50: false, isBankNifty: true },
  // Mid-cap representation
  { symbol: 'TRENT', name: 'Trent', sector: 'Consumer', price: 4850.00, change: 145.00, changePercent: 3.08, volume: 2_50_000, marketCap: 1_72_00_00_00_000, isNifty50: false, isBankNifty: false },
  { symbol: 'ZOMATO', name: 'Zomato', sector: 'Consumer', price: 285.00, change: 8.50, changePercent: 3.08, volume: 8_00_00_000, marketCap: 2_50_00_00_00_000, isNifty50: false, isBankNifty: false },
  { symbol: 'PAYTM', name: 'Paytm', sector: 'Fintech', price: 645.00, change: -12.00, changePercent: -1.83, volume: 1_50_00_000, marketCap: 41_00_00_00_000, isNifty50: false, isBankNifty: false },
  { symbol: 'DMART', name: 'Avenue Supermarts', sector: 'Consumer', price: 4850.00, change: 28.00, changePercent: 0.58, volume: 1_80_000, marketCap: 3_15_00_00_00_000, isNifty50: false, isBankNifty: false },
  { symbol: 'NAUKRI', name: 'Info Edge', sector: 'IT', price: 5850.00, change: 85.00, changePercent: 1.48, volume: 1_20_000, marketCap: 75_00_00_00_000, isNifty50: false, isBankNifty: false },
];

const FILTERS: { value: HeatmapFilter; label: string; icon: typeof Grid }[] = [
  { value: 'nifty50', label: 'NIFTY 50', icon: Grid },
  { value: 'banknifty', label: 'BANK NIFTY', icon: Grid },
  { value: 'all', label: 'ALL STOCKS', icon: Grid },
];

const getColorForChange = (changePercent: number): { bg: string; text: string; border: string } => {
  if (changePercent >= 3) return { bg: 'bg-bullish', text: 'text-white', border: 'border-bullish' };
  if (changePercent >= 1) return { bg: 'bg-bullish/80', text: 'text-white', border: 'border-bullish/50' };
  if (changePercent >= 0.5) return { bg: 'bg-bullish/40', text: 'text-bullish', border: 'border-bullish/20' };
  if (changePercent >= 0) return { bg: 'bg-bullish/10', text: 'text-bullish', border: 'border-bullish/10' };
  if (changePercent >= -0.5) return { bg: 'bg-destructive/10', text: 'text-destructive', border: 'border-destructive/10' };
  if (changePercent >= -1) return { bg: 'bg-destructive/40', text: 'text-white', border: 'border-destructive/20' };
  if (changePercent >= -3) return { bg: 'bg-destructive/80', text: 'text-white', border: 'border-destructive/50' };
  return { bg: 'bg-destructive', text: 'text-white', border: 'border-destructive' };
};

const formatMarketCap = (cap: number): string => {
  if (cap >= 1_00_00_00_00_000) return `₹${(cap / 1_00_00_00_00_000).toFixed(1)}L Cr`;
  if (cap >= 1_00_00_00_000) return `₹${(cap / 1_00_00_00_000).toFixed(1)}K Cr`;
  return `₹${(cap / 1_00_00_000).toFixed(0)} Cr`;
};

export function Heatmap() {
  const [data, setData] = useState<HeatmapStock[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeFilter, setActiveFilter] = useState<HeatmapFilter>('nifty50');
  const [searchQuery, setSearchQuery] = useState('');
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());
  const [hoveredStock, setHoveredStock] = useState<HeatmapStock | null>(null);

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setData(MOCK_HEATMAP_DATA);
      setLastUpdated(new Date());
    } catch {
      setError('Failed to load heatmap data. Please try again.');
      setData([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const filteredData = useMemo(() => {
    let result = [...data];

    if (activeFilter === 'nifty50') {
      result = result.filter(s => s.isNifty50);
    } else if (activeFilter === 'banknifty') {
      result = result.filter(s => s.isBankNifty);
    }

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(s =>
        s.symbol.toLowerCase().includes(query) ||
        s.name.toLowerCase().includes(query) ||
        s.sector.toLowerCase().includes(query)
      );
    }

    // Sort by market cap descending (largest tiles first)
    return result.sort((a, b) => b.marketCap - a.marketCap);
  }, [data, activeFilter, searchQuery]);

  const advancers = filteredData.filter(s => s.changePercent > 0).length;
  const decliners = filteredData.filter(s => s.changePercent < 0).length;
  const unchanged = filteredData.filter(s => s.changePercent === 0).length;
  const avgChange = filteredData.length > 0
    ? filteredData.reduce((sum, s) => sum + s.changePercent, 0) / filteredData.length
    : 0;

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Grid className="h-6 w-6 text-primary" aria-hidden="true" />
            Market Heatmap
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Treemap visualization sized by market cap, colored by performance. Green = gains, Red = losses.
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

      {/* Controls */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-col sm:flex-row gap-md items-start sm:items-center justify-between">
            <div className="flex items-center gap-sm flex-wrap">
              <span className="text-xs text-muted-foreground uppercase tracking-wide">View:</span>
              {FILTERS.map((filter) => (
                <Button
                  key={filter.value}
                  variant={activeFilter === filter.value ? 'primary' : 'outline'}
                  size="sm"
                  onClick={() => setActiveFilter(filter.value)}
                  className="transition-colors"
                >
                  {filter.label}
                </Button>
              ))}
            </div>
            <div className="relative flex-1 max-w-md">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <Input
                type="text"
                placeholder="Search symbols, names, sectors..."
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                className="pl-10 h-9"
              />
            </div>
            <div className="flex items-center gap-md text-sm text-muted-foreground">
              <Badge variant="success" className="text-xs">{advancers} ↑</Badge>
              <Badge variant="destructive" className="text-xs">{decliners} ↓</Badge>
              <Badge variant="default" className="text-xs">{unchanged} →</Badge>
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

      {/* Heatmap Grid */}
      {!error && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <Grid className="h-4 w-4 text-primary" />
              {activeFilter === 'nifty50' ? 'NIFTY 50' : activeFilter === 'banknifty' ? 'BANK NIFTY' : 'ALL STOCKS'}
              <span className="text-muted-foreground font-normal text-sm">({filteredData.length} stocks)</span>
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg">
            {isLoading ? (
              <div className="h-[500px] flex items-center justify-center">
                <Loader2 className="h-8 w-8 animate-spin text-primary" />
              </div>
            ) : filteredData.length === 0 ? (
              <div className="h-[500px] flex flex-col items-center justify-center text-center">
                <Search className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                <p className="text-muted-foreground">No stocks match your filter</p>
                <p className="text-xs text-muted-foreground/70 mt-xs">Try adjusting your search or filter</p>
              </div>
            ) : (
              <div className="relative">
                {/* Treemap Container */}
                <div
                  className="flex flex-wrap gap-1 p-2"
                  style={{
                    minHeight: '500px',
                    background: 'linear-gradient(135deg, var(--color-muted) 0%, var(--color-card) 100%)',
                    borderRadius: 'var(--radius-lg)',
                  }}
                  role="img"
                  aria-label={`Market heatmap showing ${filteredData.length} stocks colored by performance`}
                >
                  {filteredData.map((stock) => {
                    const colors = getColorForChange(stock.changePercent);
                    // Calculate tile size based on market cap (logarithmic scale for better visual)
                    const maxCap = filteredData[0]?.marketCap || 1;
                    const minSize = 60;
                    const maxSize = 280;
                    const sizeRatio = Math.log(stock.marketCap + 1) / Math.log(maxCap + 1);
                    const tileSize = Math.max(minSize, minSize + (maxSize - minSize) * sizeRatio);

                    const isHovered = hoveredStock?.symbol === stock.symbol;

                    return (
                      <div
                        key={stock.symbol}
                        onMouseEnter={() => setHoveredStock(stock)}
                        onMouseLeave={() => setHoveredStock(null)}
                        className={cn(
                          'relative flex flex-col overflow-hidden rounded-lg transition-all duration-fast cursor-pointer',
                          colors.bg,
                          colors.border,
                          isHovered && 'ring-2 ring-focus-ring scale-[1.02] z-10 shadow-3'
                        )}
                        style={{
                          width: `${tileSize}px`,
                          height: `${tileSize}px`,
                          minWidth: `${Math.min(tileSize, 140)}px`,
                          minHeight: `${Math.min(tileSize, 140)}px`,
                        }}
                        role="button"
                        tabIndex={0}
                        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') setHoveredStock(stock); }}
                        aria-label={`${stock.symbol}: ${stock.changePercent >= 0 ? '+' : ''}${stock.changePercent.toFixed(2)}%, ₹${stock.price.toFixed(2)}`}
                      >
                        {/* Main Content */}
                        <div className="flex flex-col h-full p-2 md:p-3">
                          {/* Symbol & Name */}
                          <div className="flex flex-col min-h-0">
                            <span className={cn('font-bold font-mono text-sm md:text-base leading-tight', colors.text)}>
                              {stock.symbol}
                            </span>
                            <span className={cn('text-[10px] md:text-xs font-medium truncate leading-tight', colors.text)}>
                              {stock.name}
                            </span>
                          </div>

                          {/* Sector badge */}
                          <span className={cn(
                            'mt-1 md:mt-2 inline-block px-1.5 py-0.5 rounded text-[9px] md:text-xs font-medium',
                            'bg-black/20 backdrop-blur-sm',
                            colors.text
                          )}>
                            {stock.sector}
                          </span>

                          {/* Price & Change - bottom */}
                          <div className="mt-auto flex flex-col items-end gap-0.5 md:gap-1 text-right">
                            <span className={cn('font-bold font-mono text-sm md:text-lg', colors.text)}>
                              ₹{stock.price.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                            </span>
                            <div className={cn('flex items-center gap-1 font-mono text-xs md:text-sm', colors.text)}>
                              {stock.changePercent >= 0 ? (
                                <TrendingUp className="h-3 w-3" aria-hidden="true" />
                              ) : (
                                <TrendingDown className="h-3 w-3" aria-hidden="true" />
                              )}
                              <span className="font-semibold">
                                {stock.changePercent >= 0 ? '+' : ''}{stock.changePercent.toFixed(2)}%
                              </span>
                              <span className="text-[9px] md:text-xs opacity-70">
                                ({stock.change >= 0 ? '+' : ''}{stock.change.toFixed(2)})
                              </span>
                            </div>
                          </div>
                        </div>

                        {/* Market cap indicator (subtle) */}
                        <div className="absolute bottom-1 right-1 text-[8px] opacity-50 font-mono" aria-hidden="true">
                          {formatMarketCap(stock.marketCap)}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Hover Tooltip / Detail Panel */}
                {hoveredStock && (
                  <div className="fixed bottom-4 right-4 z-50 max-w-sm animate-fade-in">
                    <Card className="shadow-4 border-primary/30">
                      <CardBody className="p-md space-y-sm">
                        <div className="flex items-center justify-between">
                          <div>
                            <span className="font-bold font-mono text-lg">{hoveredStock.symbol}</span>
                            <span className="text-xs text-muted-foreground ml-2">{hoveredStock.name}</span>
                          </div>
                          <Button variant="ghost" size="icon" onClick={() => setHoveredStock(null)}>
                            <ChevronDown className="h-4 w-4" />
                          </Button>
                        </div>
                        <div className="grid grid-cols-2 gap-sm text-xs">
                          <div>
                            <p className="text-muted-foreground">Price</p>
                            <p className="font-mono font-semibold">₹{hoveredStock.price.toFixed(2)}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Change</p>
                            <p className={cn('font-mono font-semibold', hoveredStock.changePercent >= 0 ? 'text-bullish' : 'text-destructive')}>
                              {hoveredStock.changePercent >= 0 ? '+' : ''}{hoveredStock.changePercent.toFixed(2)}%
                            </p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Volume</p>
                            <p className="font-mono">{hoveredStock.volume.toLocaleString('en-IN')}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Market Cap</p>
                            <p className="font-mono">{formatMarketCap(hoveredStock.marketCap)}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Sector</p>
                            <p className="font-mono">{hoveredStock.sector}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Index</p>
                            <p className="font-mono text-xs">
                              {hoveredStock.isNifty50 ? 'N50 ' : ''}{hoveredStock.isBankNifty ? 'BN' : ''}
                            </p>
                          </div>
                        </div>
                      </CardBody>
                    </Card>
                  </div>
                )}
              </div>
            )}
          </CardBody>
        </Card>
      )}

      {/* Legend */}
      {!error && !isLoading && filteredData.length > 0 && (
        <Card className="card-dashboard">
          <CardBody className="p-lg">
            <div className="flex flex-wrap items-center gap-md">
              <span className="text-sm font-medium text-muted-foreground">Legend:</span>
              <div className="flex items-center gap-sm">
                <div className="w-6 h-6 rounded bg-bullish" aria-hidden="true"></div>
                <span className="text-xs text-muted-foreground">≥ +3%</span>
              </div>
              <div className="flex items-center gap-sm">
                <div className="w-6 h-6 rounded bg-bullish/80" aria-hidden="true"></div>
                <span className="text-xs text-muted-foreground">+1% to +3%</span>
              </div>
              <div className="flex items-center gap-sm">
                <div className="w-6 h-6 rounded bg-bullish/10 border border-bullish/20" aria-hidden="true"></div>
                <span className="text-xs text-muted-foreground">0% to +1%</span>
              </div>
              <div className="flex items-center gap-sm">
                <div className="w-6 h-6 rounded bg-destructive/10 border border-destructive/20" aria-hidden="true"></div>
                <span className="text-xs text-muted-foreground">0% to -1%</span>
              </div>
              <div className="flex items-center gap-sm">
                <div className="w-6 h-6 rounded bg-destructive/80" aria-hidden="true"></div>
                <span className="text-xs text-muted-foreground">-1% to -3%</span>
              </div>
              <div className="flex items-center gap-sm">
                <div className="w-6 h-6 rounded bg-destructive" aria-hidden="true"></div>
                <span className="text-xs text-muted-foreground">≤ -3%</span>
              </div>
              <div className="flex items-center gap-sm ml-auto">
                <span className="text-xs text-muted-foreground">Tile size ∝ Market Cap</span>
              </div>
            </div>
          </CardBody>
        </Card>
      )}

      {/* Summary Stats */}
      {!error && !isLoading && filteredData.length > 0 && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <TrendingUp className="h-4 w-4 text-bullish" />
              <TrendingDown className="h-4 w-4 text-destructive" />
              Market Breadth
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg">
            <div className="grid grid-cols-2 md:grid-cols-5 gap-md">
              <div className="text-center p-md bg-bullish/5 rounded-lg border border-bullish/10">
                <div className="text-2xl font-bold font-mono text-bullish">{advancers}</div>
                <div className="text-xs text-muted-foreground mt-xs">Advancing</div>
              </div>
              <div className="text-center p-md bg-destructive/5 rounded-lg border border-destructive/10">
                <div className="text-2xl font-bold font-mono text-destructive">{decliners}</div>
                <div className="text-xs text-muted-foreground mt-xs">Declining</div>
              </div>
              <div className="text-center p-md bg-muted rounded-lg border border-border/50">
                <div className="text-2xl font-bold font-mono text-muted-foreground">{unchanged}</div>
                <div className="text-xs text-muted-foreground mt-xs">Unchanged</div>
              </div>
              <div className="text-center p-md bg-info/5 rounded-lg border border-info/10">
                <div className="text-2xl font-bold font-mono text-info">
                  {avgChange >= 0 ? '+' : ''}{avgChange.toFixed(2)}%
                </div>
                <div className="text-xs text-muted-foreground mt-xs">Avg Change</div>
              </div>
              <div className="text-center p-md bg-warning/5 rounded-lg border border-warning/10">
                <div className="text-2xl font-bold font-mono text-warning">{advancers + decliners + unchanged}</div>
                <div className="text-xs text-muted-foreground mt-xs">Total Stocks</div>
              </div>
            </div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

export default Heatmap;