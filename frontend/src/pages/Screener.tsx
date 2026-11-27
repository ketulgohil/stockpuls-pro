import { useState, useCallback, useMemo, useEffect, useRef } from 'react';
import { Search, Filter, Clock, X } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Table, TableHeader, TableRow, TableHeaderCell, TableCell } from '@/components/ui/table';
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

// Mock data generator for 100+ rows to demonstrate virtualization
const generateMockData = (): StockData[] => {
  const symbols = [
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
  ];

  const sectors = [
    'Technology', 'Financial Services', 'Consumer Goods', 'Healthcare',
    'Energy', 'Industrial', 'Materials', 'Real Estate', 'Utilities', 'Communication',
  ];

  const signals: Array<'BULLISH' | 'BEARISH' | 'NEUTRAL'> = ['BULLISH', 'BEARISH', 'NEUTRAL'];

  return symbols.slice(0, 100).map((symbol) => ({
    symbol,
    ltp: Number((Math.random() * 5000 + 50).toFixed(2)),
    changePercent: Number((Math.random() * 10 - 5).toFixed(2)),
    volume: Math.floor(Math.random() * 10000000) + 100000,
    signal: signals[Math.floor(Math.random() * signals.length)],
    sector: sectors[Math.floor(Math.random() * sectors.length)],
  }));
};

const ALL_MOCK_DATA = generateMockData();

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

const formatVolume = (volume: number): string => {
  if (volume >= 1e7) return `${(volume / 1e7).toFixed(1)}Cr`;
  if (volume >= 1e5) return `${(volume / 1e5).toFixed(1)}L`;
  return volume.toLocaleString();
};

export function Screener() {
  const [filters, setFilters] = useState<FilterState>({
    symbol: '',
    minChangePercent: '',
    minVolume: '',
    sector: 'All',
    preset: null,
  });
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filteredData, setFilteredData] = useState<StockData[]>([]);

  // Use ref for debounce timer to avoid unnecessary re-renders
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Simulate data fetching
  const fetchData = useCallback(async (currentFilters: FilterState) => {
    setIsLoading(true);
    setError(null);
    try {
      // Simulate API delay
      await new Promise((resolve) => setTimeout(resolve, 800));
      const result = applyFilters(ALL_MOCK_DATA, currentFilters);
      setFilteredData(result);
    } catch {
      setError('Failed to load screener data. Please try again.');
      setFilteredData([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  // Debounced effect for filter changes
  useEffect(() => {
    if (debounceTimerRef.current) {
      clearTimeout(debounceTimerRef.current);
    }
    debounceTimerRef.current = setTimeout(() => {
      fetchData(filters);
    }, 300);

    return () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
    };
  }, [filters, fetchData]);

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
      { key: 'symbol', header: 'Symbol', width: 120, align: 'left', render: (item) => (
        <span className="font-semibold text-foreground">{item.symbol}</span>
      )},
      { key: 'ltp', header: 'LTP', width: 120, align: 'right', render: (item) => (
        <span className="font-mono text-foreground">₹{item.ltp.toFixed(2)}</span>
      )},
      { key: 'changePercent', header: 'Change %', width: 120, align: 'right', render: (item) => (
        <span className={cn('font-mono font-semibold', item.changePercent >= 0 ? 'text-bullish' : 'text-bearish')}>
          {item.changePercent >= 0 ? '+' : ''}{item.changePercent.toFixed(2)}%
        </span>
      )},
      { key: 'volume', header: 'Volume', width: 140, align: 'right', render: (item) => (
        <span className="font-mono text-muted-foreground">{formatVolume(item.volume)}</span>
      )},
      { key: 'signal', header: 'Signal', width: 120, align: 'center', render: (item) => (
        <Badge variant={getSignalVariant(item.signal)} size="sm" dot>
          {item.signal}
        </Badge>
      )},
      { key: 'sector', header: 'Sector', width: 180, align: 'left', render: (item) => (
        <span className="text-sm text-muted-foreground hidden md:block">{item.sector}</span>
      )},
    ],
    []
  );

  const hasActiveFilters = filters.symbol || filters.minChangePercent || filters.minVolume || filters.sector !== 'All' || filters.preset;

  // Consistent height for virtualized table (both loading and data states)
  const VIRTUALIZED_TABLE_HEIGHT = 500;

  return (
    <div className="space-y-lg md:space-y-xl">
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
              <input
                id="symbol-search"
                type="text"
                placeholder="Search symbol..."
                value={filters.symbol}
                onChange={(e) => handleFilterChange('symbol', e.target.value)}
                className="input-base pl-10"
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
              <Button variant="outline" size="sm" onClick={() => fetchData(filters)}>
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
                items={filteredData}
                columns={columns}
                rowHeight={48}
                height={VIRTUALIZED_TABLE_HEIGHT}
                overscan={5}
                stickyHeader
                getRowKey={(item) => item.symbol}
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table className="table-base">
                <TableHeader>
                  <TableRow>
                    <TableHeaderCell className="px-lg py-md">Symbol</TableHeaderCell>
                    <TableHeaderCell className="px-lg py-md text-right">LTP</TableHeaderCell>
                    <TableHeaderCell className="px-lg py-md text-right">Change %</TableHeaderCell>
                    <TableHeaderCell className="px-lg py-md text-right">Volume</TableHeaderCell>
                    <TableHeaderCell className="px-lg py-md text-center">Signal</TableHeaderCell>
                    <TableHeaderCell className="px-lg py-md hidden md:table-cell">Sector</TableHeaderCell>
                  </TableRow>
                </TableHeader>
                <tbody>
                  {filteredData.map((stock) => (
                    <TableRow key={stock.symbol} hover>
                      <TableCell className="font-semibold text-foreground px-lg py-md">{stock.symbol}</TableCell>
                      <TableCell className="font-mono text-foreground text-right px-lg py-md">₹{stock.ltp.toFixed(2)}</TableCell>
                      <TableCell className={cn('font-mono font-semibold text-right px-lg py-md', stock.changePercent >= 0 ? 'text-bullish' : 'text-bearish')}>
                        {stock.changePercent >= 0 ? '+' : ''}{stock.changePercent.toFixed(2)}%
                      </TableCell>
                      <TableCell className="font-mono text-muted-foreground text-right px-lg py-md">{formatVolume(stock.volume)}</TableCell>
                      <TableCell className="px-lg py-md text-center">
                        <Badge variant={getSignalVariant(stock.signal)} size="sm" dot>
                          {stock.signal}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-sm text-muted-foreground px-lg py-md hidden md:table-cell">{stock.sector}</TableCell>
                    </TableRow>
                  ))}
                </tbody>
              </Table>
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

export default Screener;