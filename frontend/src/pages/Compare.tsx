import { formatStockSymbol } from '@/lib/stockSymbol';
import { comparisonTrend } from '@/features/research/comparisonTrend';
import { useQueries, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ResearchSortHeader, ResearchTableRegion, useResearchSort } from '@/features/research/researchTable';
import { formatResearchMarketCap, formatResearchPriceChange } from '@/features/research/format';
import '@/features/research/research.css';
import { api } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useState, useCallback } from 'react';
import { ArrowLeftRight, Loader2, Search, Plus, Trash2, RefreshCw, BarChart2 } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';

interface StockData {
  symbol: string;
  name: string;
  exchange: 'NSE' | 'BSE';
  price: number;
  change: number;
  changePercent: number;
  peRatio: number;
  marketCap: number;
  high52w: number;
  low52w: number;
  dividendYield: number;
  sector: string;
  history: { date: string; close: number }[];
}

const AVAILABLE_STOCKS = [
  { symbol: 'RELIANCE', name: 'Reliance Industries Ltd', exchange: 'NSE' as const, sector: 'Energy' },
  { symbol: 'TCS', name: 'Tata Consultancy Services Ltd', exchange: 'NSE' as const, sector: 'IT' },
  { symbol: 'HDFCBANK', name: 'HDFC Bank Ltd', exchange: 'NSE' as const, sector: 'Banking' },
  { symbol: 'ICICIBANK', name: 'ICICI Bank Ltd', exchange: 'NSE' as const, sector: 'Banking' },
  { symbol: 'INFY', name: 'Infosys Ltd', exchange: 'NSE' as const, sector: 'IT' },
  { symbol: 'HINDUNILVR', name: 'Hindustan Unilever Ltd', exchange: 'NSE' as const, sector: 'FMCG' },
  { symbol: 'ITC', name: 'ITC Ltd', exchange: 'NSE' as const, sector: 'FMCG' },
  { symbol: 'SBIN', name: 'State Bank of India', exchange: 'NSE' as const, sector: 'Banking' },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel Ltd', exchange: 'NSE' as const, sector: 'Telecom' },
  { symbol: 'KOTAKBANK', name: 'Kotak Mahindra Bank Ltd', exchange: 'NSE' as const, sector: 'Banking' },
  { symbol: 'LT', name: 'Larsen & Toubro Ltd', exchange: 'NSE' as const, sector: 'Capital Goods' },
  { symbol: 'AXISBANK', name: 'Axis Bank Ltd', exchange: 'NSE' as const, sector: 'Banking' },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance Ltd', exchange: 'NSE' as const, sector: 'Financial Services' },
  { symbol: 'ASIANPAINT', name: 'Asian Paints Ltd', exchange: 'NSE' as const, sector: 'Consumer Durables' },
  { symbol: 'MARUTI', name: 'Maruti Suzuki India Ltd', exchange: 'NSE' as const, sector: 'Auto' },
  { symbol: 'SUNPHARMA', name: 'Sun Pharmaceutical Industries Ltd', exchange: 'NSE' as const, sector: 'Pharma' },
  { symbol: 'TITAN', name: 'Titan Company Ltd', exchange: 'NSE' as const, sector: 'Consumer Durables' },
  { symbol: 'ULTRACEMCO', name: 'UltraTech Cement Ltd', exchange: 'NSE' as const, sector: 'Cement' },
  { symbol: 'NESTLEIND', name: 'Nestle India Ltd', exchange: 'NSE' as const, sector: 'FMCG' },
  { symbol: 'POWERGRID', name: 'Power Grid Corporation of India Ltd', exchange: 'NSE' as const, sector: 'Power' },
  { symbol: 'NTPC', name: 'NTPC Ltd', exchange: 'NSE' as const, sector: 'Power' },
  { symbol: 'ONGC', name: 'Oil & Natural Gas Corporation Ltd', exchange: 'NSE' as const, sector: 'Energy' },
  { symbol: 'COALINDIA', name: 'Coal India Ltd', exchange: 'NSE' as const, sector: 'Metals & Mining' },
  { symbol: 'TATASTEEL', name: 'Tata Steel Ltd', exchange: 'NSE' as const, sector: 'Metals & Mining' },
  { symbol: 'JSWSTEEL', name: 'JSW Steel Ltd', exchange: 'NSE' as const, sector: 'Metals & Mining' },
  { symbol: 'HINDALCO', name: 'Hindalco Industries Ltd', exchange: 'NSE' as const, sector: 'Metals & Mining' },
  { symbol: 'INDUSINDBK', name: 'IndusInd Bank Ltd', exchange: 'NSE' as const, sector: 'Banking' },
  { symbol: 'BAJAJFINSV', name: 'Bajaj Finserv Ltd', exchange: 'NSE' as const, sector: 'Financial Services' },
  { symbol: 'DRREDDY', name: 'Dr. Reddy\'s Laboratories Ltd', exchange: 'NSE' as const, sector: 'Pharma' },
  { symbol: 'CIPLA', name: 'Cipla Ltd', exchange: 'NSE' as const, sector: 'Pharma' },
];

const comparisonDate = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata' });
const TREND_COLORS = ['primary', 'info', 'warning', 'bullish', 'bearish'];

export function Compare() {
  const [selectedStocks, setSelectedStocks] = useState<Array<{ symbol: string; exchange: 'NSE' | 'BSE' }>>([
    { symbol: 'RELIANCE', exchange: 'NSE' },
    { symbol: 'TCS', exchange: 'NSE' },
  ]);
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{
      stocks: Array<{ symbol: string; video_watch: boolean }>;
    }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
  });
  const quickPicks = (eligible.data?.stocks ?? [])
    .filter(item => !selectedStocks.some(s => s.symbol === item.symbol))
    .slice(0, 6);
  const stockQueries = useQueries({
    queries: selectedStocks.map(({ symbol, exchange }) => ({
      queryKey: ['research-comparison', symbol, exchange],
      staleTime: 60_000,
      queryFn: async ({ signal }): Promise<StockData> => {
        const base = AVAILABLE_STOCKS.find(item => item.symbol === symbol);
        const path = `/stocks/${encodeURIComponent(symbol)}`;
        const end = new Date();
        const start = new Date(end.getTime() - 45 * 86400000);
        const [detailsResult, historyResult] = await Promise.allSettled([
          api.get<{ pe?: number; marketCap?: number; fiftyTwoWeekHigh?: number; fiftyTwoWeekLow?: number; dividendYield?: number; sector?: string }>(path, { signal }),
          api.get<{ candles: { time: string; close: number }[] }>(`${path}/history`, {
            signal, params: { resolution: '1d', from: start.toISOString(), to: end.toISOString(), limit: 30 },
          }),
        ]);
        const details = detailsResult.status === 'fulfilled' ? detailsResult.value : undefined;
        const history = historyResult.status === 'fulfilled' ? historyResult.value : undefined;
        return {
          symbol, name: base?.name ?? symbol, exchange, sector: details?.sector ?? base?.sector ?? '—',
          price: NaN, change: NaN, changePercent: NaN,
          peRatio: details?.pe ?? NaN, marketCap: details?.marketCap ?? NaN,
          high52w: details?.fiftyTwoWeekHigh ?? NaN, low52w: details?.fiftyTwoWeekLow ?? NaN,
          dividendYield: details?.dividendYield ?? NaN,
          history: (history?.candles ?? []).flatMap(candle => {
            const date = Date.parse(candle.time);
            if (!Number.isFinite(date) || !Number.isFinite(candle.close) || candle.close <= 0) return [];
            return [{ date: comparisonDate.format(date), close: candle.close }];
          }),
        };
      },
    })),
  });
  const isLoading = stockQueries.some(query => query.isPending);
  const isRefreshing = stockQueries.some(query => query.isFetching);

  const addStock = useCallback((symbol: string, exchange: 'NSE' | 'BSE' = 'NSE') => {
    setSelectedStocks(prev => {
      if (prev.length >= 5) return prev;
      if (prev.some(s => s.symbol === symbol)) return prev;
      return [...prev, { symbol, exchange }];
    });
  }, []);

  const removeStock = useCallback((symbol: string) => {
    setSelectedStocks(prev => prev.filter(s => s.symbol !== symbol));
  }, []);

  const handleSearchAdd = useCallback((symbol: string) => {
    const upperSymbol = symbol.toUpperCase();
    const exists = AVAILABLE_STOCKS.some(s => s.symbol === upperSymbol);
    if (exists) {
      addStock(upperSymbol);
    }
  }, [addStock]);

  const quotes = useLiveQuotes(selectedStocks.map(({ symbol }) => symbol));
  const rows = stockQueries.flatMap(({ data: stock }) => {
    if (!stock) return [];
    const quote = quotes.data?.[stock.symbol];
    return [{ ...stock, price: quote?.price ?? NaN, change: quote?.change ?? NaN, changePercent: quote?.changePercent ?? NaN }];
  });
  const sorting = useResearchSort<'symbol' | 'price' | 'changePercent' | 'peRatio' | 'marketCap'>('symbol');
  const comparisonRows = sorting.order(rows, (stock, key) => stock[key]);
  const trend = comparisonTrend(rows);
  const refresh = () => {
    stockQueries.forEach(query => { void query.refetch(); });
    void quotes.refetch();
  };
  const missingTrend = rows.filter(stock => !trend.symbols.includes(stock.symbol)).map(stock => stock.symbol);
  const error = quotes.isError ? 'Live quotes unavailable. Existing research data is shown below.' : null;

  return (
    <div className="research-workspace space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <ArrowLeftRight className="h-6 w-6 text-primary" aria-hidden="true" />
            Stock Comparison
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Compare live quotes, fundamentals, and indexed daily closes.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={refresh} disabled={isRefreshing || quotes.isFetching}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Quotes received: {quotes.dataUpdatedAt ? new Date(quotes.dataUpdatedAt).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false }) + ' IST' : '—'}
          </span>
        </div>
      </div>

      {/* Stock Selector */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Plus className="h-4 w-4" />
            Add Stocks to Compare (Max 5)
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            {selectedStocks.map(({ symbol, exchange }) => (
              <div key={symbol} className="flex h-11 max-w-full items-center gap-2 rounded-md border border-border/50 bg-muted/50 pl-3 pr-1">
                <Link to={`/chart?symbol=${encodeURIComponent(formatStockSymbol(symbol))}`} className="font-semibold font-mono text-sm hover:text-primary transition-colors">
                  {formatStockSymbol(symbol)}
                </Link>
                <Badge variant="default" size="sm" className="text-[10px]">{exchange}</Badge>
                <Button
                  variant="ghost"
                  size="icon"
                  className="shrink-0"
                  onClick={() => removeStock(symbol)}
                  disabled={selectedStocks.length <= 2}
                  aria-label={`Remove ${formatStockSymbol(symbol)} from comparison`}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </div>
            ))}
            {selectedStocks.length < 5 && (
              <AddStockInput onAdd={handleSearchAdd} />
            )}
          </div>
          <p className="text-xs text-muted-foreground">
            {selectedStocks.length}/5 stocks selected. Type a symbol (e.g., RELIANCE, TCS) and press Enter to add.
          </p>
          {selectedStocks.length < 5 && quickPicks.length > 0 && (
            <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted-foreground mr-1">Quick add:</span>
              {quickPicks.map(item => (
                <button
                  key={item.symbol}
                  type="button"
                  onClick={() => addStock(item.symbol, 'NSE')}
                  className="rounded-full bg-muted px-2.5 py-0.5 text-xs font-mono font-medium text-foreground hover:bg-primary/15 hover:text-primary transition-colors"
                >
                  + {item.video_watch ? '★ ' : ''}{item.symbol}
                </button>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      {error && (
        <Card className="card-dashboard border-destructive/30">
          <CardBody className="p-lg flex items-center gap-md">
            <svg className="h-5 w-5 text-destructive flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
            <p className="text-sm text-destructive" role="status">{error}</p>
            <Button variant="ghost" size="sm" onClick={refresh} className="ml-auto">Retry</Button>
          </CardBody>
        </Card>
      )}

      {/* Comparison Table */}
      {comparisonRows.length > 0 && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <BarChart2 className="h-4 w-4 text-primary" />
              Comparison Matrix ({comparisonRows.length} stocks)
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <section aria-label="Indexed price comparison" className="px-4 pb-4">
              <h3 className="text-sm font-semibold">Daily close index</h3>
              <p className="mb-2 text-xs text-muted-foreground">100 on the first trading date shared by the plotted stocks. Gaps indicate unavailable closes.</p>
              {trend.rows.length > 1 ? <div className="h-56 min-w-0">
                <ResponsiveContainer width="100%" height="100%"><LineChart data={trend.rows} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                  <CartesianGrid stroke="var(--color-chart-grid)" vertical={false} />
                  <XAxis dataKey="date" minTickGap={28} tickFormatter={(date: string) => date.slice(5)} tick={{ fill: 'var(--color-chart-text-muted)', fontSize: 11 }} />
                  <YAxis domain={['auto', 'auto']} width={38} tick={{ fill: 'var(--color-chart-text-muted)', fontSize: 11 }} />
                  <Tooltip
                    formatter={(value: number) => value.toFixed(2)}
                    contentStyle={{ background: 'var(--color-card)', borderColor: 'var(--color-border)', color: 'var(--color-foreground)', borderRadius: 8 }}
                    labelStyle={{ color: 'var(--color-muted-foreground)' }}
                    itemStyle={{ color: 'var(--color-foreground)' }}
                  />
                  <Legend />
                  {trend.symbols.map((symbol, index) => <Line key={symbol} dataKey={symbol} name={formatStockSymbol(symbol)} stroke={`var(--color-${TREND_COLORS[index]})`} strokeWidth={2} strokeDasharray={index ? `${index + 2} 3` : undefined} dot={false} isAnimationActive={false} />)}
                </LineChart></ResponsiveContainer>
              </div> : <p className="text-sm text-muted-foreground">Comparable history is unavailable.</p>}
              {trend.rows.length > 1 && missingTrend.length > 0 && <p className="mt-2 text-xs text-muted-foreground">
                History unavailable for {missingTrend.map(formatStockSymbol).join(', ')}.
              </p>}
            </section>
            <ResearchTableRegion label="Comparison metrics, scroll horizontally for more columns">
              <table className="w-full text-sm" aria-label="Comparison metrics">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <ResearchSortHeader direction={sorting.key === 'symbol' ? sorting.direction : undefined} onSort={() => sorting.select('symbol')}>Stock</ResearchSortHeader>
                    <ResearchSortHeader numeric direction={sorting.key === 'price' ? sorting.direction : undefined} onSort={() => sorting.select('price', 'desc')}>Last price</ResearchSortHeader>
                    <ResearchSortHeader numeric direction={sorting.key === 'changePercent' ? sorting.direction : undefined} onSort={() => sorting.select('changePercent', 'desc')}>Change</ResearchSortHeader>
                    <ResearchSortHeader numeric direction={sorting.key === 'peRatio' ? sorting.direction : undefined} onSort={() => sorting.select('peRatio', 'desc')}>P/E Ratio</ResearchSortHeader>
                    <ResearchSortHeader numeric direction={sorting.key === 'marketCap' ? sorting.direction : undefined} onSort={() => sorting.select('marketCap', 'desc')}>Market Cap</ResearchSortHeader>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">52W High</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">52W Low</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Div Yield</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Sector</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {comparisonRows.map((stock, rowIndex) => (
                    <tr key={stock.symbol} className={cn('hover:bg-muted/30 transition-colors', rowIndex % 2 === 0 && 'bg-muted/20')}>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-sm">
                          <span className="font-semibold font-mono text-foreground">{formatStockSymbol(stock.symbol)}</span>
                          <Badge variant="default" size="sm" className="text-[10px]">{stock.exchange}</Badge>
                        </div>
                        <p className="text-xs text-muted-foreground truncate max-w-[150px]">{formatStockSymbol(stock.name)}</p>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-lg font-semibold text-foreground">
                        {formatQuotePrice(stock.price)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className={cn('font-mono font-semibold', !Number.isFinite(stock.changePercent) || stock.changePercent === 0 ? 'text-muted-foreground' : stock.changePercent > 0 ? 'text-bullish' : 'text-destructive')}>
                          {formatQuoteChange(stock.changePercent)}
                        </div>
                        <div className={cn('font-mono text-xs', !Number.isFinite(stock.change) || stock.change === 0 ? 'text-muted-foreground' : stock.change > 0 ? 'text-bullish' : 'text-destructive')}>
                          {formatResearchPriceChange(stock.change)}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-foreground">{Number.isFinite(stock.peRatio) ? stock.peRatio.toFixed(1) + 'x' : '—'}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatResearchMarketCap(stock.marketCap)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatQuotePrice(stock.high52w)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatQuotePrice(stock.low52w)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-foreground">{Number.isFinite(stock.dividendYield) ? `${stock.dividendYield.toFixed(2)}%` : '—'}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="default" size="sm" className="text-[10px]">{stock.sector}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ResearchTableRegion>
          </CardBody>
        </Card>
      )}

      {/* Empty State */}
      {!error && comparisonRows.length === 0 && !isLoading && !quotes.isPending && (
        <Card className="card-dashboard">
          <CardBody className="p-lg flex flex-col items-center justify-center py-16 text-center">
            <ArrowLeftRight className="h-16 w-16 text-muted-foreground/30 mb-md" aria-hidden="true" />
            <h3 className="text-lg font-semibold text-foreground mb-sm">Add Stocks to Compare</h3>
            <p className="text-muted-foreground text-sm max-w-md">
              Select up to 5 stocks to see side-by-side comparison of prices, fundamentals, and technical trends.
            </p>
          </CardBody>
        </Card>
      )}

      {/* Loading State */}
      {isLoading && (
        <Card className="card-dashboard">
          <CardBody className="p-lg">
            <div className="flex items-center justify-center gap-2 text-sm text-muted-foreground" role="status">
              Loading comparison…
              <Loader2 className="h-8 w-8 animate-spin text-primary" />
            </div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

function AddStockInput({ onAdd }: { onAdd: (symbol: string) => void }) {
  const [inputValue, setInputValue] = useState('');

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && inputValue.trim()) {
      onAdd(inputValue.trim().toUpperCase());
      setInputValue('');
    }
  };

  return (
    <div className="relative w-44 max-w-full">
      <span className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-muted-foreground" aria-hidden="true">
        <Search className="h-4 w-4" />
      </span>
      <Input
        type="text"
        aria-label="Add comparison symbol"
        placeholder="Add symbol..."
        value={inputValue}
        onChange={e => setInputValue(e.target.value.toUpperCase())}
        onKeyDown={handleKeyDown}
        className="h-11 pl-9"
        maxLength={10}
      />
    </div>
  );
}

export default Compare;