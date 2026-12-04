import { formatStockSymbol } from '@/lib/stockSymbol';
import { ResearchSortHeader, ResearchTableRegion, useResearchSort } from '@/features/research/researchTable';
import { formatResearchVolume } from '@/features/research/format';
import '@/features/research/research.css';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { useState, useCallback, useMemo } from 'react';
import { Search, Filter, Clock, X } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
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
}

interface FilterState {
  symbol: string;
  minChangePercent: string;
  minVolume: string;
  sector: string;
  preset: string | null;
}

const PRESET_FILTERS = [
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
  const [filters, setFilters] = useState<FilterState>({
    symbol: '',
    minChangePercent: '',
    minVolume: '',
    sector: 'All',
    preset: null,
  });
  const quotes = useLiveQuotes(SCREENER_SYMBOLS);
  const isLoading = quotes.isPending;
  const error = quotes.isError ? 'Stock quotes unavailable' : null;
  const filteredData = useMemo(() => {
    const rows = Object.entries(quotes.data ?? {}).map(([symbol, quote]): StockData => ({
      symbol, ltp: quote.price, changePercent: quote.changePercent, volume: quote.volume ?? 0,
      signal: quote.change > 0 ? 'BULLISH' : quote.change < 0 ? 'BEARISH' : 'NEUTRAL',
      sector: quote.sector ?? '—',
    }));
    return applyFilters(rows, filters);
  }, [filters, quotes.data]);

  const sorting = useResearchSort<keyof StockData>('symbol');
  const sortedData = sorting.order(filteredData, (stock, key) => stock[key]);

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
      { key: 'symbol', header: 'Symbol', width: 220, align: 'left', render: (item) => (
        <span className="font-semibold text-foreground">{formatStockSymbol(item.symbol)}</span>
      )},
      { key: 'ltp', header: 'Last price', width: 220, align: 'right', render: (item) => (
        <span className="font-mono text-foreground">{formatQuotePrice(item.ltp)}</span>
      )},
      { key: 'changePercent', header: 'Change %', width: 200, align: 'right', render: (item) => (
        <span className={cn('font-mono font-semibold', item.changePercent >= 0 ? 'text-bullish' : 'text-bearish')}>
          {formatQuoteChange(item.changePercent)}
        </span>
      )},
      { key: 'volume', header: 'Volume', width: 180, align: 'right', render: (item) => (
        <span className="font-mono text-muted-foreground">{formatResearchVolume(item.volume)}</span>
      )},
      { key: 'signal', header: 'Signal', width: 200, align: 'center', render: (item) => (
        <Badge variant={getSignalVariant(item.signal)} size="sm" dot>
          {item.signal}
        </Badge>
      )},
      { key: 'sector', header: 'Sector', width: 200, align: 'left', render: (item) => (
        <span className="text-sm text-muted-foreground hidden md:block">{item.sector}</span>
      )},
    ],
    []
  );

  const hasActiveFilters = filters.symbol || filters.minChangePercent || filters.minVolume || filters.sector !== 'All' || filters.preset;

  const sortedColumns = columns.map(column => {
    const key = column.key as keyof StockData;
    return {
      ...column,
      sortable: true,
      sortDirection: sorting.key === key ? sorting.direction === 'asc' ? 'ascending' as const : 'descending' as const : 'none' as const,
      onSort: () => sorting.select(key, column.align === 'right' ? 'desc' : 'asc'),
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
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Filter className="h-4 w-4" />
            Preset Strategies
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="flex flex-wrap gap-sm" role="group" aria-label="Preset filter strategies">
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
        </CardBody>
      </Card>

      {/* Custom Filter Inputs */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Search className="h-4 w-4" />
            Custom Filters
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-md">
            {/* Symbol Search */}
            <div className="relative">
              <label htmlFor="symbol-search" className="sr-only">Symbol Search</label>
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <Input
                id="symbol-search"
                type="text"
                placeholder="Search symbol…"
                value={filters.symbol}
                onChange={(e) => handleFilterChange('symbol', e.target.value)}
                className="pl-10"
                aria-label="Search by symbol"
              />
            </div>

            {/* Min Change % */}
            <div>
              <label htmlFor="min-change" className="block text-xs font-medium text-muted-foreground mb-xs">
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
              <label htmlFor="min-volume" className="block text-xs font-medium text-muted-foreground mb-xs">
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
              <label htmlFor="sector-select" className="block text-xs font-medium text-muted-foreground mb-xs">
                Sector
              </label>
              <select
                id="sector-select"
                value={filters.sector}
                onChange={(e) => handleFilterChange('sector', e.target.value)}
                className="input-base appearance-none bg-background"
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

      {/* Results Table */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Clock className="h-4 w-4" />
            Results ({filteredData.length} stocks)
          </CardTitle>
          {isLoading && (
            <span className="flex items-center gap-xs text-xs text-muted-foreground">
              <span className="animate-spin h-4 w-4 border-2 border-primary border-t-transparent rounded-full" aria-hidden="true" />
              Loading...
            </span>
          )}
        </CardHeader>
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
                      <TableCell className="font-semibold text-foreground px-lg py-md">{formatStockSymbol(stock.symbol)}</TableCell>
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