import { formatStockSymbol } from '@/lib/stockSymbol';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { formatResearchMarketCap, formatResearchPriceChange, formatResearchVolume } from '@/features/research/format';
import '@/features/research/research.css';

import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Grid, Loader2, Search, RefreshCw, ChevronDown, TrendingUp, TrendingDown, AlertTriangle } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';
import { useQuery } from '@tanstack/react-query';
import { api, request } from '@/api/client';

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

const STOCK_METADATA: Omit<HeatmapStock, 'price' | 'change' | 'changePercent' | 'volume'>[] = [
  // NIFTY 50 heavyweights
  { symbol: 'RELIANCE', name: 'Reliance Industries', sector: 'Energy', marketCap: 20_15_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'TCS', name: 'Tata Consultancy Services', sector: 'IT', marketCap: 14_90_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', sector: 'Banking', marketCap: 9_75_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', sector: 'Banking', marketCap: 8_65_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'INFY', name: 'Infosys', sector: 'IT', marketCap: 7_65_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'HINDUNILVR', name: 'Hindustan Unilever', sector: 'FMCG', marketCap: 6_05_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'ITC', name: 'ITC', sector: 'FMCG', marketCap: 5_80_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'SBIN', name: 'State Bank of India', sector: 'Banking', marketCap: 7_00_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel', sector: 'Telecom', marketCap: 6_65_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'KOTAKBANK', name: 'Kotak Mahindra Bank', sector: 'Banking', marketCap: 3_85_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'LT', name: 'Larsen & Toubro', sector: 'Capital Goods', marketCap: 4_75_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'AXISBANK', name: 'Axis Bank', sector: 'Banking', marketCap: 3_65_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance', sector: 'Financial Services', marketCap: 4_85_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'ASIANPAINT', name: 'Asian Paints', sector: 'Consumer Durables', marketCap: 3_00_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'MARUTI', name: 'Maruti Suzuki', sector: 'Auto', marketCap: 3_88_00_00_00_000, isNifty50: true, isBankNifty: false },
  // Additional NIFTY 50
  { symbol: 'SUNPHARMA', name: 'Sun Pharma', sector: 'Pharma', marketCap: 3_55_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'TITAN', name: 'Titan Company', sector: 'Consumer Durables', marketCap: 3_27_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'ULTRACEMCO', name: 'UltraTech Cement', sector: 'Cement', marketCap: 3_42_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'NESTLEIND', name: 'Nestle India', sector: 'FMCG', marketCap: 2_58_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'POWERGRID', name: 'Power Grid Corp', sector: 'Power', marketCap: 2_95_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'NTPC', name: 'NTPC', sector: 'Power', marketCap: 3_48_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'ONGC', name: 'ONGC', sector: 'Energy', marketCap: 3_59_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'COALINDIA', name: 'Coal India', sector: 'Metals & Mining', marketCap: 2_98_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'TATASTEEL', name: 'Tata Steel', sector: 'Metals & Mining', marketCap: 2_08_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'JSWSTEEL', name: 'JSW Steel', sector: 'Metals & Mining', marketCap: 2_30_00_00_00_000, isNifty50: true, isBankNifty: false },
  { symbol: 'HINDALCO', name: 'Hindalco', sector: 'Metals & Mining', marketCap: 1_45_00_00_00_000, isNifty50: true, isBankNifty: false },
  // Bank Nifty components (additional)
  { symbol: 'INDUSINDBK', name: 'IndusInd Bank', sector: 'Banking', marketCap: 1_15_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'FEDERALBNK', name: 'Federal Bank', sector: 'Banking', marketCap: 42_00_00_00_000, isNifty50: false, isBankNifty: true },
  { symbol: 'BANKBARODA', name: 'Bank of Baroda', sector: 'Banking', marketCap: 50_00_00_00_000, isNifty50: true, isBankNifty: true },
  { symbol: 'PNB', name: 'Punjab National Bank', sector: 'Banking', marketCap: 1_30_00_00_00_000, isNifty50: false, isBankNifty: true },
  { symbol: 'IDFCFIRSTB', name: 'IDFC First Bank', sector: 'Banking', marketCap: 58_00_00_00_000, isNifty50: false, isBankNifty: true },
  // Mid-cap representation
  { symbol: 'TRENT', name: 'Trent', sector: 'Consumer', marketCap: 1_72_00_00_00_000, isNifty50: false, isBankNifty: false },
  { symbol: 'ZOMATO', name: 'Zomato', sector: 'Consumer', marketCap: 2_50_00_00_00_000, isNifty50: false, isBankNifty: false },
  { symbol: 'PAYTM', name: 'Paytm', sector: 'Fintech', marketCap: 41_00_00_00_000, isNifty50: false, isBankNifty: false },
  { symbol: 'DMART', name: 'Avenue Supermarts', sector: 'Consumer', marketCap: 3_15_00_00_00_000, isNifty50: false, isBankNifty: false },
  { symbol: 'NAUKRI', name: 'Info Edge', sector: 'IT', marketCap: 75_00_00_00_000, isNifty50: false, isBankNifty: false },
];

interface HeatmapApiResponse {
  sectors: Array<{
    name: string;
    avgChange: number;
    stockCount: number;
    stocks: Array<{ symbol: string; name: string; change: number; price: number }>;
  }>;
}

const METADATA_BY_SYMBOL = new Map(STOCK_METADATA.map((stock) => [stock.symbol, stock]));

function mapHeatmapResponse(response: HeatmapApiResponse): HeatmapStock[] {
  return response.sectors.flatMap((sector) =>
    sector.stocks.map((stock) => {
      const symbol = stock.symbol.replace(/\.(NS|BO)$/i, '');
      const known = METADATA_BY_SYMBOL.get(symbol);
      return {
        symbol,
        name: known?.name ?? stock.name,
        sector: sector.name,
        price: stock.price,
        change: stock.change,
        changePercent: stock.change,
        volume: 0,
        marketCap: known?.marketCap ?? 1,
        isNifty50: known?.isNifty50 ?? true,
        isBankNifty: known?.isBankNifty ?? /bank/i.test(sector.name),
      };
    })
  );
}

const FILTERS: { value: HeatmapFilter; label: string; icon: typeof Grid }[] = [
  { value: 'nifty50', label: 'NIFTY 50', icon: Grid },
  { value: 'banknifty', label: 'BANK NIFTY', icon: Grid },
  { value: 'all', label: 'ALL STOCKS', icon: Grid },
];

const CHANGE_BANDS = [
  { label: '≤ −3%', maximum: -3, tone: 'bearish', strength: 36 },
  { label: '−3% to −1%', maximum: -1, tone: 'bearish', strength: 24 },
  { label: '−1% to 0%', maximum: 0, tone: 'bearish', strength: 12 },
  { label: '0%', maximum: 0, tone: 'muted', strength: 100 },
  { label: '0% to +1%', maximum: 1, tone: 'bullish', strength: 12 },
  { label: '+1% to +3%', maximum: 3, tone: 'bullish', strength: 24 },
  { label: '≥ +3%', maximum: Infinity, tone: 'bullish', strength: 36 },
] as const;

function changeBand(change: number) {
  if (change === 0) return CHANGE_BANDS[3];
  return CHANGE_BANDS.find(band => change < band.maximum || (change < 0 && change === band.maximum)) ?? CHANGE_BANDS[6];
}

function bandBackground(band: typeof CHANGE_BANDS[number]) {
  return `color-mix(in srgb, var(--color-${band.tone}) ${band.strength}%, var(--color-card))`;
}

export function Heatmap() {
  const [activeFilter, setActiveFilter] = useState<HeatmapFilter>('nifty50');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const detailsDialog = useRef<HTMLDialogElement>(null);
  const selectedTile = useRef<HTMLButtonElement>(null);

  const { data, isLoading: loadingSymbols, refetch } = useQuery({
    queryKey: ['heatmap'],
    queryFn: async () => {
      const response = await request<HeatmapApiResponse>('/advanced/heatmap');
      return mapHeatmapResponse(response);
    },
    staleTime: 60000,
    retry: 1,
  });

  const quotes = useLiveQuotes((data?.length ? data : STOCK_METADATA).map(row => row.symbol));
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{
      stocks: Array<{ symbol: string; indicators: string[]; video_watch: boolean }>;
    }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
  });
  const eligibleSet = useMemo(
    () => new Set((eligible.data?.stocks ?? []).map(s => s.symbol.toUpperCase())),
    [eligible.data],
  );
  const videoSet = useMemo(
    () => new Set((eligible.data?.stocks ?? []).filter(s => s.video_watch).map(s => s.symbol.toUpperCase())),
    [eligible.data],
  );
  const heatmapData = useMemo(() => {
    return (data?.length ? data : STOCK_METADATA).flatMap(row => {
      const quote = quotes.data?.[row.symbol];
      if (!quote) return [];
      return [{ ...row, price: quote.price, change: quote.change, changePercent: quote.changePercent, volume: quote.volume ?? 0 }];
    });
  }, [data, quotes.data]);

  const isLoading = loadingSymbols || quotes.isPending;
  const error = quotes.error;
  const selectedStock = heatmapData.find(row => row.symbol === selectedSymbol);
  const detailsOpen = Boolean(selectedStock) && !error && !isLoading;

  useLayoutEffect(() => {
    const dialog = detailsDialog.current;
    if (!detailsOpen || !dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, [detailsOpen]);

  function dismissStockDetails() {
    detailsDialog.current?.close();
    setSelectedSymbol(null);
    selectedTile.current?.focus({ preventScroll: true });
  }

  const filteredData = useMemo(() => {
    let result = [...heatmapData];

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
  }, [heatmapData, activeFilter, searchQuery]);

  const advancers = filteredData.filter(s => s.changePercent > 0).length;
  const decliners = filteredData.filter(s => s.changePercent < 0).length;
  const unchanged = filteredData.filter(s => s.changePercent === 0).length;
  const avgChange = filteredData.length > 0
    ? filteredData.reduce((sum, s) => sum + s.changePercent, 0) / filteredData.length
    : 0;

  return (
    <div className="research-workspace space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Grid className="h-6 w-6 text-primary" aria-hidden="true" />
            Market Heatmap
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Session change by stock. Larger tiles represent higher estimated market cap.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={() => { void refetch(); void quotes.refetch(); }} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            {error ? 'Quotes unavailable' : isLoading ? 'Loading quotes' : 'Quotes auto-refresh'}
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
                  onClick={() => { setActiveFilter(filter.value); setSelectedSymbol(null); }}
                  aria-pressed={activeFilter === filter.value}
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
                aria-label="Search heatmap stocks"
                placeholder="Search symbols, names, sectors…"
                value={searchQuery}
                onChange={e => { setSearchQuery(e.target.value); setSelectedSymbol(null); }}
                className="pl-10 h-9"
              />
            </div>
            <div className="flex flex-wrap items-center gap-sm text-xs text-muted-foreground">
              <span>{advancers} rising</span><span>{decliners} falling</span><span>{unchanged} unchanged</span>
            </div>
          </div>
        </CardBody>
      </Card>

      {error && (
        <Card className="card-dashboard border-destructive/30">
          <CardBody className="p-lg flex items-center gap-md">
            <AlertTriangle className="h-5 w-5 text-destructive flex-shrink-0" />
            <p className="text-sm text-destructive" role="status">
              Heatmap quotes unavailable.
            </p>
            <Button variant="ghost" size="sm" onClick={() => { void refetch(); void quotes.refetch(); }} className="ml-auto">Retry</Button>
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
            {!isLoading && filteredData.length > 0 && (
              <ul aria-label="Session change scale" className="mb-3 flex flex-wrap gap-x-4 gap-y-2 border-y border-border py-3 text-xs">
                {CHANGE_BANDS.map(band => (
                  <li className="flex items-center gap-2" key={band.label}>
                    <span className="size-4 rounded border border-border" style={{ background: bandBackground(band) }} aria-hidden="true" />
                    {band.label}
                  </li>
                ))}
              </ul>
            )}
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
                <div className="grid grid-cols-2 gap-1 sm:flex sm:flex-wrap" role="group" aria-label="Heatmap stocks">
                  {filteredData.map(stock => {
                    const maxCap = filteredData[0]?.marketCap || 1;
                    const ratio = Math.log(stock.marketCap + 1) / Math.log(maxCap + 1);
                    const width = Math.round(112 + 116 * ratio);
                    const symKey = formatStockSymbol(stock.symbol).toUpperCase();
                    const isVideo = videoSet.has(symKey);
                    const isEligible = eligibleSet.has(symKey);
                    return (
                      <button key={stock.symbol} type="button"
                        className={cn(
                          'flex min-h-24 min-w-0 flex-auto flex-col items-start gap-1 rounded-md border p-2.5 text-left',
                          isEligible ? 'border-primary ring-1 ring-primary/50' : 'border-border',
                        )}
                        style={{ flexBasis: `${width}px`, background: bandBackground(changeBand(stock.changePercent)) }}
                        aria-haspopup="dialog"
                        aria-label={`${formatStockSymbol(stock.symbol)}, ${formatQuoteChange(stock.changePercent)}, ${formatQuotePrice(stock.price)}`}
                        onClick={event => {
                          selectedTile.current = event.currentTarget;
                          setSelectedSymbol(stock.symbol);
                        }}>
                        <span className="w-full truncate font-mono text-sm font-semibold">
                          {isVideo ? '★ ' : ''}{formatStockSymbol(stock.symbol)}
                        </span>
                        <span className="text-xs">{stock.sector}</span>
                        <span className="mt-auto flex w-full flex-wrap items-baseline justify-between gap-x-2">
                          <span className="text-sm font-semibold">{formatQuoteChange(stock.changePercent)}</span>
                          <span className="text-xs">{formatQuotePrice(stock.price)}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>

                {/* Stock details */}
                {selectedStock && (
                  <dialog ref={detailsDialog} aria-labelledby="heatmap-stock-title"
                    className="research-stock-dialog"
                    onCancel={event => { event.preventDefault(); dismissStockDetails(); }}
                    onClick={event => { if (event.target === event.currentTarget) dismissStockDetails(); }}>
                    <Card className="shadow-4 border-primary/30">
                      <CardBody className="p-md space-y-sm">
                        <div className="flex items-center justify-between">
                          <div>
                            <h3 id="heatmap-stock-title" className="font-bold font-mono text-lg">{formatStockSymbol(selectedStock.symbol)}</h3>
                            <span className="text-xs text-muted-foreground ml-2">{selectedStock.name}</span>
                          </div>
                          <Button variant="ghost" size="icon" aria-label="Close stock details" onClick={dismissStockDetails}>
                            <ChevronDown className="h-4 w-4" />
                          </Button>
                        </div>
                        <div className="grid grid-cols-2 gap-sm text-xs">
                          <div>
                            <p className="text-muted-foreground">Price</p>
                            <p className="font-mono font-semibold">{formatQuotePrice(selectedStock.price)}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Change</p>
                            <p className={cn('font-mono font-semibold', selectedStock.changePercent >= 0 ? 'text-bullish' : 'text-destructive')}>
                              {formatQuoteChange(selectedStock.changePercent)} ({formatResearchPriceChange(selectedStock.change)})
                            </p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Volume</p>
                            <p className="font-mono">{formatResearchVolume(selectedStock.volume)}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Market Cap</p>
                            <p className="font-mono">{formatResearchMarketCap(selectedStock.marketCap)}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Sector</p>
                            <p className="font-mono">{selectedStock.sector}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground">Index</p>
                            <p className="font-mono text-xs">
                              {selectedStock.isNifty50 ? 'N50 ' : ''}{selectedStock.isBankNifty ? 'BN' : ''}
                            </p>
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-2 border-t border-border pt-2">
                          <Button asChild size="sm" variant="outline">
                            <Link to={`/chart?symbol=${encodeURIComponent(formatStockSymbol(selectedStock.symbol))}`}>View chart</Link>
                          </Button>
                          <Button asChild size="sm" variant="ghost">
                            <Link to={`/ai-analysis?symbol=${encodeURIComponent(formatStockSymbol(selectedStock.symbol))}`}>AI Research</Link>
                          </Button>
                        </div>
                      </CardBody>
                    </Card>
                  </dialog>
                )}
              </div>
            )}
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