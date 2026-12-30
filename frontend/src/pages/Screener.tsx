import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { ResearchSortHeader, useResearchSort } from '@/features/research/researchTable';
import { formatResearchVolume } from '@/features/research/format';
import '@/features/research/research.css';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { useState, useCallback, useMemo } from 'react';
import { Search, Filter, X, Download, TrendingUp, AlertTriangle, RefreshCw } from 'lucide-react';
import { Card, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { TableHeader, TableRow, TableCell } from '@/components/ui/table';
import { cn } from '@/components/ui/cn';

interface StockData {
  symbol: string;
  ltp: number;
  changePercent: number;
  volume: number;
  signal: 'BULLISH' | 'BEARISH' | 'NEUTRAL';
  sector: string;
  indicators: string[];
  videoWatch: boolean;
}

interface EligibleMapResponse {
  labels: Record<string, string>;
  stocks: Array<{
    symbol: string;
    indicators: string[];
    video_watch: boolean;
  }>;
}

const SECTOR_FALLBACK: Record<string, string> = {
  ACC: 'Materials', AMBUJACEM: 'Materials', SHREECEM: 'Materials', ULTRACEMCO: 'Materials',
  GRASIM: 'Materials', HINDALCO: 'Materials', JSWSTEEL: 'Materials', TATASTEEL: 'Materials',
  PIDILITIND: 'Materials', BERGEPAINT: 'Materials', ASIANPAINT: 'Materials', UPL: 'Materials',
  ADANIGREEN: 'Utilities', ADANIPOWER: 'Utilities', ADANITRANS: 'Utilities', ADANITOTAL: 'Utilities',
  NTPC: 'Utilities', POWERGRID: 'Utilities',
  ADANIPORTS: 'Industrial', ADANIENT: 'Industrial', LT: 'Industrial',
  ASHOKLEY: 'Industrial', TATAMOTORS: 'Industrial', 'M&M': 'Industrial', MARUTI: 'Industrial',
  TVSMOTOR: 'Industrial', EICHERMOT: 'Industrial', HEROMOTOCO: 'Industrial', BAJAJAUTO: 'Industrial',
  BALKRISIND: 'Industrial', MRF: 'Industrial', APOLLOTYRE: 'Industrial', CEATLTD: 'Industrial',
  JKTYRE: 'Industrial', BOSCHLTD: 'Industrial', MOTHERSUMI: 'Industrial', SUNDRMFAST: 'Industrial',
  SCHAEFFLER: 'Industrial', HAVELLS: 'Industrial', VOLTAS: 'Industrial', WHIRLPOOL: 'Industrial',
  BANKBARODA: 'Financial Services', BANKINDIA: 'Financial Services', CANBK: 'Financial Services',
  FEDERALBNK: 'Financial Services', IDFCFIRSTB: 'Financial Services', INDUSINDBK: 'Financial Services',
  PNB: 'Financial Services', UNIONBANK: 'Financial Services', YESBANK: 'Financial Services',
  ICICIPRULI: 'Financial Services', ICICIGI: 'Financial Services', HDFCAMC: 'Financial Services',
  NUVAMA: 'Financial Services', SBICARD: 'Financial Services', CHOLAFIN: 'Financial Services',
  MUTHOOTFIN: 'Financial Services', MANAPPURAM: 'Financial Services', BAJAJHLDNG: 'Financial Services',
  HDFCBANK: 'Financial Services', ICICIBANK: 'Financial Services', SBIN: 'Financial Services',
  KOTAKBANK: 'Financial Services', AXISBANK: 'Financial Services', BAJFINANCE: 'Financial Services',
  BAJAJFINSV: 'Financial Services', SBILIFE: 'Financial Services', HDFCLIFE: 'Financial Services',
  TCS: 'Technology', INFY: 'Technology', WIPRO: 'Technology', HCLTECH: 'Technology', TECHM: 'Technology',
  SUNPHARMA: 'Healthcare', DRREDDY: 'Healthcare', CIPLA: 'Healthcare', APOLLOHOSP: 'Healthcare',
  DIVISLAB: 'Healthcare', BIOCON: 'Healthcare',
  RELIANCE: 'Energy', ONGC: 'Energy', COALINDIA: 'Energy', BPCL: 'Energy',
  HINDUNILVR: 'Consumer Goods', ITC: 'Consumer Goods', NESTLEIND: 'Consumer Goods', TITAN: 'Consumer Goods',
  BRITANNIA: 'Consumer Goods', TATACONSUM: 'Consumer Goods', GODREJCP: 'Consumer Goods',
  MARICO: 'Consumer Goods', COLPAL: 'Consumer Goods', DABUR: 'Consumer Goods',
  BHARTIARTL: 'Communication',
};

interface FilterState {
  symbol: string;
  minChangePercent: string;
  minVolume: string;
  sector: string;
  preset: string | null;
}

const PRESET_FILTERS = [
  { id: 'eligible_setups', label: 'Eligible Setups', apply: (stock: StockData) => stock.indicators.length > 0 },
  { id: 'video_watch', label: 'Video Watchlist', apply: (stock: StockData) => stock.videoWatch },
  { id: 'intraday_gainers', label: 'Intraday Gainers', apply: (stock: StockData) => stock.changePercent > 2 },
  { id: 'intraday_losers', label: 'Intraday Losers', apply: (stock: StockData) => stock.changePercent < -2 },
  { id: 'volume_surge', label: 'Volume Surge', apply: (stock: StockData) => stock.volume > 5000000 },
  { id: 'breakout', label: 'Breakout', apply: (stock: StockData) => stock.changePercent > 5 && stock.volume > 3000000 },
  { id: 'high_rsi', label: 'High RSI', apply: (stock: StockData) => stock.changePercent > 3 },
  { id: 'oversold', label: 'Oversold', apply: (stock: StockData) => stock.changePercent < -3 },
];

const SECTORS = [
  'All',
  'Technology',
  'Financial Services',
  'Consumer Goods',
  'Healthcare',
  'Energy',
  'Industrial',
  'Materials',
  'Real Estate',
  'Utilities',
  'Communication',
];

const SCREENER_SYMBOLS = [...new Set([
  'RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'HINDUNILVR', 'ITC', 'SBIN',
  'BHARTIARTL', 'KOTAKBANK', 'LT', 'AXISBANK', 'ASIANPAINT', 'MARUTI', 'SUNPHARMA',
  'TITAN', 'ULTRACEMCO', 'WIPRO', 'NESTLEIND', 'POWERGRID', 'NTPC', 'TATAMOTORS',
  'BAJFINANCE', 'HCLTECH', 'JSWSTEEL', 'ADANIENT', 'ONGC', 'COALINDIA', 'TATASTEEL',
  'BAJAJFINSV', 'M&M', 'TECHM', 'GRASIM', 'DRREDDY', 'CIPLA', 'EICHERMOT', 'HEROMOTOCO',
  'BRITANNIA', 'APOLLOHOSP', 'DIVISLAB', 'BPCL', 'HINDALCO', 'SHREECEM', 'UPL',
  'TATACONSUM', 'INDUSINDBK', 'SBILIFE', 'HDFCLIFE', 'PIDILITIND', 'BERGEPAINT',
  'GODREJCP', 'MARICO', 'COLPAL', 'DABUR', 'HAVELLS', 'VOLTAS', 'WHIRLPOOL', 'AMBUJACEM',
  'ACC', 'ADANIPORTS', 'ADANIPOWER', 'ADANIGREEN', 'ADANITRANS', 'ADANITOTAL',
  'BANKBARODA', 'BANKINDIA', 'CANBK', 'FEDERALBNK', 'IDFCFIRSTB',
  'PNB', 'UNIONBANK', 'YESBANK', 'ICICIPRULI', 'ICICIGI', 'HDFCAMC', 'NUVAMA',
  'SBICARD', 'CHOLAFIN', 'MUTHOOTFIN', 'MANAPPURAM', 'BAJAJHLDNG', 'BAJAJAUTO',
  'TVSMOTOR', 'ASHOKLEY', 'BALKRISIND', 'MRF', 'APOLLOTYRE',
  'CEATLTD', 'JKTYRE', 'BOSCHLTD', 'MOTHERSUMI', 'SUNDRMFAST', 'SCHAEFFLER',
])];

const applyFilters = (data: StockData[], filters: FilterState): StockData[] => {
  return data.filter((stock) => {
    if (filters.symbol && !stock.symbol.toLowerCase().includes(filters.symbol.toLowerCase())) {
      return false;
    }
    if (filters.minChangePercent && stock.changePercent < parseFloat(filters.minChangePercent)) {
      return false;
    }
    if (filters.minVolume && stock.volume < parseFloat(filters.minVolume)) {
      return false;
    }
    if (filters.sector && filters.sector !== 'All' && stock.sector !== filters.sector) {
      return false;
    }
    if (filters.preset) {
      const preset = PRESET_FILTERS.find((p) => p.id === filters.preset);
      if (preset && !preset.apply(stock)) {
        return false;
      }
    }
    return true;
  });
};

const getSignalVariant = (signal: string): 'success' | 'destructive' | 'warning' => {
  switch (signal) {
    case 'BULLISH':
      return 'success';
    case 'BEARISH':
      return 'destructive';
    default:
      return 'warning';
  }
};

type SortColumn = {
  key: keyof StockData | 'action';
  header: string;
  align: 'left' | 'right' | 'center';
  sortable: boolean;
};

const TABLE_COLUMNS: SortColumn[] = [
  { key: 'symbol', header: 'Symbol', align: 'left', sortable: true },
  { key: 'ltp', header: 'Last price', align: 'right', sortable: true },
  { key: 'changePercent', header: 'Change %', align: 'right', sortable: true },
  { key: 'volume', header: 'Volume', align: 'right', sortable: true },
  { key: 'signal', header: 'Signal', align: 'center', sortable: true },
  { key: 'indicators', header: 'Setups', align: 'left', sortable: false },
  { key: 'action', header: 'Chart', align: 'right', sortable: false },
];

export function Screener() {
  const navigate = useNavigate();
  const [filters, setFilters] = useState<FilterState>({
    symbol: '',
    minChangePercent: '',
    minVolume: '',
    sector: 'All',
    preset: null,
  });

  const quotes = useLiveQuotes(SCREENER_SYMBOLS);
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<EligibleMapResponse>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });

  const eligibleMap = useMemo(() => {
    const map = new Map<string, { indicators: string[]; videoWatch: boolean }>();
    for (const row of eligible.data?.stocks ?? []) {
      map.set(row.symbol.toUpperCase(), { indicators: row.indicators, videoWatch: row.video_watch });
    }
    return map;
  }, [eligible.data]);

  const eligibleLabels = eligible.data?.labels ?? {};
  const isLoading = quotes.isPending;
  const error = quotes.isError ? 'Stock quotes unavailable' : null;

  const filteredData = useMemo(() => {
    const rows = Object.entries(quotes.data ?? {}).map(([symbol, quote]): StockData => {
      const clean = formatStockSymbol(symbol).toUpperCase();
      const info = eligibleMap.get(clean);
      return {
        symbol,
        ltp: quote.price,
        changePercent: quote.changePercent,
        volume: quote.volume ?? 0,
        signal: quote.change > 0 ? 'BULLISH' : quote.change < 0 ? 'BEARISH' : 'NEUTRAL',
        sector: quote.sector || SECTOR_FALLBACK[clean] || '—',
        indicators: info?.indicators ?? [],
        videoWatch: info?.videoWatch ?? false,
      };
    });
    return applyFilters(rows, filters);
  }, [filters, quotes.data, eligibleMap]);

  const summary = useMemo(() => ({
    total: filteredData.length,
    gainers: filteredData.filter(s => s.changePercent > 0).length,
    losers: filteredData.filter(s => s.changePercent < 0).length,
    eligible: filteredData.filter(s => s.indicators.length > 0).length,
  }), [filteredData]);

  const handleExportCsv = useCallback(() => {
    const header = ['Symbol', 'Last Price', 'Change %', 'Volume', 'Signal', 'Sector', 'Indicators'];
    const lines = filteredData.map(s => [
      formatStockSymbol(s.symbol),
      s.ltp.toFixed(2),
      s.changePercent.toFixed(2),
      s.volume,
      s.signal,
      s.sector,
      s.indicators.join('|'),
    ].join(','));
    const blob = new Blob([[header.join(','), ...lines].join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `stockpulse-screener-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }, [filteredData]);

  const sorting = useResearchSort<keyof StockData>('changePercent');
  const sortedData = sorting.order(filteredData, (stock, key) => {
    const val = stock[key];
    if (Array.isArray(val)) return val.join(',');
    if (typeof val === 'boolean') return val ? 1 : 0;
    return val;
  });

  const handleFilterChange = useCallback((key: keyof FilterState, value: string) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
  }, []);

  const handlePresetSelect = useCallback((presetId: string) => {
    setFilters((prev) => ({ ...prev, preset: prev.preset === presetId ? null : presetId }));
  }, []);

  const handleClearFilters = useCallback(() => {
    setFilters({
      symbol: '',
      minChangePercent: '',
      minVolume: '',
      sector: 'All',
      preset: null,
    });
  }, []);

  const openChart = useCallback((symbol: string) => {
    navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(symbol))}`);
  }, [navigate]);

  const hasActiveFilters = Boolean(
    filters.symbol || filters.minChangePercent || filters.minVolume || filters.sector !== 'All' || filters.preset
  );

  return (
    <div className="space-y-4 min-w-0">
      {/* Header */}
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">Stock Screener</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Filter tracked NSE stocks by preset strategies, price move, volume, or sector
          </p>
        </div>
        <div className="flex items-center gap-2">
          {hasActiveFilters && (
            <Button variant="ghost" size="sm" onClick={handleClearFilters}>
              <X className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
              Clear filters
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={handleExportCsv} disabled={filteredData.length === 0}>
            <Download className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
            Export CSV
          </Button>
        </div>
      </header>

      {/* Summary metrics */}
      <dl className="grid grid-cols-2 sm:grid-cols-4 border border-border rounded-xl bg-card overflow-hidden font-mono tabular-nums">
        <div className="px-4 py-3">
          <dt className="font-sans text-xs text-muted-foreground">Matches</dt>
          <dd className="text-lg font-semibold text-foreground mt-0.5">{summary.total}</dd>
        </div>
        <div className="px-4 py-3 border-l border-border">
          <dt className="font-sans text-xs text-muted-foreground">Gainers</dt>
          <dd className="text-lg font-semibold text-bullish mt-0.5">{summary.gainers}</dd>
        </div>
        <div className="px-4 py-3 border-t sm:border-t-0 sm:border-l border-border">
          <dt className="font-sans text-xs text-muted-foreground">Losers</dt>
          <dd className="text-lg font-semibold text-bearish mt-0.5">{summary.losers}</dd>
        </div>
        <div className="px-4 py-3 border-t border-l sm:border-t-0 border-border">
          <dt className="font-sans text-xs text-muted-foreground">Eligible setups</dt>
          <dd className="text-lg font-semibold text-primary mt-0.5">{summary.eligible}</dd>
        </div>
      </dl>

      {/* Unified Filter Panel */}
      <Card className="border border-border rounded-xl bg-card">
        <CardBody className="p-4 space-y-3.5">
          {/* Presets */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <Filter className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Preset strategies</span>
            </div>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Preset filter strategies">
              {PRESET_FILTERS.map((preset) => {
                const active = filters.preset === preset.id;
                return (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => handlePresetSelect(preset.id)}
                    aria-pressed={active}
                    className={cn(
                      'inline-flex items-center rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                      active
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-border bg-background/60 text-muted-foreground hover:text-foreground hover:border-foreground/30'
                    )}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="border-t border-border/60 pt-3.5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end">
            {/* Symbol Search */}
            <div>
              <label htmlFor="symbol-search" className="block text-xs font-medium text-muted-foreground mb-1">
                Symbol
              </label>
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
                <input
                  id="symbol-search"
                  type="text"
                  placeholder="Search symbol…"
                  value={filters.symbol}
                  onChange={(e) => handleFilterChange('symbol', e.target.value)}
                  className="input-base h-9 text-sm w-full"
                  style={{ paddingLeft: '2rem' }}
                  aria-label="Search by symbol"
                />
              </div>
            </div>

            {/* Min Change % */}
            <div>
              <label htmlFor="min-change" className="block text-xs font-medium text-muted-foreground mb-1">
                Min Change %
              </label>
              <input
                id="min-change"
                type="number"
                step="0.1"
                placeholder="e.g., 2.5"
                value={filters.minChangePercent}
                onChange={(e) => handleFilterChange('minChangePercent', e.target.value)}
                className="input-base h-9 text-sm w-full font-mono tabular-nums"
                aria-label="Minimum change percentage"
              />
            </div>

            {/* Min Volume */}
            <div>
              <label htmlFor="min-volume" className="block text-xs font-medium text-muted-foreground mb-1">
                Min Volume
              </label>
              <input
                id="min-volume"
                type="number"
                step="1000"
                placeholder="e.g., 100000"
                value={filters.minVolume}
                onChange={(e) => handleFilterChange('minVolume', e.target.value)}
                className="input-base h-9 text-sm w-full font-mono tabular-nums"
                aria-label="Minimum volume"
              />
            </div>

            {/* Sector Select */}
            <div>
              <label htmlFor="sector-select" className="block text-xs font-medium text-muted-foreground mb-1">
                Sector
              </label>
              <select
                id="sector-select"
                value={filters.sector}
                onChange={(e) => handleFilterChange('sector', e.target.value)}
                className="input-base h-9 text-sm w-full bg-background"
                aria-label="Filter by sector"
              >
                {SECTORS.map((sector) => (
                  <option key={sector} value={sector}>
                    {sector}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </CardBody>
      </Card>

      {/* Results */}
      <Card className="border border-border rounded-xl bg-card overflow-hidden">
        <div className="flex items-center justify-between gap-3 px-4 py-2.5 border-b border-border bg-muted/20">
          <h2 className="text-sm font-semibold text-foreground">
            Results <span className="font-normal text-muted-foreground">({sortedData.length})</span>
          </h2>
          {quotes.isFetching && !isLoading && (
            <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
              <RefreshCw className="h-3 w-3 animate-spin" aria-hidden="true" />
              Updating
            </span>
          )}
        </div>

        <CardBody className="p-0">
          {error ? (
            <div className="flex flex-col items-center justify-center py-12 px-4 text-center">
              <AlertTriangle className="h-9 w-9 text-destructive mb-2" aria-hidden="true" />
              <p className="text-sm font-medium text-foreground mb-3" role="alert">{error}</p>
              <Button variant="outline" size="sm" onClick={() => void quotes.refetch()}>
                Retry
              </Button>
            </div>
          ) : isLoading ? (
            <div className="divide-y divide-border/50" role="status" aria-label="Loading stocks">
              {Array.from({ length: 8 }).map((_, i) => (
                <div key={i} className="flex items-center justify-between gap-4 px-4 py-3 animate-pulse">
                  <div className="space-y-1.5">
                    <div className="h-3.5 w-24 rounded bg-muted" />
                    <div className="h-2.5 w-32 rounded bg-muted/70" />
                  </div>
                  <div className="h-3.5 w-16 rounded bg-muted" />
                  <div className="h-3.5 w-14 rounded bg-muted" />
                  <div className="hidden md:block h-5 w-20 rounded-full bg-muted" />
                </div>
              ))}
            </div>
          ) : sortedData.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-12 px-4 text-center">
              <Search className="h-10 w-10 text-muted-foreground/40 mb-2" aria-hidden="true" />
              <p className="text-sm font-medium text-foreground">No stocks match your filters</p>
              <p className="text-xs text-muted-foreground mt-1">Try loosening your criteria or clearing filters.</p>
              {hasActiveFilters && (
                <Button variant="outline" size="sm" className="mt-3" onClick={handleClearFilters}>
                  Clear filters
                </Button>
              )}
            </div>
          ) : (
            <>
              {/* Desktop table — single consistent view, sticky header, zero horizontal scroll */}
              <div className="hidden md:block max-h-[580px] overflow-y-auto">
                <table className="w-full text-sm border-collapse" aria-label="Screener results">
                  <TableHeader className="sticky top-0 z-10 bg-card border-b border-border shadow-[0_1px_0_0_var(--color-border)]">
                    <TableRow>
                      {TABLE_COLUMNS.map((col) =>
                        col.sortable ? (
                          <ResearchSortHeader
                            key={col.key}
                            numeric={col.align === 'right'}
                            direction={sorting.key === col.key ? sorting.direction : undefined}
                            onSort={() => sorting.select(col.key as keyof StockData, col.align === 'right' ? 'desc' : 'asc')}
                          >
                            {col.header}
                          </ResearchSortHeader>
                        ) : (
                          <th
                            key={col.key}
                            scope="col"
                            className={cn(
                              'px-3 py-2.5 text-xs font-medium text-muted-foreground whitespace-nowrap',
                              col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left'
                            )}
                          >
                            {col.header}
                          </th>
                        )
                      )}
                    </TableRow>
                  </TableHeader>
                  <tbody className="divide-y divide-border/50">
                    {sortedData.map((stock) => (
                      <TableRow key={stock.symbol} hover className="transition-colors">
                        <TableCell className="px-3 py-2.5 align-middle min-w-0">
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => openChart(stock.symbol)}
                              className="font-semibold font-mono text-foreground hover:text-primary transition-colors text-left"
                            >
                              {formatStockSymbol(stock.symbol)}
                            </button>
                            {stock.videoWatch && <Badge variant="default" size="sm">Video</Badge>}
                          </div>
                          <p className="text-xs text-muted-foreground truncate max-w-[180px]">{stock.sector}</p>
                        </TableCell>
                        <TableCell className="px-3 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap text-foreground">
                          {formatQuotePrice(stock.ltp)}
                        </TableCell>
                        <TableCell
                          className={cn(
                            'px-3 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap font-semibold',
                            stock.changePercent >= 0 ? 'text-bullish' : 'text-bearish'
                          )}
                        >
                          {formatQuoteChange(stock.changePercent)}
                        </TableCell>
                        <TableCell className="px-3 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap text-muted-foreground">
                          {formatResearchVolume(stock.volume)}
                        </TableCell>
                        <TableCell className="px-3 py-2.5 align-middle text-center whitespace-nowrap">
                          <Badge variant={getSignalVariant(stock.signal)} size="sm" dot>
                            {stock.signal}
                          </Badge>
                        </TableCell>
                        <TableCell className="px-3 py-2.5 align-middle">
                          {stock.indicators.length > 0 ? (
                            <div className="flex flex-wrap items-center gap-1">
                              {stock.indicators.slice(0, 2).map((tag) => (
                                <span
                                  key={tag}
                                  className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary whitespace-nowrap"
                                >
                                  {eligibleLabels[tag] ?? tag}
                                </span>
                              ))}
                              {stock.indicators.length > 2 && (
                                <span className="text-[10px] text-muted-foreground">+{stock.indicators.length - 2}</span>
                              )}
                            </div>
                          ) : (
                            <span className="text-xs text-muted-foreground">—</span>
                          )}
                        </TableCell>
                        <TableCell className="px-3 py-2.5 align-middle text-right whitespace-nowrap">
                          <Button
                            size="icon"
                            variant="ghost"
                            className="h-7 w-7"
                            aria-label={`Open ${formatStockSymbol(stock.symbol)} chart`}
                            title="Open chart"
                            onClick={() => openChart(stock.symbol)}
                          >
                            <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Mobile card list — zero horizontal scroll */}
              <ul className="md:hidden divide-y divide-border/50" aria-label="Screener results">
                {sortedData.map((stock) => (
                  <li key={stock.symbol}>
                    <button
                      type="button"
                      onClick={() => openChart(stock.symbol)}
                      className="w-full text-left px-3.5 py-3 hover:bg-muted/20 transition-colors space-y-1.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="font-semibold font-mono text-sm text-foreground">
                              {formatStockSymbol(stock.symbol)}
                            </span>
                            <Badge variant={getSignalVariant(stock.signal)} size="sm" dot>
                              {stock.signal}
                            </Badge>
                            {stock.videoWatch && <Badge variant="default" size="sm">Video</Badge>}
                          </div>
                          <p className="text-xs text-muted-foreground truncate mt-0.5">
                            {stock.sector} · Vol {formatResearchVolume(stock.volume)}
                          </p>
                        </div>
                        <div className="text-right shrink-0 font-mono tabular-nums">
                          <div className="text-sm font-semibold text-foreground">{formatQuotePrice(stock.ltp)}</div>
                          <div className={cn('text-xs font-semibold', stock.changePercent >= 0 ? 'text-bullish' : 'text-bearish')}>
                            {formatQuoteChange(stock.changePercent)}
                          </div>
                        </div>
                      </div>
                      {stock.indicators.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {stock.indicators.slice(0, 3).map((tag) => (
                            <span
                              key={tag}
                              className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary"
                            >
                              {eligibleLabels[tag] ?? tag}
                            </span>
                          ))}
                        </div>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

export default Screener;
