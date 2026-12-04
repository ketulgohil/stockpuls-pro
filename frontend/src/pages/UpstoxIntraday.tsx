import { formatStockSymbol } from '@/lib/stockSymbol';
import '@/features/trading/trading.css';
import { TradeModeBadge, PositionStateBadge } from '@/features/trading/tradeLabels';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useParams, useNavigate } from 'react-router-dom';
import { Flame, Crosshair, Radio, BarChart, History, Zap, TrendingUp, TrendingDown, Activity, RefreshCw } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Select } from '@/components/ui/select';
import { cn, formatCompactCurrency, formatPercent } from '@/components/ui/cn';
import { useAppStore } from '@/stores/useAppStore';

const SUB_TABS = [
  { id: 'scanner', label: 'Scanner Matrix', icon: Flame },
  { id: 'orb', label: 'ORB Tracker (15m/30m)', icon: Crosshair },
  { id: 'signals', label: 'Confluence Signals', icon: Radio },
  { id: 'paper', label: 'Intraday Paper Desk', icon: BarChart },
  { id: 'backtest', label: 'Strategy Backtest', icon: History },
];

interface ScannerStock {
  symbol: string;
  name: string;
  avgVolume: string;
  volRatio: number;
  rsi: number;
  supertrend: 'BULLISH' | 'BEARISH' | 'NEUTRAL';
  orb15Status: 'ABOVE' | 'BELOW' | 'BREAKOUT' | 'BREAKDOWN';
  orb30Status: 'ABOVE' | 'BELOW' | 'BREAKOUT' | 'BREAKDOWN';
  signal: 'STRONG BUY' | 'BUY' | 'WATCH' | 'SELL' | 'STRONG SELL';
  score: number;
}

interface ORBLevel {
  symbol: string;
  name: string;
  orb15High: number;
  orb15Low: number;
  orb30High: number;
  orb30Low: number;
  distance15High: number;
  distance15Low: number;
  distance30High: number;
  distance30Low: number;
  volume15m: string;
  volume30m: string;
  breakout15m: boolean;
  breakout30m: boolean;
}

interface ConfluenceSignal {
  id: string;
  symbol: string;
  name: string;
  price: number;
  type: 'LONG' | 'SHORT';
  components: string[];
  score: number;
  entry: number;
  sl: number;
  target1: number;
  target2: number;
  target3: number;
  time: string;
  status: 'ACTIVE' | 'TRIGGERED' | 'HIT_T1' | 'HIT_T2' | 'HIT_T3' | 'STOPPED' | 'EXPIRED';
}

interface IntradayPosition {
  symbol: string;
  name: string;
  side: 'LONG' | 'SHORT';
  qty: number;
  entryPrice: number;
  currentPrice: number;
  pnl: number;
  pnlPct: number;
  dayPnl: number;
  unrealizedPnl: number;
  stopLoss: number;
  target: number;
  entryTime: string;
  setup: string;
}

interface BacktestResult {
  strategy: string;
  period: string;
  trades: number;
  winRate: number;
  profitFactor: number;
  totalReturn: number;
  maxDrawdown: number;
  sharpe: number;
  avgWin: number;
  avgLoss: number;
}

const MOCK_SCANNER: ScannerStock[] = [
  { symbol: 'TATAMOTORS', name: 'Tata Motors', avgVolume: '1.4M', volRatio: 3.4, rsi: 68.5, supertrend: 'BULLISH', orb15Status: 'BREAKOUT', orb30Status: 'ABOVE', signal: 'STRONG BUY', score: 94 },
  { symbol: 'RELIANCE', name: 'Reliance Industries', avgVolume: '1.1M', volRatio: 2.9, rsi: 64.2, supertrend: 'BULLISH', orb15Status: 'ABOVE', orb30Status: 'ABOVE', signal: 'BUY', score: 88 },
  { symbol: 'SBIN', name: 'State Bank of India', avgVolume: '1.8M', volRatio: 2.8, rsi: 71.3, supertrend: 'BULLISH', orb15Status: 'BREAKOUT', orb30Status: 'BREAKOUT', signal: 'STRONG BUY', score: 92 },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', avgVolume: '1.2M', volRatio: 2.3, rsi: 61.8, supertrend: 'BULLISH', orb15Status: 'ABOVE', orb30Status: 'ABOVE', signal: 'BUY', score: 82 },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance', avgVolume: '320K', volRatio: 2.8, rsi: 69.1, supertrend: 'BULLISH', orb15Status: 'ABOVE', orb30Status: 'ABOVE', signal: 'BUY', score: 85 },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', avgVolume: '2.1M', volRatio: 2.7, rsi: 58.4, supertrend: 'BULLISH', orb15Status: 'ABOVE', orb30Status: 'ABOVE', signal: 'BUY', score: 79 },
  { symbol: 'INFY', name: 'Infosys', avgVolume: '1.5M', volRatio: 2.1, rsi: 42.1, supertrend: 'BEARISH', orb15Status: 'BELOW', orb30Status: 'BELOW', signal: 'SELL', score: 35 },
  { symbol: 'ITC', name: 'ITC Ltd', avgVolume: '1.9M', volRatio: 1.5, rsi: 55.2, supertrend: 'NEUTRAL', orb15Status: 'ABOVE', orb30Status: 'ABOVE', signal: 'WATCH', score: 55 },
  { symbol: 'LT', name: 'Larsen & Toubro', avgVolume: '480K', volRatio: 2.5, rsi: 66.8, supertrend: 'BULLISH', orb15Status: 'BREAKOUT', orb30Status: 'ABOVE', signal: 'BUY', score: 87 },
  { symbol: 'AXISBANK', name: 'Axis Bank', avgVolume: '1.3M', volRatio: 1.6, rsi: 48.5, supertrend: 'NEUTRAL', orb15Status: 'BELOW', orb30Status: 'BELOW', signal: 'WATCH', score: 48 },
];

const MOCK_ORB: ORBLevel[] = [
  { symbol: 'TATAMOTORS', name: 'Tata Motors', orb15High: 982.50, orb15Low: 965.80, orb30High: 978.20, orb30Low: 962.10, distance15High: 0.29, distance15Low: 2.03, distance30High: 0.74, distance30Low: 2.42, volume15m: '480K', volume30m: '1.2M', breakout15m: true, breakout30m: false },
  { symbol: 'RELIANCE', name: 'Reliance Industries', orb15High: 2975.00, orb15Low: 2945.00, orb30High: 2970.00, orb30Low: 2940.00, distance15High: 0.18, distance15Low: 1.20, distance30High: 0.35, distance30Low: 1.37, volume15m: '320K', volume30m: '890K', breakout15m: true, breakout30m: true },
  { symbol: 'SBIN', name: 'State Bank of India', orb15High: 822.00, orb15Low: 808.50, orb30High: 818.50, orb30Low: 805.00, distance15High: 0.41, distance15Low: 2.09, distance30High: 0.84, distance30Low: 2.53, volume15m: '510K', volume30m: '1.4M', breakout15m: true, breakout30m: true },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', orb15High: 1088.00, orb15Low: 1072.00, orb30High: 1085.00, orb30Low: 1068.00, distance15High: 0.12, distance15Low: 1.61, distance30High: 0.40, distance30Low: 1.99, volume15m: '280K', volume30m: '720K', breakout15m: true, breakout30m: true },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', orb15High: 1740.00, orb15Low: 1725.00, orb30High: 1738.00, orb30Low: 1722.00, distance15High: 0.15, distance15Low: 1.02, distance30High: 0.26, distance30Low: 1.20, volume15m: '560K', volume30m: '1.3M', breakout15m: true, breakout30m: true },
  { symbol: 'LT', name: 'Larsen & Toubro', orb15High: 3450.00, orb15Low: 3405.00, orb30High: 3445.00, orb30Low: 3400.00, distance15High: 0.20, distance15Low: 1.52, distance30High: 0.34, distance30Low: 1.67, volume15m: '120K', volume30m: '310K', breakout15m: true, breakout30m: false },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel', orb15High: 1458.00, orb15Low: 1435.00, orb30High: 1455.00, orb30Low: 1432.00, distance15High: -0.09, distance15Low: 1.51, distance30High: 0.12, distance30Low: 1.72, volume15m: '210K', volume30m: '580K', breakout15m: false, breakout30m: false },
  { symbol: 'MARUTI', name: 'Maruti Suzuki', orb15High: 12450.00, orb15Low: 12320.00, orb30High: 12430.00, orb30Low: 12300.00, distance15High: -0.03, distance15Low: 1.02, distance30High: 0.13, distance30Low: 1.18, volume15m: '85K', volume30m: '210K', breakout15m: false, breakout30m: false },
];

const MOCK_CONFLUENCE: ConfluenceSignal[] = [
  { id: 'CS-001', symbol: 'TATAMOTORS', name: 'Tata Motors', price: 985.40, type: 'LONG', components: ['ORB 15m Breakout', 'Supertrend Bullish', 'RSI > 60', 'Volume 3.4x Avg'], score: 94, entry: 985.40, sl: 955.00, target1: 1015.00, target2: 1045.00, target3: 1075.00, time: '11:15:22', status: 'TRIGGERED' },
  { id: 'CS-002', symbol: 'RELIANCE', name: 'Reliance Industries', price: 2980.40, type: 'LONG', components: ['VWAP Reclaim', 'ORB 15m Breakout', 'Supertrend Bullish', 'Volume 2.9x Avg'], score: 88, entry: 2980.40, sl: 2910.00, target1: 3050.00, target2: 3120.00, target3: 3190.00, time: '11:18:45', status: 'ACTIVE' },
  { id: 'CS-003', symbol: 'SBIN', name: 'State Bank of India', price: 825.40, type: 'LONG', components: ['ORB 15m Breakout', 'ORB 30m Breakout', 'Supertrend Flip', 'RSI > 60', 'Volume 2.8x Avg'], score: 92, entry: 825.40, sl: 795.00, target1: 855.00, target2: 885.00, target3: 915.00, time: '11:12:10', status: 'TRIGGERED' },
  { id: 'CS-004', symbol: 'ICICIBANK', name: 'ICICI Bank', price: 1089.30, type: 'LONG', components: ['ORB 15m Breakout', 'ORB 30m Breakout', 'VWAP Support', 'Volume 2.3x Avg'], score: 82, entry: 1089.30, sl: 1065.00, target1: 1120.00, target2: 1150.00, target3: 1180.00, time: '11:25:00', status: 'ACTIVE' },
  { id: 'CS-005', symbol: 'LT', name: 'Larsen & Toubro', price: 3456.80, type: 'LONG', components: ['ORB 15m Breakout', 'Supertrend Bullish', 'Volume 2.5x Avg', 'EMA 20 Support'], score: 87, entry: 3456.80, sl: 3380.00, target1: 3550.00, target2: 3640.00, target3: 3730.00, time: '11:22:30', status: 'ACTIVE' },
  { id: 'CS-006', symbol: 'INFY', name: 'Infosys', price: 1845.00, type: 'SHORT', components: ['ORB 15m Breakdown', 'Supertrend Bearish', 'RSI < 45', 'VWAP Resistance'], score: 72, entry: 1845.00, sl: 1875.00, target1: 1815.00, target2: 1785.00, target3: 1755.00, time: '11:10:15', status: 'TRIGGERED' },
];

const MOCK_BACKTEST: BacktestResult[] = [
  { strategy: 'ORB 15m Breakout', period: '6 Months', trades: 247, winRate: 62.3, profitFactor: 1.85, totalReturn: 34.2, maxDrawdown: 8.5, sharpe: 1.42, avgWin: 2.8, avgLoss: -1.5 },
  { strategy: 'ORB 30m Breakout', period: '6 Months', trades: 189, winRate: 65.1, profitFactor: 2.12, totalReturn: 41.8, maxDrawdown: 7.2, sharpe: 1.68, avgWin: 3.1, avgLoss: -1.4 },
  { strategy: 'Supertrend + RSI Confluence', period: '6 Months', trades: 312, winRate: 58.7, profitFactor: 1.62, totalReturn: 28.5, maxDrawdown: 9.8, sharpe: 1.25, avgWin: 2.4, avgLoss: -1.5 },
  { strategy: 'VWAP Reclaim + Volume', period: '6 Months', trades: 156, winRate: 68.6, profitFactor: 2.45, totalReturn: 38.9, maxDrawdown: 6.1, sharpe: 1.89, avgWin: 2.9, avgLoss: -1.2 },
  { strategy: 'Combined Multi-Factor', period: '6 Months', trades: 423, winRate: 64.8, profitFactor: 2.28, totalReturn: 52.4, maxDrawdown: 7.8, sharpe: 1.95, avgWin: 3.2, avgLoss: -1.4 },
];

const formatNumber = (value: number): string => {
  return value.toLocaleString('en-IN');
};

const getSignalBadge = (signal: ScannerStock['signal']) => {
  switch (signal) {
    case 'STRONG BUY': return { variant: 'success' as const, icon: TrendingUp };
    case 'BUY': return { variant: 'success' as const, icon: TrendingUp };
    case 'WATCH': return { variant: 'warning' as const, icon: Activity };
    case 'SELL': return { variant: 'destructive' as const, icon: TrendingDown };
    case 'STRONG SELL': return { variant: 'destructive' as const, icon: TrendingDown };
  }
};

const getSupertrendBadge = (trend: ScannerStock['supertrend']) => {
  switch (trend) {
    case 'BULLISH': return { variant: 'success' as const, label: 'BULL' };
    case 'BEARISH': return { variant: 'destructive' as const, label: 'BEAR' };
    case 'NEUTRAL': return { variant: 'default' as const, label: 'NEUT' };
  }
};

const getORBStatusBadge = (status: ScannerStock['orb15Status']) => {
  switch (status) {
    case 'BREAKOUT': return { variant: 'success' as const, label: 'BO 15m' };
    case 'BREAKDOWN': return { variant: 'destructive' as const, label: 'BD 15m' };
    case 'ABOVE': return { variant: 'default' as const, label: '> 15m High' };
    case 'BELOW': return { variant: 'default' as const, label: '< 15m Low' };
  }
};

export function UpstoxIntraday() {
  const { subTab } = useParams<{ subTab?: string }>();
  const navigate = useNavigate();
  const { setActiveSubTab } = useAppStore();
  const currentSubTab = subTab || 'scanner';
  const paper = useQuery({
    queryKey: ['upstox-paper-positions'],
    enabled: currentSubTab === 'paper',
    queryFn: ({ signal }) => api.get<{ positions: Array<{
      symbol: string; quantity: number; entry_price: number; stop_loss: number; target: number;
      status: string; opened_at?: string;
    }> }>('/upstox/paper/portfolio', { signal }),
    refetchInterval: 10000,
    retry: false,
  });
  const openPositions = (paper.data?.positions ?? []).filter(position => position.status === 'OPEN');
  const quoteSymbols = currentSubTab === 'paper' ? openPositions
    : currentSubTab === 'orb' ? MOCK_ORB : MOCK_SCANNER;
  const quotes = useLiveQuotes(quoteSymbols.map(row => row.symbol));
  const positions = openPositions.map((position): IntradayPosition => {
    const mark = quotes.data?.[position.symbol.toUpperCase()]?.price ?? NaN;
    const pnl = (mark - position.entry_price) * position.quantity;
    return {
      symbol: position.symbol, name: formatStockSymbol(position.symbol), side: 'LONG', qty: position.quantity,
      entryPrice: position.entry_price, currentPrice: mark, pnl, pnlPct: pnl / (position.entry_price * position.quantity) * 100,
      dayPnl: NaN, unrealizedPnl: pnl, stopLoss: position.stop_loss, target: position.target,
      entryTime: position.opened_at ?? '—', setup: 'Paper position',
    };
  });
  const isLoading = quotes.isFetching || (currentSubTab === 'paper' && paper.isFetching);
  const lastUpdated = quotes.dataUpdatedAt ? new Date(quotes.dataUpdatedAt) : undefined;
  const fetchData = () => {
    if (quoteSymbols.length) void quotes.refetch();
    if (currentSubTab === 'paper') void paper.refetch();
  };
  const handleTabChange = (tabId: string) => {
    setActiveSubTab('upstox', tabId);
    navigate(`/upstox/${tabId}`);
  };

  const tabContent = {
    scanner: (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold">Multi-Timeframe Scanner Matrix</CardTitle>
            <div className="flex items-center gap-sm">
              <span className="text-xs text-muted-foreground">NSE 200 Universe</span>
              <TradeModeBadge mode="sample" />
            </div>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label="Upstox data" tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Name</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">LTP</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Chg %</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Vol Ratio</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">VWAP</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">RSI</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">ST</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">ORB 15m</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">ORB 30m</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Signal</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Score</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {MOCK_SCANNER.map((stock, index) => {
                    const signalBadge = getSignalBadge(stock.signal);
                    const stBadge = getSupertrendBadge(stock.supertrend);
                    const orb15Badge = getORBStatusBadge(stock.orb15Status);
                    const orb30Badge = getORBStatusBadge(stock.orb30Status);
                    return (
                      <tr key={stock.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                        <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(stock.symbol)}</td>
                        <td className="px-4 py-3 text-sm text-foreground">{formatStockSymbol(stock.name)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatQuotePrice(quotes.data?.[stock.symbol]?.price)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm" style={{ color: (quotes.data?.[stock.symbol]?.changePercent ?? 0) >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>{formatQuoteChange(quotes.data?.[stock.symbol]?.changePercent)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm font-bold text-primary">{stock.volRatio.toFixed(1)}x</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatQuotePrice(quotes.data?.[stock.symbol]?.vwap)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm" style={{ color: stock.rsi >= 70 ? 'var(--color-bearish)' : stock.rsi <= 30 ? 'var(--color-bullish)' : 'var(--color-foreground)' }}>{stock.rsi.toFixed(1)}</td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant={stBadge.variant} size="sm" dot className="text-[10px]">{stBadge.label}</Badge>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant={orb15Badge.variant} size="sm" className="text-[10px]">{orb15Badge.label}</Badge>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant={orb30Badge.variant} size="sm" className="text-[10px]">{orb30Badge.label}</Badge>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant={signalBadge.variant} size="sm" dot className="text-[10px]">
                            <signalBadge.icon className="h-2.5 w-2.5 mr-1" />
                            {stock.signal}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-primary">{stock.score}</td>
                        <td className="px-4 py-3 text-center">
                          <Button size="sm" variant="outline" onClick={() => handleTabChange('signals')}>Analyze</Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
      </div>
    ),
    orb: (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold">Opening Range Breakout Tracker</CardTitle>
            <div className="flex items-center gap-sm">
              <span className="text-xs text-muted-foreground">15m / 30m ORB Levels</span>
              <Badge variant="success" size="sm" className="animate-pulse">TRACKING</Badge>
            </div>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label="Upstox data" tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Current</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">15m High</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">15m Low</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Dist H/L</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">30m High</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">30m Low</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Dist H/L</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Vol 15m</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Vol 30m</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">15m BO</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">30m BO</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {MOCK_ORB.map((orb, index) => (
                    <tr key={orb.symbol} className={cn(index % 2 === 0 ? 'bg-muted/20' : '', orb.breakout15m && 'bg-bullish/5', orb.breakout30m && 'bg-bullish/10')}>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(orb.symbol)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatQuotePrice(quotes.data?.[orb.symbol]?.price)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatCompactCurrency(orb.orb15High)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bearish">{formatCompactCurrency(orb.orb15Low)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm">
                        <span style={{ color: orb.distance15High >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>
                          {orb.distance15High >= 0 ? '+' : ''}{orb.distance15High.toFixed(2)}%
                        </span>
                        /
                        <span style={{ color: orb.distance15Low >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>
                          {orb.distance15Low >= 0 ? '+' : ''}{orb.distance15Low.toFixed(2)}%
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatCompactCurrency(orb.orb30High)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bearish">{formatCompactCurrency(orb.orb30Low)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm">
                        <span style={{ color: orb.distance30High >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>
                          {orb.distance30High >= 0 ? '+' : ''}{orb.distance30High.toFixed(2)}%
                        </span>
                        /
                        <span style={{ color: orb.distance30Low >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>
                          {orb.distance30Low >= 0 ? '+' : ''}{orb.distance30Low.toFixed(2)}%
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{orb.volume15m}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{orb.volume30m}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant={orb.breakout15m ? 'success' : 'default'} size="sm" dot>{orb.breakout15m ? 'BREAKOUT' : 'NO'}</Badge>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant={orb.breakout30m ? 'success' : 'default'} size="sm" dot>{orb.breakout30m ? 'BREAKOUT' : 'NO'}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
      </div>
    ),
    signals: (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold">Algorithmic Confluence Signals</CardTitle>
            <div className="flex items-center gap-sm">
              <span className="text-xs text-muted-foreground">Supertrend + RSI 60/40 + VSA</span>
              <Badge variant="success" size="sm" className="animate-pulse">ACTIVE</Badge>
            </div>
          </CardHeader>
          <CardBody className="p-0">
            <div className="space-y-sm">
              {MOCK_CONFLUENCE.map((signal) => {
                const statusColors: Record<ConfluenceSignal['status'], string> = {
                  ACTIVE: 'bg-info/10 text-info border-info/20',
                  TRIGGERED: 'bg-bullish/10 text-bullish border-bullish/20',
                  HIT_T1: 'bg-primary/10 text-primary border-primary/20',
                  HIT_T2: 'bg-purple/10 text-purple border-purple/20',
                  HIT_T3: 'bg-primary/10 text-primary border-primary/20',
                  STOPPED: 'bg-destructive/10 text-destructive border-destructive/20',
                  EXPIRED: 'bg-muted/10 text-muted-foreground border-muted/20',
                };
                return (
                  <div key={signal.id} className={cn('p-md rounded-lg border', statusColors[signal.status])}>
                    <div className="flex flex-wrap items-center justify-between gap-md">
                      <div className="flex items-center gap-md">
                        <div className={cn('h-8 w-8 rounded-full flex items-center justify-center', signal.type === 'LONG' ? 'bg-bullish/10 text-bullish' : 'bg-bearish/10 text-bearish')}>
                          {signal.type === 'LONG' ? <TrendingUp className="h-4 w-4" /> : <TrendingDown className="h-4 w-4" />}
                        </div>
                        <div>
                          <p className="font-bold text-foreground flex items-center gap-sm">
                            <span className="font-mono">{formatStockSymbol(signal.symbol)}</span>
                            <Badge variant="default" size="sm" className="text-[10px]">{signal.type}</Badge>
                            <Badge variant="default" size="sm" className="text-[10px] text-primary font-bold">{signal.score}</Badge>
                          </p>
                          <p className="text-xs text-muted-foreground">{formatStockSymbol(signal.name)} • {signal.time}</p>
                        </div>
                      </div>
                      <div className="flex items-center gap-md text-sm font-mono">
                        <div className="text-center">
                          <p className="text-xs text-muted-foreground">Entry</p>
                          <p className="font-semibold text-foreground">{formatCompactCurrency(signal.entry)}</p>
                        </div>
                        <div className="text-center">
                          <p className="text-xs text-muted-foreground">SL</p>
                          <p className="font-semibold text-destructive">{formatCompactCurrency(signal.sl)}</p>
                        </div>
                        <div className="text-center">
                          <p className="text-xs text-muted-foreground">T1</p>
                          <p className="font-semibold text-bullish">{formatCompactCurrency(signal.target1)}</p>
                        </div>
                        <div className="text-center">
                          <p className="text-xs text-muted-foreground">T2</p>
                          <p className="font-semibold text-bullish">{formatCompactCurrency(signal.target2)}</p>
                        </div>
                        <div className="text-center">
                          <p className="text-xs text-muted-foreground">T3</p>
                          <p className="font-semibold text-bullish">{formatCompactCurrency(signal.target3)}</p>
                        </div>
                        <Badge variant={signal.status === 'ACTIVE' ? 'info' : signal.status === 'TRIGGERED' ? 'success' : signal.status === 'STOPPED' ? 'destructive' : 'default'} size="sm" className="text-[10px]">
                          {signal.status.replace('_', ' ')}
                        </Badge>
                      </div>
                      <div className="flex flex-wrap gap-xs text-xs text-muted-foreground max-w-[400px]">
                        {signal.components.map((comp, i) => (
                          <Badge key={i} variant="default" size="sm" className="text-[10px]">{comp}</Badge>
                        ))}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </CardBody>
        </Card>
      </div>
    ),
    paper: (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <div>
              <CardTitle className="text-base font-semibold">Upstox paper positions</CardTitle>
              <p className="text-xs text-muted-foreground">This feed is separate from the local paper simulator.</p>
            </div>
            <div className="flex items-center gap-sm">
              <Button variant="outline" size="sm" onClick={() => navigate('/paper-trading/orders')}>Open paper order ticket</Button>
              <TradeModeBadge mode="paper" />
            </div>
          </CardHeader>
          <CardBody className="p-0">
            {positions.length === 0 ? (
              <div className="h-[300px] flex flex-col items-center justify-center text-center">
                <Zap className="h-12 w-12 text-muted-foreground/50 mb-md" />
                <p className="text-muted-foreground" role="status">{paper.isError ? 'Paper positions unavailable' : paper.isPending ? 'Loading positions…' : 'No open positions'}</p>
                {paper.isError ? <Button size="sm" variant="outline" onClick={() => void paper.refetch()}>Retry paper positions</Button>
                  : !paper.isPending && <p className="mt-1 text-xs text-muted-foreground">Upstox paper positions appear here. The local paper simulator has a separate order history.</p>}
              </div>
            ) : (
              <div className="trading-table" role="region" aria-label="Upstox paper positions" tabIndex={0}>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Side</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Qty</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Entry</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Current</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">P&L</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">P&L %</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">SL</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Target</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Entry Time</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Setup</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">State</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {positions.map((pos, index) => (
                      <tr key={pos.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                        <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(pos.symbol)}</td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant={pos.side === 'LONG' ? 'success' : 'destructive'} size="sm" dot>{pos.side}</Badge>
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm">{formatNumber(pos.qty)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatCompactCurrency(pos.entryPrice)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatQuotePrice(quotes.data?.[pos.symbol]?.price)}</td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-sm" style={{ color: pos.pnl >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>{formatQuotePrice(pos.pnl)}</td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-sm" style={{ color: pos.pnlPct >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>{formatQuoteChange(pos.pnlPct)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-destructive">{formatCompactCurrency(pos.stopLoss)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatCompactCurrency(pos.target)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{pos.entryTime}</td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant="default" size="sm" className="text-[10px]">{pos.setup}</Badge>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <PositionStateBadge status="OPEN" />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardBody>
        </Card>
      </div>
    ),
    backtest: (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold">Intraday Strategy Backtest</CardTitle>
            <div className="flex items-center gap-sm">
              <Select
                value="6m"
                onChange={() => {}}
                options={[
                  { value: '1m', label: '1 Month' },
                  { value: '3m', label: '3 Months' },
                  { value: '6m', label: '6 Months' },
                  { value: '1y', label: '1 Year' },
                ]}
                placeholder="Period"
                size="sm"
                className="w-32"
              />
              <Button variant="outline" size="sm" onClick={() => navigate('/backtest')}>
                <RefreshCw className="h-4 w-4 mr-1" />
                Open sample backtest
              </Button>
            </div>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label="Upstox data" tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Strategy</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Period</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Trades</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Win Rate</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Profit Factor</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Total Return</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Max DD</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Sharpe</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Avg Win</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Avg Loss</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {MOCK_BACKTEST.map((bt, index) => (
                    <tr key={bt.strategy} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-semibold text-foreground">{bt.strategy}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{bt.period}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{bt.trades}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-sm text-bullish">{formatPercent(bt.winRate)}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-sm text-primary">{bt.profitFactor.toFixed(2)}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-sm text-bullish">{formatPercent(bt.totalReturn)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-destructive">{formatPercent(bt.maxDrawdown)}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-sm text-primary">{bt.sharpe.toFixed(2)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatPercent(bt.avgWin)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-destructive">{formatPercent(bt.avgLoss)}</td>
                      <td className="px-4 py-3 text-center">
                        <Button size="sm" variant="outline">Details</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
      </div>
    ),
  };

  return (
    <div className="trading-workspace space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Zap className="h-6 w-6 text-warning" aria-hidden="true" />
            Upstox Intraday Terminal
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Market quotes and Upstox paper positions. Scanner setups, ranges, and backtest results are samples.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Quotes received: {lastUpdated ? lastUpdated.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' }) + ' IST' : '—'}
          </span>
        </div>
      </div>

      {/* Connection Status */}
      <div className="flex flex-wrap items-center gap-md p-sm bg-muted/30 rounded-lg border border-border/50">
        <div className="flex items-center gap-sm">
          <span role="status" className={cn('font-semibold', quotes.isError ? 'text-warning' : 'text-muted-foreground')}>{quotes.isError ? 'Quotes unavailable' : lastUpdated ? 'Quotes auto-refresh' : 'Waiting for quotes'}</span>
        </div>
        <div className="flex items-center gap-md text-sm text-muted-foreground">
          <span>Refresh: <span className="font-mono text-foreground">5 sec</span></span>
          <span>Symbols: <span className="font-mono text-foreground">{Object.keys(quotes.data ?? {}).length}</span></span>
        </div>
      </div>

      {/* Sub-tab Navigation Strip */}
      <div className="flex items-center gap-1 overflow-x-auto p-1 rounded-lg bg-card border border-border">
        {SUB_TABS.map((tab) => {
          const Icon = tab.icon;
          const isActive = currentSubTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => {
                setActiveSubTab('upstox', tab.id);
                navigate(`/upstox/${tab.id}`);
              }}
              className={cn(
                'flex items-center gap-2 px-3 py-2 rounded-md text-sm font-medium transition-colors whitespace-nowrap',
                isActive
                  ? 'bg-primary text-on-primary font-semibold shadow-1'
                  : 'text-muted-foreground hover:bg-muted hover:text-foreground'
              )}
            >
              <Icon className="h-4 w-4" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Sub-tab Content */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center justify-between">
            <span>Upstox Intraday: {SUB_TABS.find((t) => t.id === currentSubTab)?.label}</span>
            <Badge variant={quotes.isError ? "warning" : "info"} size="sm">{quotes.isError ? 'Quotes unavailable' : lastUpdated ? 'Quotes auto-refresh' : 'Waiting for quotes'}</Badge>
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg pt-0">
          {tabContent[currentSubTab as keyof typeof tabContent]}
        </CardBody>
      </Card>
    </div>
  );
}

export default UpstoxIntraday;