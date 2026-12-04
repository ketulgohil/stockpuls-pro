import { formatQuoteChange } from '@/api/liveQuotes';
import { ResearchTableRegion } from '@/features/research/researchTable';
import '@/features/research/research.css';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { BarChart2, Loader2, TrendingUp, TrendingDown, Target, RefreshCw, DollarSign, Activity, PieChart, LineChart as LucideLineChart } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';
import {
  BarChart,
  Bar,
  PieChart as RechartsPieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
  AreaChart,
  Area,
} from 'recharts';

type DateRange = '1m' | '3m' | '6m' | '1y' | '2y' | 'all';
type AnalysisTab = 'overview' | 'pnl' | 'distribution' | 'exposure' | 'drawdown';

interface Trade {
  id: string;
  date: string;
  symbol: string;
  side: 'long' | 'short';
  entryPrice: number;
  exitPrice: number;
  quantity: number;
  pnl: number;
  pnlPercent: number;
  duration: string;
  tags: string[];
}

interface PnLPoint {
  date: string;
  cumulativePnL: number;
  dailyPnL: number;
}

interface WinLossDistribution {
  range: string;
  count: number;
  totalPnL: number;
}

interface ExposureData {
  sector: string;
  value: number;
  color: string;
}

interface DrawdownPoint {
  date: string;
  drawdown: number;
  peak: number;
  valley: number;
}

const MOCK_TRADES: Trade[] = [
  { id: '1', date: '2024-01-15', symbol: 'RELIANCE', side: 'long', entryPrice: 2850, exitPrice: 2980, quantity: 100, pnl: 13000, pnlPercent: 4.56, duration: '2d', tags: ['breakout', 'momentum'] },
  { id: '2', date: '2024-01-14', symbol: 'TCS', side: 'long', entryPrice: 4050, exitPrice: 4120, quantity: 50, pnl: 3500, pnlPercent: 1.73, duration: '1d', tags: ['mean-reversion'] },
  { id: '3', date: '2024-01-13', symbol: 'INFY', side: 'short', entryPrice: 1860, exitPrice: 1845, quantity: 75, pnl: 1125, pnlPercent: 0.81, duration: '3d', tags: ['breakdown'] },
  { id: '4', date: '2024-01-12', symbol: 'HDFCBANK', side: 'long', entryPrice: 1720, exitPrice: 1742, quantity: 150, pnl: 3300, pnlPercent: 1.28, duration: '1d', tags: ['support-bounce'] },
  { id: '5', date: '2024-01-11', symbol: 'ICICIBANK', side: 'long', entryPrice: 1205, exitPrice: 1245, quantity: 200, pnl: 8000, pnlPercent: 3.32, duration: '2d', tags: ['orb', 'breakout'] },
  { id: '6', date: '2024-01-10', symbol: 'HINDUNILVR', side: 'short', entryPrice: 2620, exitPrice: 2580, quantity: 60, pnl: 2400, pnlPercent: 1.53, duration: '1d', tags: ['resistance-rejection'] },
  { id: '7', date: '2024-01-09', symbol: 'ITC', side: 'long', entryPrice: 462, exitPrice: 468, quantity: 500, pnl: 3000, pnlPercent: 1.30, duration: '4d', tags: ['dividend-play'] },
  { id: '8', date: '2024-01-08', symbol: 'SBIN', side: 'long', entryPrice: 765, exitPrice: 785, quantity: 300, pnl: 6000, pnlPercent: 2.61, duration: '3d', tags: ['psu-momentum'] },
  { id: '9', date: '2024-01-05', symbol: 'BHARTIARTL', side: 'long', entryPrice: 1150, exitPrice: 1180, quantity: 200, pnl: 6000, pnlPercent: 2.61, duration: '2d', tags: ['tariff-hike'] },
  { id: '10', date: '2024-01-04', symbol: 'KOTAKBANK', side: 'short', entryPrice: 1955, exitPrice: 1945, quantity: 100, pnl: 1000, pnlPercent: 0.51, duration: '1d', tags: ['range-top'] },
  { id: '11', date: '2024-01-03', symbol: 'LT', side: 'long', entryPrice: 3380, exitPrice: 3420, quantity: 80, pnl: 3200, pnlPercent: 1.18, duration: '2d', tags: ['capex-play'] },
  { id: '12', date: '2024-01-02', symbol: 'AXISBANK', side: 'long', entryPrice: 1160, exitPrice: 1180, quantity: 150, pnl: 3000, pnlPercent: 1.72, duration: '1d', tags: ['earnings'] },
  { id: '13', date: '2023-12-29', symbol: 'BAJFINANCE', side: 'long', entryPrice: 7720, exitPrice: 7850, quantity: 25, pnl: 3250, pnlPercent: 1.68, duration: '3d', tags: ['financial-services'] },
  { id: '14', date: '2023-12-28', symbol: 'ASIANPAINT', side: 'short', entryPrice: 3140, exitPrice: 3120, quantity: 50, pnl: 1000, pnlPercent: 0.64, duration: '1d', tags: ['overbought'] },
  { id: '15', date: '2023-12-27', symbol: 'MARUTI', side: 'long', entryPrice: 12700, exitPrice: 12850, quantity: 10, pnl: 1500, pnlPercent: 1.18, duration: '2d', tags: ['auto-cycle'] },
  { id: '16', date: '2023-12-26', symbol: 'SUNPHARMA', side: 'long', entryPrice: 1440, exitPrice: 1485, quantity: 100, pnl: 4500, pnlPercent: 3.13, duration: '2d', tags: ['pharma-momentum'] },
  { id: '17', date: '2023-12-22', symbol: 'TITAN', side: 'long', entryPrice: 3620, exitPrice: 3680, quantity: 40, pnl: 2400, pnlPercent: 1.66, duration: '1d', tags: ['jewellery-demand'] },
  { id: '18', date: '2023-12-21', symbol: 'ULTRACEMCO', side: 'long', entryPrice: 11750, exitPrice: 11850, quantity: 20, pnl: 2000, pnlPercent: 0.85, duration: '1d', tags: ['infra-spending'] },
  { id: '19', date: '2023-12-20', symbol: 'NESTLEIND', side: 'short', entryPrice: 2695, exitPrice: 2680, quantity: 30, pnl: 450, pnlPercent: 0.56, duration: '1d', tags: ['fmcg-defensive'] },
  { id: '20', date: '2023-12-19', symbol: 'POWERGRID', side: 'long', entryPrice: 314, exitPrice: 318, quantity: 500, pnl: 2000, pnlPercent: 1.27, duration: '2d', tags: ['dividend-yield'] },
  { id: '21', date: '2023-12-18', symbol: 'NTPC', side: 'short', entryPrice: 362, exitPrice: 358, quantity: 400, pnl: 1600, pnlPercent: 1.10, duration: '1d', tags: ['power-sector'] },
  { id: '22', date: '2023-12-15', symbol: 'ONGC', side: 'long', entryPrice: 278, exitPrice: 285, quantity: 600, pnl: 4200, pnlPercent: 2.52, duration: '3d', tags: ['energy-rally'] },
  { id: '23', date: '2023-12-14', symbol: 'COALINDIA', side: 'long', entryPrice: 475, exitPrice: 485, quantity: 400, pnl: 4000, pnlPercent: 2.11, duration: '2d', tags: ['commodity-upcycle'] },
  { id: '24', date: '2023-12-13', symbol: 'TATASTEEL', side: 'short', entryPrice: 172, exitPrice: 168, quantity: 800, pnl: 3200, pnlPercent: 2.33, duration: '1d', tags: ['metals-correction'] },
  { id: '25', date: '2023-12-12', symbol: 'JSWSTEEL', side: 'long', entryPrice: 935, exitPrice: 945, quantity: 200, pnl: 2000, pnlPercent: 1.07, duration: '2d', tags: ['steel-demand'] },
];

const generatePnLData = (trades: Trade[]): PnLPoint[] => {
  const sortedTrades = [...trades].sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());
  let cumulative = 0;
  const dailyMap = new Map<string, number>();

  sortedTrades.forEach(trade => {
    const date = trade.date;
    dailyMap.set(date, (dailyMap.get(date) || 0) + trade.pnl);
  });

  const dates = Array.from(dailyMap.keys()).sort();
  return dates.map(date => {
    cumulative += dailyMap.get(date) || 0;
    return { date, cumulativePnL: cumulative, dailyPnL: dailyMap.get(date) || 0 };
  });
};

const generateDrawdownData = (pnlData: PnLPoint[]): DrawdownPoint[] => {
  let peak = 0;
  return pnlData.map(point => {
    peak = Math.max(peak, point.cumulativePnL);
    const drawdown = peak - point.cumulativePnL;
    return {
      date: point.date,
      drawdown,
      peak,
      valley: point.cumulativePnL,
    };
  });
};

const generateWinLossDistribution = (trades: Trade[]): WinLossDistribution[] => {
  const ranges = [
    { min: -Infinity, max: -5, label: '< -5%' },
    { min: -5, max: -3, label: '-5% to -3%' },
    { min: -3, max: -1, label: '-3% to -1%' },
    { min: -1, max: 0, label: '-1% to 0%' },
    { min: 0, max: 1, label: '0% to 1%' },
    { min: 1, max: 3, label: '1% to 3%' },
    { min: 3, max: 5, label: '3% to 5%' },
    { min: 5, max: Infinity, label: '> 5%' },
  ];

  return ranges.map(range => {
    const matchingTrades = trades.filter(t => t.pnlPercent >= range.min && t.pnlPercent < range.max);
    return {
      range: range.label,
      count: matchingTrades.length,
      totalPnL: matchingTrades.reduce((sum, t) => sum + t.pnl, 0),
    };
  });
};

const generateExposureData = (trades: Trade[]): ExposureData[] => {
  const sectorMap = new Map<string, number>();
  trades.forEach(trade => {
    // Mock sector assignment based on symbol
    const sectors: Record<string, string> = {
      RELIANCE: 'Energy', TCS: 'IT', INFY: 'IT', HDFCBANK: 'Banking',
      ICICIBANK: 'Banking', HINDUNILVR: 'FMCG', ITC: 'FMCG',
      SBIN: 'Banking', BHARTIARTL: 'Telecom', KOTAKBANK: 'Banking',
      LT: 'Capital Goods', AXISBANK: 'Banking', BAJFINANCE: 'Financial Services',
      ASIANPAINT: 'Consumer Durables', MARUTI: 'Auto', SUNPHARMA: 'Pharma',
      TITAN: 'Consumer Durables', ULTRACEMCO: 'Cement', NESTLEIND: 'FMCG',
      POWERGRID: 'Power', NTPC: 'Power', ONGC: 'Energy',
      COALINDIA: 'Metals & Mining', TATASTEEL: 'Metals & Mining', JSWSTEEL: 'Metals & Mining',
    };
    const sector = sectors[trade.symbol] || 'Other';
    sectorMap.set(sector, (sectorMap.get(sector) || 0) + Math.abs(trade.pnl));
  });

  const colors = [
    'var(--color-bullish)', 'var(--color-primary)', 'var(--color-info)',
    'var(--color-warning)', 'var(--color-destructive)', 'var(--color-accent)',
    'var(--color-chart-text-muted)', 'var(--color-primary)', 'var(--color-info)', 'var(--color-warning)',
  ];

  return Array.from(sectorMap.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8)
    .map(([sector, value], i) => ({ sector, value, color: colors[i % colors.length] }));
};

const DATE_RANGES: { value: DateRange; label: string }[] = [
  { value: '1m', label: '1 Month' },
  { value: '3m', label: '3 Months' },
  { value: '6m', label: '6 Months' },
  { value: '1y', label: '1 Year' },
  { value: '2y', label: '2 Years' },
  { value: 'all', label: 'All Time' },
];

const TABS: { value: AnalysisTab; label: string; icon: typeof BarChart2 }[] = [
  { value: 'overview', label: 'Overview', icon: BarChart2 },
  { value: 'pnl', label: 'P&L Curve', icon: LucideLineChart },
  { value: 'distribution', label: 'Win/Loss Dist.', icon: BarChart2 },
  { value: 'exposure', label: 'Sector Exposure', icon: PieChart },
  { value: 'drawdown', label: 'Drawdown', icon: TrendingDown },
];

const formatCurrency = (value: number): string => {
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(value);
};

const formatPercent = (value: number): string => {
  return formatQuoteChange(value);
};

export function Analysis() {
  const [trades, setTrades] = useState<Trade[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dateRange, setDateRange] = useState<DateRange>('3m');
  const [activeTab, setActiveTab] = useState<AnalysisTab>('overview');
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setTrades(MOCK_TRADES);
      setLastUpdated(new Date());
    } catch {
      setError('Failed to load analysis data. Please try again.');
      setTrades([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const filteredTrades = useMemo(() => {
    if (dateRange === 'all') return trades;
    const cutoffDate = new Date();
    const months = dateRange === '1m' ? 1 : dateRange === '3m' ? 3 : dateRange === '6m' ? 6 : dateRange === '1y' ? 12 : 24;
    cutoffDate.setMonth(cutoffDate.getMonth() - months);
    return trades.filter(t => new Date(t.date) >= cutoffDate);
  }, [trades, dateRange]);

  const pnlData = useMemo(() => generatePnLData(filteredTrades), [filteredTrades]);
  const drawdownData = useMemo(() => generateDrawdownData(pnlData), [pnlData]);
  const winLossData = useMemo(() => generateWinLossDistribution(filteredTrades), [filteredTrades]);
  const exposureData = useMemo(() => generateExposureData(filteredTrades), [filteredTrades]);

  const totalTrades = filteredTrades.length;
  const winningTrades = filteredTrades.filter(t => t.pnl > 0).length;
  const losingTrades = filteredTrades.filter(t => t.pnl <= 0).length;
  const totalPnL = filteredTrades.reduce((sum, t) => sum + t.pnl, 0);
  const winRate = totalTrades > 0 ? (winningTrades / totalTrades) * 100 : 0;
  const grossProfit = filteredTrades.filter(t => t.pnl > 0).reduce((sum, t) => sum + t.pnl, 0);
  const grossLoss = Math.abs(filteredTrades.filter(t => t.pnl <= 0).reduce((sum, t) => sum + t.pnl, 0));
  const profitFactor = grossLoss > 0 ? grossProfit / grossLoss : 0;
  const avgWin = winningTrades > 0 ? grossProfit / winningTrades : 0;
  const avgLoss = losingTrades > 0 ? grossLoss / losingTrades : 0;
  const maxDrawdown = Math.max(...drawdownData.map(d => d.drawdown), 0);
  const expectancy = totalTrades > 0 ? totalPnL / totalTrades : 0;
  const avgWinPct = winningTrades > 0 ? filteredTrades.filter(t => t.pnl > 0).reduce((sum, t) => sum + t.pnlPercent, 0) / winningTrades : 0;
  const avgLossPct = losingTrades > 0 ? Math.abs(filteredTrades.filter(t => t.pnl <= 0).reduce((sum, t) => sum + t.pnlPercent, 0) / losingTrades) : 0;

  return (
    <div className="research-workspace space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <BarChart2 className="h-6 w-6 text-primary" aria-hidden="true" />
            Deep Analytics
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Sample trades for exploring P&L, sector exposure, and drawdown.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Select
            value={dateRange}
            onChange={e => setDateRange(e.target.value as DateRange)}
            options={DATE_RANGES.map(d => ({ value: d.value, label: d.label }))}
            aria-label="Analysis date range"
            placeholder="Select range"
            size="sm"
            className="w-36"
          />
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Sample loaded: {lastUpdated.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false })} IST
          </span>
        </div>
      </div>

      {/* Tab Navigation */}
      <Card className="card-dashboard">
        <CardBody className="p-0">
          <div className="flex border-b border-border" role="tablist" aria-label="Analysis sections">
            {TABS.map((tab) => (
              <Button
                key={tab.value}
                variant={activeTab === tab.value ? 'primary' : 'ghost'}
                size="sm"
                onClick={() => setActiveTab(tab.value)}
                className="rounded-none border-0 hover:bg-muted/50 transition-colors"
                role="tab"
                id={`${tab.value}-tab`}
                aria-selected={activeTab === tab.value}
                aria-controls={`panel-${tab.value}`}
              >
                <tab.icon className="h-4 w-4" aria-hidden="true" />
                <span className="ml-1">{tab.label}</span>
              </Button>
            ))}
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

      {/* KPI Cards Row */}
      {!error && (
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-md">
          <KPICard title="Total Trades" value={totalTrades} icon={Activity} color="text-primary" />
          <KPICard title="Win Rate" value={`${winRate.toFixed(2)}%`} icon={Target} color={winRate >= 50 ? 'text-bullish' : 'text-destructive'} />
          <KPICard title="Total P&L" value={formatCurrency(totalPnL)} icon={DollarSign} color={totalPnL >= 0 ? 'text-bullish' : 'text-destructive'} />
          <KPICard title="Profit Factor" value={profitFactor.toFixed(2)} icon={TrendingUp} color={profitFactor >= 1.5 ? 'text-bullish' : profitFactor >= 1 ? 'text-warning' : 'text-destructive'} />
          <KPICard title="Max Drawdown" value={formatCurrency(maxDrawdown)} icon={TrendingDown} color="text-destructive" />
          <KPICard title="Expectancy" value={formatCurrency(expectancy)} icon={Target} color={expectancy >= 0 ? 'text-bullish' : 'text-destructive'} />
        </div>
      )}

      {/* Tab Panels */}
      {!error && isLoading && (
        <Card className="card-dashboard">
          <CardBody className="p-lg flex items-center justify-center h-[400px]">
            <Loader2 className="h-8 w-8 animate-spin text-primary" />
          </CardBody>
        </Card>
      )}

      {!error && !isLoading && (
        <>
          {/* Overview Tab */}
          {activeTab === 'overview' && (
            <div id="panel-overview" role="tabpanel" aria-labelledby="overview-tab" className="space-y-lg">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-lg">
                {/* P&L Curve Mini */}
                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <LucideLineChart className="h-4 w-4 text-primary" />
                      Cumulative P&L
                    </CardTitle>
                  </CardHeader>
                  <CardBody className="p-0 px-lg pb-lg h-[300px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={pnlData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                        <defs>
                          <linearGradient id="pnlGradient" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="var(--color-bullish)" stopOpacity={0.3} />
                            <stop offset="95%" stopColor="var(--color-bullish)" stopOpacity={0} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" vertical={false} />
                        <XAxis dataKey="date" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} interval="preserveStartEnd" />
                        <YAxis tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} tickFormatter={v => formatCurrency(v).replace('₹', '').replace('Cr', '').trim()} width={60} />
                        <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} labelFormatter={d => new Date(d).toLocaleDateString('en-IN')} formatter={(v: number) => [formatCurrency(v), 'Cumulative P&L']} />
                        <Area type="monotone" dataKey="cumulativePnL" stroke="var(--color-bullish)" strokeWidth={2} fillOpacity={1} fill="url(#pnlGradient)" />
                      </AreaChart>
                    </ResponsiveContainer>
                  </CardBody>
                </Card>

                {/* Win/Loss Distribution Mini */}
                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <BarChart2 className="h-4 w-4 text-primary" />
                      Win/Loss Distribution
                    </CardTitle>
                  </CardHeader>
                  <CardBody className="p-0 px-lg pb-lg h-[300px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={winLossData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }} layout="vertical">
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" horizontal={false} />
                        <XAxis type="number" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} />
                        <YAxis type="category" dataKey="range" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} width={100} />
                        <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} formatter={(v: number, name: string) => [name === 'count' ? v : formatCurrency(v), name === 'count' ? 'Trades' : 'Total P&L']} />
                        <Legend />
                        <Bar dataKey="count" fill="var(--color-bullish)" name="Trades" radius={[0, 4, 4, 0]} barSize={16} />
                        <Bar dataKey="totalPnL" fill="var(--color-info)" name="P&L" radius={[0, 4, 4, 0]} barSize={16} />
                      </BarChart>
                    </ResponsiveContainer>
                  </CardBody>
                </Card>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-lg">
                {/* Sector Exposure Mini */}
                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <PieChart className="h-4 w-4 text-primary" />
                      Sector Exposure (by |P&L|)
                    </CardTitle>
                  </CardHeader>
                  <CardBody className="p-0 px-lg pb-lg h-[300px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <RechartsPieChart>
                        <Pie
                          data={exposureData}
                          cx="50%"
                          cy="50%"
                          innerRadius={60}
                          outerRadius={100}
                          fill="var(--color-primary)"
                          dataKey="value"
                          nameKey="sector"
                          label={({ sector, percent }) => `${sector} ${(percent * 100).toFixed(0)}%`}
                          labelLine={false}
                        >
                          {exposureData.map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={entry.color} />
                          ))}
                        </Pie>
                        <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} formatter={(v: number) => [formatCurrency(v), 'Exposure']} />
                        <Legend />
                      </RechartsPieChart>
                    </ResponsiveContainer>
                  </CardBody>
                </Card>

                {/* Drawdown Mini */}
                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <TrendingDown className="h-4 w-4 text-destructive" />
                      Drawdown
                    </CardTitle>
                  </CardHeader>
                  <CardBody className="p-0 px-lg pb-lg h-[300px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={drawdownData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                        <defs>
                          <linearGradient id="ddGradient" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="var(--color-destructive)" stopOpacity={0.3} />
                            <stop offset="95%" stopColor="var(--color-destructive)" stopOpacity={0} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" vertical={false} />
                        <XAxis dataKey="date" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} interval="preserveStartEnd" />
                        <YAxis tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} tickFormatter={v => formatCurrency(v).replace('₹', '').replace('Cr', '').trim()} width={60} reversed />
                        <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} labelFormatter={d => new Date(d).toLocaleDateString('en-IN')} formatter={(v: number) => [formatCurrency(v), 'Drawdown']} />
                        <Area type="monotone" dataKey="drawdown" stroke="var(--color-destructive)" strokeWidth={2} fillOpacity={1} fill="url(#ddGradient)" />
                      </AreaChart>
                    </ResponsiveContainer>
                  </CardBody>
                </Card>
              </div>

              {/* Detailed Metrics Grid */}
              <Card className="card-dashboard">
                <CardHeader className="p-0 pb-lg px-lg">
                  <CardTitle className="text-base font-semibold flex items-center gap-sm">
                    <Target className="h-4 w-4 text-primary" />
                    Detailed Performance Metrics
                  </CardTitle>
                </CardHeader>
                <CardBody className="p-0 px-lg pb-lg">
                  <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-8 gap-md">
                    <MetricDetail label="Gross Profit" value={formatCurrency(grossProfit)} color="text-bullish" icon={TrendingUp} />
                    <MetricDetail label="Gross Loss" value={formatCurrency(-grossLoss)} color="text-destructive" icon={TrendingDown} />
                    <MetricDetail label="Avg Win" value={formatCurrency(avgWin)} color="text-bullish" icon={TrendingUp} />
                    <MetricDetail label="Avg Loss" value={formatCurrency(-avgLoss)} color="text-destructive" icon={TrendingDown} />
                    <MetricDetail label="Avg Win %" value={formatPercent(avgWinPct)} color="text-bullish" icon={TrendingUp} />
                    <MetricDetail label="Avg Loss %" value={formatPercent(-avgLossPct)} color="text-destructive" icon={TrendingDown} />
                    <MetricDetail label="Largest Win" value={formatCurrency(Math.max(...filteredTrades.filter(t => t.pnl > 0).map(t => t.pnl), 0))} color="text-bullish" icon={TrendingUp} />
                    <MetricDetail label="Largest Loss" value={formatCurrency(Math.min(...filteredTrades.filter(t => t.pnl <= 0).map(t => t.pnl), 0))} color="text-destructive" icon={TrendingDown} />
                  </div>
                </CardBody>
              </Card>
            </div>
          )}

          {/* P&L Curve Tab */}
          {activeTab === 'pnl' && (
            <div id="panel-pnl" role="tabpanel" aria-labelledby="pnl-tab" className="space-y-lg">
              <Card className="card-dashboard">
                <CardHeader className="p-0 pb-lg px-lg">
                  <CardTitle className="text-base font-semibold flex items-center gap-sm">
                    <LucideLineChart className="h-4 w-4 text-primary" />
                    Cumulative P&L Curve
                  </CardTitle>
                </CardHeader>
                <CardBody className="p-0 px-lg pb-lg h-[500px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={pnlData} margin={{ top: 10, right: 30, left: 0, bottom: 0 }}>
                      <defs>
                        <linearGradient id="pnlGradientFull" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="var(--color-bullish)" stopOpacity={0.3} />
                          <stop offset="95%" stopColor="var(--color-bullish)" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" vertical={false} />
                      <XAxis dataKey="date" tick={{ fontSize: 12, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} interval="preserveStartEnd" />
                      <YAxis tick={{ fontSize: 12, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} tickFormatter={v => formatCurrency(v)} width={80} />
                      <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} labelFormatter={d => new Date(d).toLocaleDateString('en-IN')} formatter={(v: number) => [formatCurrency(v), 'Cumulative P&L']} />
                      <Legend />
                      <Area type="monotone" dataKey="cumulativePnL" stroke="var(--color-bullish)" strokeWidth={2} fillOpacity={1} fill="url(#pnlGradientFull)" name="Cumulative P&L" />
                      <Area type="monotone" dataKey="dailyPnL" stroke="var(--color-info)" strokeWidth={1.5} fillOpacity={0.1} fill="var(--color-info)" name="Daily P&L" />
                    </AreaChart>
                  </ResponsiveContainer>
                </CardBody>
              </Card>

              <Card className="card-dashboard">
                <CardHeader className="p-0 pb-lg px-lg">
                  <CardTitle className="text-base font-semibold flex items-center gap-sm">
                    <BarChart2 className="h-4 w-4 text-primary" />
                    Daily P&L Bars
                  </CardTitle>
                </CardHeader>
                <CardBody className="p-0 px-lg pb-lg h-[300px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={pnlData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" vertical={false} />
                      <XAxis dataKey="date" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} interval="preserveStartEnd" />
                      <YAxis tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} tickFormatter={v => formatCurrency(v)} width={60} />
                      <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} labelFormatter={d => new Date(d).toLocaleDateString('en-IN')} formatter={(v: number) => [formatCurrency(v), 'Daily P&L']} />
                      <Bar dataKey="dailyPnL" name="Daily P&L" radius={[4, 4, 0, 0]}>
                        {pnlData.map((entry, index) => (
                          <Cell key={`cell-${index}`} fill={entry.dailyPnL >= 0 ? 'var(--color-bullish)' : 'var(--color-destructive)'} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </CardBody>
              </Card>
            </div>
          )}

          {/* Win/Loss Distribution Tab */}
          {activeTab === 'distribution' && (
            <div id="panel-distribution" role="tabpanel" aria-labelledby="distribution-tab" className="space-y-lg">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-lg">
                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <BarChart2 className="h-4 w-4 text-primary" />
                      Win/Loss Distribution (Count)
                    </CardTitle>
                  </CardHeader>
                  <CardBody className="p-0 px-lg pb-lg h-[400px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={winLossData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }} layout="vertical">
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" horizontal={false} />
                        <XAxis type="number" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} />
                        <YAxis type="category" dataKey="range" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} width={100} />
                        <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} formatter={(v: number) => [v, 'Trades']} />
                        <Bar dataKey="count" fill="var(--color-primary)" name="Trades" radius={[0, 4, 4, 0]} barSize={24} />
                      </BarChart>
                    </ResponsiveContainer>
                  </CardBody>
                </Card>

                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <BarChart2 className="h-4 w-4 text-primary" />
                      P&L by Return Range
                    </CardTitle>
                  </CardHeader>
                  <CardBody className="p-0 px-lg pb-lg h-[400px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={winLossData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }} layout="vertical">
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" horizontal={false} />
                        <XAxis type="number" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} tickFormatter={v => formatCurrency(v)} />
                        <YAxis type="category" dataKey="range" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} width={100} />
                        <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} formatter={(v: number) => [formatCurrency(v), 'Total P&L']} />
                        <Bar dataKey="totalPnL" name="Total P&L" radius={[0, 4, 4, 0]} barSize={24}>
                          {winLossData.map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={entry.totalPnL >= 0 ? 'var(--color-bullish)' : 'var(--color-destructive)'} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </CardBody>
                </Card>
              </div>

              <Card className="card-dashboard">
                <CardHeader className="p-0 pb-lg px-lg">
                  <CardTitle className="text-base font-semibold flex items-center gap-sm">
                    <Target className="h-4 w-4 text-primary" />
                    Distribution Summary
                  </CardTitle>
                </CardHeader>
                <CardBody className="p-0 px-lg pb-lg">
                  <ResearchTableRegion label="Distribution summary, scroll for more columns">
                    <table className="w-full text-sm" aria-label="Distribution summary">
                      <thead>
                        <tr className="border-b border-border bg-muted/30">
                          <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Return Range</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Trade Count</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Total P&L</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Avg P&L/Trade</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">% of Trades</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/50">
                        {winLossData.map((entry, index) => (
                          <tr key={entry.range} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                            <td className="px-4 py-3 font-mono text-sm text-foreground">{entry.range}</td>
                            <td className="px-4 py-3 text-right tabular-nums text-foreground">{entry.count}</td>
                            <td className="px-4 py-3 text-right tabular-nums text-sm" style={{ color: entry.totalPnL >= 0 ? 'var(--color-bullish)' : 'var(--color-destructive)' }}>
                              {entry.totalPnL >= 0 ? '+' : ''}{formatCurrency(entry.totalPnL)}
                            </td>
                            <td className="px-4 py-3 text-right tabular-nums text-sm" style={{ color: entry.count > 0 && entry.totalPnL / entry.count >= 0 ? 'var(--color-bullish)' : 'var(--color-destructive)' }}>
                              {entry.count > 0 ? (entry.totalPnL / entry.count >= 0 ? '+' : '') + formatCurrency(entry.totalPnL / entry.count) : '—'}
                            </td>
                            <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">
                              {totalTrades > 0 ? ((entry.count / totalTrades) * 100).toFixed(1) + '%' : '0%'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </ResearchTableRegion>
                </CardBody>
              </Card>
            </div>
          )}

          {/* Sector Exposure Tab */}
          {activeTab === 'exposure' && (
            <div id="panel-exposure" role="tabpanel" aria-labelledby="exposure-tab" className="space-y-lg">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-lg">
                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <PieChart className="h-4 w-4 text-primary" />
                      Sector Exposure by |P&L|
                    </CardTitle>
                  </CardHeader>
                  <CardBody className="p-0 px-lg pb-lg h-[450px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <RechartsPieChart>
                        <Pie
                          data={exposureData}
                          cx="50%"
                          cy="50%"
                          innerRadius={60}
                          outerRadius={130}
                          fill="var(--color-primary)"
                          dataKey="value"
                          nameKey="sector"
                          label={({ sector, percent }) => `${sector} ${(percent * 100).toFixed(1)}%`}
                          labelLine={false}
                        >
                          {exposureData.map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={entry.color} />
                          ))}
                        </Pie>
                        <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} formatter={(v: number) => [formatCurrency(v), 'Exposure']} />
                        <Legend />
                      </RechartsPieChart>
                    </ResponsiveContainer>
                  </CardBody>
                </Card>

                <Card className="card-dashboard">
                  <CardHeader className="p-0 pb-lg px-lg">
                    <CardTitle className="text-base font-semibold flex items-center gap-sm">
                      <BarChart2 className="h-4 w-4 text-primary" />
                      Sector Exposure (Bar)
                    </CardTitle>
                  </CardHeader>
                  <CardBody className="p-0 px-lg pb-lg h-[450px]">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={exposureData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }} layout="vertical">
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" horizontal={false} />
                        <XAxis type="number" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} tickFormatter={v => formatCurrency(v)} />
                        <YAxis type="category" dataKey="sector" tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} width={140} />
                        <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} formatter={(v: number) => [formatCurrency(v), 'Exposure']} />
                        <Bar dataKey="value" name="Exposure" radius={[0, 4, 4, 0]} barSize={28}>
                          {exposureData.map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={entry.color} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </CardBody>
                </Card>
              </div>

              <Card className="card-dashboard">
                <CardHeader className="p-0 pb-lg px-lg">
                  <CardTitle className="text-base font-semibold flex items-center gap-sm">
                    <Target className="h-4 w-4 text-primary" />
                    Exposure Details
                  </CardTitle>
                </CardHeader>
                <CardBody className="p-0 px-lg pb-lg">
                  <ResearchTableRegion label="Exposure details, scroll for more columns">
                    <table className="w-full text-sm" aria-label="Exposure details">
                      <thead>
                        <tr className="border-b border-border bg-muted/30">
                          <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Sector</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Exposure</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">% of Total</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Trades</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/50">
                        {exposureData.map((entry, index) => {
                          const sectorTrades = filteredTrades.filter(t => {
                            const sectors: Record<string, string> = {
                              RELIANCE: 'Energy', TCS: 'IT', INFY: 'IT', HDFCBANK: 'Banking',
                              ICICIBANK: 'Banking', HINDUNILVR: 'FMCG', ITC: 'FMCG',
                              SBIN: 'Banking', BHARTIARTL: 'Telecom', KOTAKBANK: 'Banking',
                              LT: 'Capital Goods', AXISBANK: 'Banking', BAJFINANCE: 'Financial Services',
                              ASIANPAINT: 'Consumer Durables', MARUTI: 'Auto', SUNPHARMA: 'Pharma',
                              TITAN: 'Consumer Durables', ULTRACEMCO: 'Cement', NESTLEIND: 'FMCG',
                              POWERGRID: 'Power', NTPC: 'Power', ONGC: 'Energy',
                              COALINDIA: 'Metals & Mining', TATASTEEL: 'Metals & Mining', JSWSTEEL: 'Metals & Mining',
                            };
                            return sectors[t.symbol] === entry.sector;
                          });
                          const totalExposure = exposureData.reduce((sum, e) => sum + e.value, 0);
                          return (
                            <tr key={entry.sector} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                              <td className="px-4 py-3">
                                <div className="flex items-center gap-sm">
                                  <span className="w-3 h-3 rounded" style={{ backgroundColor: entry.color }} />
                                  <span className="font-medium text-foreground">{entry.sector}</span>
                                </div>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-foreground">{formatCurrency(entry.value)}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-foreground">{totalExposure > 0 ? ((entry.value / totalExposure) * 100).toFixed(1) + '%' : '0%'}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-muted-foreground">{sectorTrades.length}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </ResearchTableRegion>
                </CardBody>
              </Card>
            </div>
          )}

          {/* Drawdown Tab */}
          {activeTab === 'drawdown' && (
            <div id="panel-drawdown" role="tabpanel" aria-labelledby="drawdown-tab" className="space-y-lg">
              <Card className="card-dashboard">
                <CardHeader className="p-0 pb-lg px-lg">
                  <CardTitle className="text-base font-semibold flex items-center gap-sm">
                    <TrendingDown className="h-4 w-4 text-destructive" />
                    Drawdown Analysis
                  </CardTitle>
                </CardHeader>
                <CardBody className="p-0 px-lg pb-lg h-[500px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={drawdownData} margin={{ top: 10, right: 30, left: 0, bottom: 0 }}>
                      <defs>
                        <linearGradient id="ddGradientFull" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="var(--color-destructive)" stopOpacity={0.3} />
                          <stop offset="95%" stopColor="var(--color-destructive)" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--color-chart-grid)" vertical={false} />
                      <XAxis dataKey="date" tick={{ fontSize: 12, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={{ stroke: 'var(--color-border)' }} interval="preserveStartEnd" />
                      <YAxis tick={{ fontSize: 12, fill: 'var(--color-muted-foreground)' }} tickLine={false} axisLine={false} tickFormatter={v => formatCurrency(v)} width={80} reversed />
                      <Tooltip contentStyle={{ backgroundColor: 'var(--color-card)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }} labelFormatter={d => new Date(d).toLocaleDateString('en-IN')} formatter={(v: number) => [formatCurrency(v), 'Drawdown']} />
                      <Legend />
                      <Area type="monotone" dataKey="drawdown" stroke="var(--color-destructive)" strokeWidth={2} fillOpacity={1} fill="url(#ddGradientFull)" name="Drawdown" />
                      <Area type="monotone" dataKey="peak" stroke="var(--color-bullish)" strokeWidth={1.5} strokeDasharray="5 5" fill="none" name="Peak Equity" />
                    </AreaChart>
                  </ResponsiveContainer>
                </CardBody>
              </Card>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-md">
                <Card className="card-dashboard">
                  <CardBody className="p-lg text-center">
                    <div className="flex items-center justify-center gap-sm mb-sm">
                      <TrendingDown className="h-5 w-5 text-destructive" />
                      <span className="text-xs text-muted-foreground uppercase tracking-wide">Max Drawdown</span>
                    </div>
                    <div className="font-bold font-mono text-2xl text-destructive">{formatCurrency(maxDrawdown)}</div>
                    <div className="text-sm text-muted-foreground mt-xs">Peak to Valley</div>
                  </CardBody>
                </Card>
                <Card className="card-dashboard">
                  <CardBody className="p-lg text-center">
                    <div className="flex items-center justify-center gap-sm mb-sm">
                      <Activity className="h-5 w-5 text-warning" />
                      <span className="text-xs text-muted-foreground uppercase tracking-wide">Current Drawdown</span>
                    </div>
                    <div className="font-bold font-mono text-2xl text-destructive">{formatCurrency(drawdownData[drawdownData.length - 1]?.drawdown || 0)}</div>
                    <div className="text-sm text-muted-foreground mt-xs">From Last Peak</div>
                  </CardBody>
                </Card>
                <Card className="card-dashboard">
                  <CardBody className="p-lg text-center">
                    <div className="flex items-center justify-center gap-sm mb-sm">
                      <Target className="h-5 w-5 text-info" />
                      <span className="text-xs text-muted-foreground uppercase tracking-wide">Recovery Factor</span>
                    </div>
                    <div className="font-bold font-mono text-2xl text-info">
                      {maxDrawdown > 0 && totalPnL > 0 ? (totalPnL / maxDrawdown).toFixed(2) : 'N/A'}
                    </div>
                    <div className="text-sm text-muted-foreground mt-xs">Net Profit / Max DD</div>
                  </CardBody>
                </Card>
              </div>

              <Card className="card-dashboard">
                <CardHeader className="p-0 pb-lg px-lg">
                  <CardTitle className="text-base font-semibold flex items-center gap-sm">
                    <Target className="h-4 w-4 text-primary" />
                    Drawdown Periods
                  </CardTitle>
                </CardHeader>
                <CardBody className="p-0 px-lg pb-lg">
                  <ResearchTableRegion label="Drawdown periods, scroll for more columns">
                    <table className="w-full text-sm" aria-label="Drawdown periods">
                      <thead>
                        <tr className="border-b border-border bg-muted/30">
                          <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Peak Date</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Valley Date</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Peak Value</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Valley Value</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Drawdown</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Duration</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/50">
                        {/* Simplified drawdown periods */}
                        {drawdownData.filter((d, i) => d.drawdown > 0 && (i === 0 || drawdownData[i - 1].drawdown === 0)).slice(0, 10).map((period, index) => {
                          const valleyIdx = drawdownData.findIndex((d, i) => i > drawdownData.indexOf(period) && d.drawdown === 0);
                          const valley = valleyIdx > 0 ? drawdownData[valleyIdx] : drawdownData[drawdownData.length - 1];
                          const peakDate = new Date(period.date);
                          const valleyDate = new Date(valley.date);
                          const durationDays = Math.ceil((valleyDate.getTime() - peakDate.getTime()) / (1000 * 60 * 60 * 24));
                          return (
                            <tr key={period.date} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                              <td className="px-4 py-3 font-mono text-sm text-foreground">{peakDate.toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{valleyDate.toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatCurrency(period.peak)}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatCurrency(valley.valley)}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm text-destructive">{formatCurrency(period.drawdown)}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{durationDays}d</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </ResearchTableRegion>
                </CardBody>
              </Card>
            </div>
          )}
        </>
      )}

      {/* Empty State */}
      {!error && !isLoading && filteredTrades.length === 0 && (
        <Card className="card-dashboard">
          <CardBody className="p-lg flex flex-col items-center justify-center py-16 text-center">
            <BarChart2 className="h-16 w-16 text-muted-foreground/30 mb-md" aria-hidden="true" />
            <h3 className="text-lg font-semibold text-foreground mb-sm">No Data for Selected Range</h3>
            <p className="text-muted-foreground text-sm max-w-md">
              No trades found for the selected date range. Try expanding the date range or check back later.
            </p>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

function KPICard({ title, value, icon: Icon, color }: { title: string; value: string | number; icon: typeof Activity; color: string }) {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg text-center">
        <div className="flex items-center justify-center gap-sm mb-sm">
          <Icon className={cn('h-5 w-5', color)} aria-hidden="true" />
          <span className="text-xs text-muted-foreground uppercase tracking-wide">{title}</span>
        </div>
        <div className="font-bold font-mono text-lg text-foreground">{value}</div>
      </CardBody>
    </Card>
  );
}

function MetricDetail({ label, value, color, icon: Icon }: { label: string; value: string; color: string; icon: typeof TrendingUp }) {
  return (
    <div className="p-md bg-muted/30 rounded-lg border border-border/50">
      <div className="flex items-center justify-center gap-sm mb-xs">
        <Icon className={cn('h-4 w-4', color)} aria-hidden="true" />
        <span className="text-xs text-muted-foreground uppercase tracking-wide">{label}</span>
      </div>
      <div className={cn('font-mono font-semibold text-sm', color)}>{value}</div>
    </div>
  );
}

export default Analysis;