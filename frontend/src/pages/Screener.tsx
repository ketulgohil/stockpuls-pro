import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { ResearchSortHeader, ResearchTableRegion, useResearchSort } from '@/features/research/researchTable';
import { formatResearchVolume } from '@/features/research/format';
import '@/features/research/research.css';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { useState, useCallback, useMemo } from 'react';
import { Search, Filter, Clock, X, Download, TrendingUp } from 'lucide-react';
import { Card, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Table, TableHeader, TableRow, TableCell } from '@/components/ui/table';
import { VirtualizedTable, type Column } from '@/components/ui/virtualized-table';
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
    'BANKBARODA', 'BANKINDIA', 'CANBK', 'FEDERALBNK', 'IDFCFIRSTB', 'INDUSINDBK',
    'PNB', 'UNIONBANK', 'YESBANK', 'ICICIPRULI', 'ICICIGI', 'HDFCAMC', 'NUVAMA',
    'SBICARD', 'CHOLAFIN', 'MUTHOOTFIN', 'MANAPPURAM', 'BAJAJHLDNG', 'BAJAJAUTO',
    'TVSMOTOR', 'EICHERMOT', 'HEROMOTOCO', 'BAJAJAUTO', 'ASHOKLEY', 'TATAMOTORS',
    'M&M', 'MARUTI', 'TVSMOTOR', 'EICHERMOT', 'BALKRISIND', 'MRF', 'APOLLOTYRE',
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
    // Apply preset filter logic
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
    gainers: filteredData.filter(s => s.changePercent > 0).length,
    losers: filteredData.filter(s => s.changePercent < 0).length,
    bullish: filteredData.filter(s => s.signal === 'BULLISH').length,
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

  const sorting = useResearchSort<keyof StockData>('symbol');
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

  const columns = useMemo<Column<StockData>[]>(
    () => [
      { key: 'symbol', header: 'Symbol', width: 145, align: 'left', render: (item) => (
        <div className="flex items-center gap-1.5 min-w-0">
          <button
            type="button"
            onClick={() => navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(item.symbol))}`)}
            className="inline-flex min-h-[36px] items-center font-semibold text-foreground hover:text-primary transition-colors text-left"
          >
            {formatStockSymbol(item.symbol)}
          </button>
          {item.videoWatch && <Badge variant="default" size="sm">Video</Badge>}
        </div>
      )},
      { key: 'ltp', header: 'Last price', width: 105, align: 'right', render: (item) => (
        <span className="font-mono text-foreground">{formatQuotePrice(item.ltp)}</span>
      )},
      { key: 'changePercent', header: 'Change %', width: 95, align: 'right', render: (item) => (
        <span className={cn('font-mono font-semibold', item.changePercent >= 0 ? 'text-bullish' : 'text-bearish')}>
          {formatQuoteChange(item.changePercent)}
        </span>
      )},
      { key: 'volume', header: 'Volume', width: 100, align: 'right', render: (item) => (
        <span className="font-mono text-muted-foreground">{formatResearchVolume(item.volume)}</span>
      )},
      { key: 'signal', header: 'Signal', width: 110, align: 'center', render: (item) => (
        <Badge variant={getSignalVariant(item.signal)} size="sm" dot>
          {item.signal}
        </Badge>
      )},
      { key: 'sector', header: 'Sector', width: 170, align: 'left', render: (item) => (
        <span className="text-sm text-muted-foreground hidden md:block">{item.sector}</span>
      )},
      { key: 'indicators', header: 'Setups', width: 180, align: 'left', render: (item) => (
        item.indicators.length > 0 ? (
          <div className="flex flex-wrap gap-1">
            {item.indicators.slice(0, 2).map(tag => (
              <span key={tag} className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                {eligibleLabels[tag] ?? tag}
              </span>
            ))}
          </div>
        ) : <span className="text-xs text-muted-foreground">—</span>
      )},
      { key: 'action', header: 'Chart', width: 72, align: 'right', render: (item) => (
        <Button
          size="sm"
          variant="outline"
          className="min-h-[36px] min-w-[40px]"
          aria-label={`Open ${formatStockSymbol(item.symbol)} chart`}
          onClick={() => navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(item.symbol))}`)}
        >
          <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />
        </Button>
      )},
    ],
    [navigate, eligibleLabels]
  );

  const hasActiveFilters = filters.symbol || filters.minChangePercent || filters.minVolume || filters.sector !== 'All' || filters.preset;

  const sortedColumns = columns.map(column => {
    const key = column.key as keyof StockData;
    const isSortable = key !== ('action' as keyof StockData) && key !== 'indicators';
    return {
      ...column,
      sortable: isSortable,
      sortDirection: isSortable && sorting.key === key ? sorting.direction === 'asc' ? 'ascending' as const : 'descending' as const : 'none' as const,
      onSort: isSortable ? () => sorting.select(key, column.align === 'right' ? 'desc' : 'asc') : undefined,
    };
  });

  // Consistent height for virtualized table (both loading and data states)
  const VIRTUALIZED_TABLE_HEIGHT = 500;

  return (
    <div className="research-workspace space-y-lg md:space-y-xl">
      {/* Header with Title and Clear Filters */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Stock Screener</h1>
          <p className="text-sm text-muted-foreground mt-xs">Filter and screen stocks with preset strategies or custom criteria</p>
        </div>
        {hasActiveFilters && (
          <Button variant="ghost" size="sm" onClick={handleClearFilters} className="mt-sm sm:mt-0">
            <X className="h-4 w-4 mr-1" />
            Clear Filters
          </Button>
        )}
      </div>

      {/* Preset Filter Chips */}
      <Card className="card-dashboard p-5 space-y-3">
        <div className="flex items-center gap-2">
          <Filter className="h-4 w-4 text-muted-foreground" />
          <h2 className="text-sm font-semibold text-foreground">Preset Strategies</h2>
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Preset filter strategies">
          {PRESET_FILTERS.map((preset) => (
            <Button
              key={preset.id}
              variant={filters.preset === preset.id ? 'primary' : 'outline'}
              size="sm"
              onClick={() => handlePresetSelect(preset.id)}
              className="transition-colors"
              aria-pressed={filters.preset === preset.id}
            >
              {preset.label}
            </Button>
          ))}
        </div>
      </Card>

      {/* Custom Filter Inputs */}
      <Card className="card-dashboard p-5 space-y-3">
        <div className="flex items-center gap-2">
          <Search className="h-4 w-4 text-muted-foreground" />
          <h2 className="text-sm font-semibold text-foreground">Custom Filters</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 items-end">
          {/* Symbol Search */}
          <div>
            <label htmlFor="symbol-search" className="block text-xs font-medium text-muted-foreground mb-1.5">
              Symbol
            </label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <input
                id="symbol-search"
                type="text"
                placeholder="Search symbol…"
                value={filters.symbol}
                onChange={(e) => handleFilterChange('symbol', e.target.value)}
                className="input-base"
                style={{ paddingLeft: '2.25rem' }}
                aria-label="Search by symbol"
              />
            </div>
          </div>

          {/* Min Change % */}
          <div>
            <label htmlFor="min-change" className="block text-xs font-medium text-muted-foreground mb-1.5">
              Min Change %
            </label>
            <input
              id="min-change"
              type="number"
              step="0.1"
              placeholder="e.g., 2.5"
              value={filters.minChangePercent}
              onChange={(e) => handleFilterChange('minChangePercent', e.target.value)}
              className="input-base"
              aria-label="Minimum change percentage"
            />
          </div>

          {/* Min Volume */}
          <div>
            <label htmlFor="min-volume" className="block text-xs font-medium text-muted-foreground mb-1.5">
              Min Volume
            </label>
            <input
              id="min-volume"
              type="number"
              step="1000"
              placeholder="e.g., 100000"
              value={filters.minVolume}
              onChange={(e) => handleFilterChange('minVolume', e.target.value)}
              className="input-base"
              aria-label="Minimum volume"
            />
          </div>

          {/* Sector Select */}
          <div>
            <label htmlFor="sector-select" className="block text-xs font-medium text-muted-foreground mb-1.5">
              Sector
            </label>
            <select
              id="sector-select"
              value={filters.sector}
              onChange={(e) => handleFilterChange('sector', e.target.value)}
              className="input-base bg-background"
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
      </Card>

      {/* Results Table */}
      <Card className="card-dashboard overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-border">
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-muted-foreground" />
              <h2 className="text-sm font-semibold text-foreground">
                Results ({filteredData.length} stocks)
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full bg-success/10 px-2.5 py-0.5 font-medium text-bullish">
                Gainers {summary.gainers}
              </span>
              <span className="rounded-full bg-destructive/10 px-2.5 py-0.5 font-medium text-bearish">
                Losers {summary.losers}
              </span>
              <span className="rounded-full bg-primary/10 px-2.5 py-0.5 font-medium text-primary">
                Eligible {summary.eligible}
              </span>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {isLoading && (
              <span className="flex items-center gap-xs text-xs text-muted-foreground">
                <span className="animate-spin h-4 w-4 border-2 border-primary border-t-transparent rounded-full" aria-hidden="true" />
                Loading...
              </span>
            )}
            <Button variant="outline" size="sm" onClick={handleExportCsv} disabled={filteredData.length === 0}>
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </Button>
          </div>
        </div>
        <CardBody className="p-0">
          {error ? (
            <div className="flex flex-col items-center justify-center py-12 px-lg text-center">
              <div className="text-destructive mb-sm" role="alert">
                <svg className="h-10 w-10 mx-auto" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                </svg>
              </div>
              <p className="text-foreground mb-md">{error}</p>
              <Button variant="outline" size="sm" onClick={() => void quotes.refetch()}>
                Retry
              </Button>
            </div>
          ) : isLoading ? (
            <VirtualizedTable
              items={[]}
              columns={columns}
              rowHeight={48}
              height={VIRTUALIZED_TABLE_HEIGHT}
              loading
              loadingSkeletonCount={10}
              stickyHeader
            />
          ) : filteredData.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-12 px-lg text-center">
              <Search className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
              <p className="text-muted-foreground">No stocks match your filters</p>
              <p className="text-xs text-muted-foreground/70 mt-xs">Try adjusting your filter criteria</p>
            </div>
          ) : filteredData.length > 50 ? (
            <div className="overflow-x-auto">
              <VirtualizedTable
                items={sortedData}
                columns={sortedColumns}
                rowHeight={48}
                height={VIRTUALIZED_TABLE_HEIGHT}
                overscan={5}
                stickyHeader
                getRowKey={(item) => item.symbol}
              />
            </div>
          ) : (
            <ResearchTableRegion label="Screener results, scroll for more columns">
              <Table className="table-base" aria-label="Screener results">
                <TableHeader>
                  <TableRow>
                    {columns.map(column => {
                      const key = column.key as keyof StockData;
                      return <ResearchSortHeader key={key} numeric={column.align === 'right'}
                        direction={sorting.key === key ? sorting.direction : undefined}
                        onSort={() => sorting.select(key, column.align === 'right' ? 'desc' : 'asc')}>{column.header}</ResearchSortHeader>;
                    })}
                  </TableRow>
                </TableHeader>
                <tbody>
                  {sortedData.map((stock) => (
                    <TableRow key={stock.symbol} hover>
                      <TableCell className="font-semibold text-foreground px-lg py-md">
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(stock.symbol))}`)}
                            className="hover:text-primary transition-colors text-left"
                          >
                            {formatStockSymbol(stock.symbol)}
                          </button>
                          {stock.videoWatch && <Badge variant="default" size="sm">Video</Badge>}
                        </div>
                      </TableCell>
                      <TableCell className="font-mono text-foreground text-right px-lg py-md">{formatQuotePrice(stock.ltp)}</TableCell>
                      <TableCell className={cn('font-mono font-semibold text-right px-lg py-md', stock.changePercent >= 0 ? 'text-bullish' : 'text-bearish')}>
                        {formatQuoteChange(stock.changePercent)}
                      </TableCell>
                      <TableCell className="font-mono text-muted-foreground text-right px-lg py-md">{formatResearchVolume(stock.volume)}</TableCell>
                      <TableCell className="px-lg py-md text-center">
                        <Badge variant={getSignalVariant(stock.signal)} size="sm" dot>
                          {stock.signal}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-sm text-muted-foreground px-lg py-md">{stock.sector}</TableCell>
                      <TableCell className="px-lg py-md">
                        {stock.indicators.length > 0 ? (
                          <div className="flex flex-wrap gap-1">
                            {stock.indicators.slice(0, 2).map(tag => (
                              <span key={tag} className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                                {eligibleLabels[tag] ?? tag}
                              </span>
                            ))}
                          </div>
                        ) : <span className="text-xs text-muted-foreground">—</span>}
                      </TableCell>
                      <TableCell className="px-lg py-md text-right">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => navigate(`/chart?symbol=${encodeURIComponent(formatStockSymbol(stock.symbol))}`)}
                        >
                          <TrendingUp className="h-3.5 w-3.5" />
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </tbody>
              </Table>
            </ResearchTableRegion>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

export default Screener;