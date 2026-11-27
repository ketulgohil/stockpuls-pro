'use client';

import { useState, useCallback, useEffect } from 'react';
import { ArrowLeftRight, Loader2, Search, Plus, Trash2, RefreshCw, TrendingUp, TrendingDown, BarChart2 } from 'lucide-react';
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
  sparklineData: number[];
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

const MOCK_STOCK_DATA: Record<string, Omit<StockData, 'symbol' | 'name' | 'exchange' | 'sector' | 'sparklineData'>> = {
  RELIANCE: { price: 2980.40, change: 62.75, changePercent: 2.15, peRatio: 28.5, marketCap: 20_15_00_00_00_000, high52w: 3024.90, low52w: 2221.00, dividendYield: 0.32 },
  TCS: { price: 4120.10, change: 74.85, changePercent: 1.85, peRatio: 29.8, marketCap: 14_90_00_00_00_000, high52w: 4259.00, low52w: 3056.00, dividendYield: 1.18 },
  HDFCBANK: { price: 1742.60, change: 16.45, changePercent: 0.95, peRatio: 18.2, marketCap: 9_75_00_00_00_000, high52w: 1794.00, low52w: 1363.55, dividendYield: 1.05 },
  ICICIBANK: { price: 1245.80, change: 38.60, changePercent: 3.20, peRatio: 15.8, marketCap: 8_65_00_00_00_000, high52w: 1265.00, low52w: 898.00, dividendYield: 0.72 },
  INFY: { price: 1845.00, change: -13.90, changePercent: -0.75, peRatio: 26.4, marketCap: 7_65_00_00_00_000, high52w: 1928.00, low52w: 1355.00, dividendYield: 2.15 },
  HINDUNILVR: { price: 2580.30, change: -37.80, changePercent: -1.45, peRatio: 58.2, marketCap: 6_05_00_00_00_000, high52w: 2768.00, low52w: 2172.00, dividendYield: 1.55 },
  ITC: { price: 468.20, change: 0.55, changePercent: 0.12, peRatio: 24.8, marketCap: 5_80_00_00_00_000, high52w: 499.00, low52w: 402.00, dividendYield: 2.85 },
  SBIN: { price: 785.50, change: 21.40, changePercent: 2.80, peRatio: 9.8, marketCap: 7_00_00_00_00_000, high52w: 825.00, low52w: 543.00, dividendYield: 1.45 },
  BHARTIARTL: { price: 1180.75, change: 28.15, changePercent: 2.45, peRatio: 62.5, marketCap: 6_65_00_00_00_000, high52w: 1245.00, low52w: 855.00, dividendYield: 0.45 },
  KOTAKBANK: { price: 1945.30, change: -5.85, changePercent: -0.30, peRatio: 17.5, marketCap: 3_85_00_00_00_000, high52w: 2063.00, low52w: 1680.00, dividendYield: 0.58 },
  LT: { price: 3420.50, change: 42.30, changePercent: 1.25, peRatio: 32.4, marketCap: 4_75_00_00_00_000, high52w: 3655.00, low52w: 2480.00, dividendYield: 0.85 },
  AXISBANK: { price: 1180.20, change: 18.75, changePercent: 1.61, peRatio: 13.2, marketCap: 3_65_00_00_00_000, high52w: 1240.00, low52w: 925.00, dividendYield: 0.65 },
  BAJFINANCE: { price: 7850.60, change: 125.40, changePercent: 1.62, peRatio: 28.5, marketCap: 4_85_00_00_00_000, high52w: 8490.00, low52w: 6180.00, dividendYield: 0.28 },
  ASIANPAINT: { price: 3120.80, change: -18.90, changePercent: -0.60, peRatio: 72.4, marketCap: 3_00_00_00_00_000, high52w: 3590.00, low52w: 2760.00, dividendYield: 0.95 },
  MARUTI: { price: 12850.00, change: 156.70, changePercent: 1.23, peRatio: 28.8, marketCap: 3_88_00_00_00_000, high52w: 13650.00, low52w: 9850.00, dividendYield: 0.78 },
  SUNPHARMA: { price: 1485.30, change: 41.20, changePercent: 2.85, peRatio: 32.8, marketCap: 3_55_00_00_00_000, high52w: 1520.00, low52w: 1080.00, dividendYield: 0.68 },
  TITAN: { price: 3680.00, change: 58.40, changePercent: 1.61, peRatio: 82.5, marketCap: 3_27_00_00_00_000, high52w: 3850.00, low52w: 3080.00, dividendYield: 0.32 },
  ULTRACEMCO: { price: 11850.00, change: 105.60, changePercent: 0.90, peRatio: 42.8, marketCap: 3_42_00_00_00_000, high52w: 12550.00, low52w: 8950.00, dividendYield: 0.48 },
  NESTLEIND: { price: 2680.00, change: -12.40, changePercent: -0.46, peRatio: 85.2, marketCap: 2_58_00_00_00_000, high52w: 2850.00, low52w: 2180.00, dividendYield: 1.12 },
  POWERGRID: { price: 318.50, change: 4.20, changePercent: 1.34, peRatio: 18.5, marketCap: 2_95_00_00_00_000, high52w: 345.00, low52w: 215.00, dividendYield: 3.25 },
  NTPC: { price: 358.70, change: -2.10, changePercent: -0.58, peRatio: 14.8, marketCap: 3_48_00_00_00_000, high52w: 415.00, low52w: 225.00, dividendYield: 4.15 },
  ONGC: { price: 285.00, change: 5.80, changePercent: 2.08, peRatio: 8.2, marketCap: 3_59_00_00_00_000, high52w: 345.00, low52w: 185.00, dividendYield: 4.85 },
  COALINDIA: { price: 485.00, change: 8.90, changePercent: 1.87, peRatio: 7.5, marketCap: 2_98_00_00_00_000, high52w: 540.00, low52w: 320.00, dividendYield: 5.25 },
  TATASTEEL: { price: 168.50, change: 3.20, changePercent: 1.94, peRatio: 12.8, marketCap: 2_08_00_00_00_000, high52w: 185.00, low52w: 120.00, dividendYield: 2.85 },
  JSWSTEEL: { price: 945.00, change: -5.60, changePercent: -0.59, peRatio: 14.2, marketCap: 2_30_00_00_00_000, high52w: 1050.00, low52w: 720.00, dividendYield: 1.45 },
  HINDALCO: { price: 645.00, change: 12.80, changePercent: 2.02, peRatio: 11.8, marketCap: 1_45_00_00_00_000, high52w: 720.00, low52w: 450.00, dividendYield: 1.25 },
  INDUSINDBK: { price: 1485.00, change: 32.50, changePercent: 2.24, peRatio: 14.8, marketCap: 1_15_00_00_00_000, high52w: 1650.00, low52w: 1150.00, dividendYield: 0.65 },
  BAJAJFINSV: { price: 1680.00, change: 25.00, changePercent: 1.51, peRatio: 22.5, marketCap: 2_68_00_00_00_000, high52w: 1850.00, low52w: 1350.00, dividendYield: 0.35 },
  DRREDDY: { price: 6250.00, change: 85.00, changePercent: 1.38, peRatio: 28.5, marketCap: 1_04_00_00_00_000, high52w: 6850.00, low52w: 4850.00, dividendYield: 0.48 },
  CIPLA: { price: 1485.00, change: -8.00, changePercent: -0.54, peRatio: 26.8, marketCap: 1_20_00_00_00_000, high52w: 1620.00, low52w: 1150.00, dividendYield: 0.72 },
};

const generateSparklineData = (basePrice: number, changePercent: number, points: number = 30): number[] => {
  const data: number[] = [];
  let price = basePrice * (1 - changePercent / 100);
  const volatility = Math.abs(changePercent) / 100 * 0.5 + 0.01;

  for (let i = 0; i < points; i++) {
    const drift = (changePercent / 100) / points;
    const randomWalk = (Math.random() - 0.5) * 2 * volatility;
    price = price * (1 + drift + randomWalk);
    data.push(Math.round(price * 100) / 100);
  }
  return data;
};

const formatMarketCap = (cap: number): string => {
  if (cap >= 1_00_00_00_00_000) return `₹${(cap / 1_00_00_00_00_000).toFixed(1)}L Cr`;
  if (cap >= 1_00_00_00_000) return `₹${(cap / 1_00_00_00_000).toFixed(1)}K Cr`;
  return `₹${(cap / 1_00_00_000).toFixed(0)} Cr`;
};

export function Compare() {
  const [selectedStocks, setSelectedStocks] = useState<Array<{ symbol: string; exchange: 'NSE' | 'BSE' }>>([
    { symbol: 'RELIANCE', exchange: 'NSE' },
    { symbol: 'TCS', exchange: 'NSE' },
  ]);
  const [stockData, setStockData] = useState<Record<string, StockData>>({});
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async (symbols: string[]) => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise(resolve => setTimeout(resolve, 400));
      const data: Record<string, StockData> = {};
      for (const symbol of symbols) {
        const baseInfo = AVAILABLE_STOCKS.find(s => s.symbol === symbol);
        const mockData = MOCK_STOCK_DATA[symbol] || MOCK_STOCK_DATA.RELIANCE;
        data[symbol] = {
          symbol,
          name: baseInfo?.name || symbol,
          exchange: baseInfo?.exchange || 'NSE',
          sector: baseInfo?.sector || 'Unknown',
          ...mockData,
          sparklineData: generateSparklineData(mockData.price, mockData.changePercent),
        };
      }
      setStockData(data);
      setLastUpdated(new Date());
    } catch {
      setError('Failed to load comparison data. Please try again.');
      setStockData({});
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    const symbols = selectedStocks.map(s => s.symbol);
    if (symbols.length > 0) {
      fetchData(symbols);
    }
  }, [selectedStocks, fetchData]);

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

  const comparisonRows = selectedStocks.map(({ symbol }) => stockData[symbol]).filter(Boolean) as StockData[];

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <ArrowLeftRight className="h-6 w-6 text-primary" aria-hidden="true" />
            Stock Comparison
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Side-by-side fundamental & technical comparison with mini sparklines
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={() => fetchData(selectedStocks.map(s => s.symbol))} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })}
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
          <div className="flex flex-wrap gap-sm mb-md">
            {selectedStocks.map(({ symbol, exchange }) => (
              <div key={symbol} className="flex items-center gap-sm bg-muted/50 rounded-lg px-3 py-2 border border-border/50">
                <span className="font-semibold font-mono text-sm">{symbol}</span>
                <Badge variant="default" size="sm" className="text-[10px]">{exchange}</Badge>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => removeStock(symbol)}
                  disabled={selectedStocks.length <= 2}
                  aria-label={`Remove ${symbol} from comparison`}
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
        </CardBody>
      </Card>

      {error && (
        <Card className="card-dashboard border-destructive/30">
          <CardBody className="p-lg flex items-center gap-md">
            <svg className="h-5 w-5 text-destructive flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
            <p className="text-sm text-destructive">{error}</p>
            <Button variant="ghost" size="sm" onClick={() => fetchData(selectedStocks.map(s => s.symbol))} className="ml-auto">Retry</Button>
          </CardBody>
        </Card>
      )}

      {/* Comparison Table */}
      {!error && comparisonRows.length > 0 && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <BarChart2 className="h-4 w-4 text-primary" />
              Comparison Matrix ({comparisonRows.length} stocks)
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full" role="table">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Stock</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Price</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Change</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Trend (30d)</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">P/E Ratio</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Market Cap</th>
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
                          <span className="font-semibold font-mono text-foreground">{stock.symbol}</span>
                          <Badge variant="default" size="sm" className="text-[10px]">{stock.exchange}</Badge>
                        </div>
                        <p className="text-xs text-muted-foreground truncate max-w-[150px]">{stock.name}</p>
                      </td>
                      <td className="px-4 py-3 text-center font-mono text-lg font-semibold text-foreground">
                        ₹{stock.price.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                      </td>
                      <td className="px-4 py-3 text-center">
                        <div className={cn('font-mono font-semibold', stock.changePercent >= 0 ? 'text-bullish' : 'text-destructive')}>
                          {stock.changePercent >= 0 ? '+' : ''}{stock.changePercent.toFixed(2)}%
                        </div>
                        <div className={cn('font-mono text-xs', stock.change >= 0 ? 'text-bullish' : 'text-destructive')}>
                          {stock.change >= 0 ? '+' : ''}₹{stock.change.toFixed(2)}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <SparklineChart data={stock.sparklineData} color={stock.changePercent >= 0 ? 'var(--color-bullish)' : 'var(--color-destructive)'} />
                      </td>
                      <td className="px-4 py-3 text-center font-mono text-foreground">{stock.peRatio.toFixed(1)}x</td>
                      <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{formatMarketCap(stock.marketCap)}</td>
                      <td className="px-4 py-3 text-center font-mono text-sm text-bullish">₹{stock.high52w.toLocaleString('en-IN')}</td>
                      <td className="px-4 py-3 text-center font-mono text-sm text-destructive">₹{stock.low52w.toLocaleString('en-IN')}</td>
                      <td className="px-4 py-3 text-center font-mono text-foreground">{stock.dividendYield.toFixed(2)}%</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="default" size="sm" className="text-[10px]">{stock.sector}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
      )}

      {/* Key Metrics Cards */}
      {!error && comparisonRows.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-md">
          <MetricCard
            title="Best Performer"
            value={comparisonRows.reduce((best, s) => s.changePercent > best.changePercent ? s : best).symbol}
            subtitle={`${comparisonRows.reduce((best, s) => s.changePercent > best.changePercent ? s : best).changePercent.toFixed(2)}%`}
            icon={TrendingUp}
            color="text-bullish"
          />
          <MetricCard
            title="Worst Performer"
            value={comparisonRows.reduce((worst, s) => s.changePercent < worst.changePercent ? s : worst).symbol}
            subtitle={`${comparisonRows.reduce((worst, s) => s.changePercent < worst.changePercent ? s : worst).changePercent.toFixed(2)}%`}
            icon={TrendingDown}
            color="text-destructive"
          />
          <MetricCard
            title="Highest P/E"
            value={comparisonRows.reduce((high, s) => s.peRatio > high.peRatio ? s : high).symbol}
            subtitle={`${comparisonRows.reduce((high, s) => s.peRatio > high.peRatio ? s : high).peRatio.toFixed(1)}x`}
            icon={BarChart2}
            color="text-warning"
          />
          <MetricCard
            title="Largest Market Cap"
            value={comparisonRows.reduce((large, s) => s.marketCap > large.marketCap ? s : large).symbol}
            subtitle={formatMarketCap(comparisonRows.reduce((large, s) => s.marketCap > large.marketCap ? s : large).marketCap)}
            icon={BarChart2}
            color="text-info"
          />
        </div>
      )}

      {/* Empty State */}
      {!error && comparisonRows.length === 0 && !isLoading && (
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
            <div className="flex items-center justify-center">
              <Loader2 className="h-8 w-8 animate-spin text-primary" />
            </div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

function SparklineChart({ data, color }: { data: number[]; color: string }) {
  if (!data || data.length === 0) return <span className="text-muted-foreground">—</span>;

  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = max - min || 1;

  return (
    <div className="relative w-24 h-12" aria-label="Price trend sparkline">
      <svg viewBox="0 0 96 48" className="w-full h-full" preserveAspectRatio="none">
        <polyline
          fill="none"
          stroke={color}
          strokeWidth="1.5"
          points={data.map((value, i) => {
            const x = (i / (data.length - 1)) * 96;
            const y = 48 - ((value - min) / range) * 44;
            return `${x},${y}`;
          }).join(' ')}
        />
      </svg>
    </div>
  );
}

function MetricCard({ title, value, subtitle, icon: Icon, color }: {
  title: string;
  value: string;
  subtitle: string;
  icon: typeof TrendingUp;
  color: string;
}) {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg text-center">
        <div className="flex items-center justify-center gap-sm mb-sm">
          <Icon className={cn('h-5 w-5', color)} aria-hidden="true" />
          <span className="text-xs text-muted-foreground uppercase tracking-wide">{title}</span>
        </div>
        <div className="font-bold font-mono text-lg text-foreground">{value}</div>
        <div className={cn('font-mono text-sm mt-xs', color)}>{subtitle}</div>
      </CardBody>
    </Card>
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
    <div className="relative">
      <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
      <Input
        type="text"
        placeholder="Add symbol..."
        value={inputValue}
        onChange={e => setInputValue(e.target.value.toUpperCase())}
        onKeyDown={handleKeyDown}
        className="pl-10 h-9 w-40"
        maxLength={10}
      />
    </div>
  );
}

export default Compare;