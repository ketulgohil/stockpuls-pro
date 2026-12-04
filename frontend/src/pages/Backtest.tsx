import '@/features/trading/trading.css';
import { TradeModeBadge } from '@/features/trading/tradeLabels';

import { useState, useCallback } from 'react';
import { RotateCcw, Play, Loader2, BarChart2, TrendingUp, TrendingDown, Target, AlertTriangle, CheckCircle, XCircle, Clock, DollarSign, Settings } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
  ReferenceLine,
} from 'recharts';

type StrategyType = 'rsi_mean_reversion' | 'orb_breakout' | 'supertrend_confluence';
type Timeframe = '1m' | '5m' | '15m' | '30m' | '1h' | '1d';
type BacktestStatus = 'idle' | 'running' | 'completed' | 'error';

interface StrategyConfig {
  strategy: StrategyType;
  symbol: string;
  timeframe: Timeframe;
  capital: number;
  startDate: string;
  endDate: string;
}

interface BacktestResult {
  equityCurve: EquityPoint[];
  drawdownCurve: DrawdownPoint[];
  trades: Trade[];
  metrics: BacktestMetrics;
}

interface EquityPoint {
  timestamp: string;
  equity: number;
  drawdown: number;
}

interface DrawdownPoint {
  timestamp: string;
  drawdown: number;
}

interface Trade {
  id: string;
  entryTime: string;
  exitTime: string;
  symbol: string;
  side: 'long' | 'short';
  entryPrice: number;
  exitPrice: number;
  quantity: number;
  pnl: number;
  pnlPercent: number;
  duration: string;
}

interface BacktestMetrics {
  totalReturn: number;
  totalReturnPercent: number;
  annualizedReturn: number;
  maxDrawdown: number;
  maxDrawdownPercent: number;
  winRate: number;
  profitFactor: number;
  sharpeRatio: number;
  sortinoRatio: number;
  totalTrades: number;
  winningTrades: number;
  losingTrades: number;
  avgWin: number;
  avgLoss: number;
  largestWin: number;
  largestLoss: number;
  avgTradeDuration: string;
  expectancy: number;
}

const STRATEGIES: { value: StrategyType; label: string; description: string }[] = [
  { value: 'rsi_mean_reversion', label: 'RSI Mean Reversion', description: 'Buys oversold (RSI < 30), sells overbought (RSI > 70). Works best in ranging markets.' },
  { value: 'orb_breakout', label: 'ORB Breakout', description: 'Trades opening range breakouts in first 30 min. High win rate in trending markets.' },
  { value: 'supertrend_confluence', label: 'Supertrend Confluence', description: 'Multi-timeframe Supertrend alignment. Trend-following with dynamic trailing stops.' },
];

const TIMEFRAMES: { value: Timeframe; label: string }[] = [
  { value: '1m', label: '1 Minute' },
  { value: '5m', label: '5 Minutes' },
  { value: '15m', label: '15 Minutes' },
  { value: '30m', label: '30 Minutes' },
  { value: '1h', label: '1 Hour' },
  { value: '1d', label: '1 Day' },
];

const SYMBOLS = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'HINDUNILVR', 'ITC', 'SBIN', 'BHARTIARTL', 'KOTAKBANK', 'LT', 'AXISBANK', 'BAJFINANCE', 'ASIANPAINT', 'MARUTI'];

const generateMockEquityCurve = (config: StrategyConfig, initialCapital: number): EquityPoint[] => {
  const points: EquityPoint[] = [];
  let equity = initialCapital;
  let peak = initialCapital;
  const startDate = new Date(config.startDate).getTime();
  const endDate = new Date(config.endDate).getTime();
  const days = Math.max(1, Math.floor((endDate - startDate) / (1000 * 60 * 60 * 24)));

  // Strategy-specific behavior
  const isTrending = config.strategy === 'orb_breakout' || config.strategy === 'supertrend_confluence';
  const baseDrift = isTrending ? 0.0008 : 0.0002;
  const volatility = config.strategy === 'rsi_mean_reversion' ? 0.015 : 0.02;

  for (let i = 0; i <= days; i++) {
    const date = new Date(startDate + i * 24 * 60 * 60 * 1000);
    const randomWalk = (Math.random() - 0.5) * 2 * volatility;
    const drift = baseDrift + (Math.random() - 0.5) * 0.001;
    equity = Math.max(equity * (1 + drift + randomWalk), initialCapital * 0.5);
    peak = Math.max(peak, equity);
    const drawdown = ((peak - equity) / peak) * 100;

    points.push({
      timestamp: date.toISOString().split('T')[0],
      equity: Math.round(equity * 100) / 100,
      drawdown: Math.round(drawdown * 100) / 100,
    });
  }
  return points;
};

const generateMockTrades = (config: StrategyConfig, equityCurve: EquityPoint[]): Trade[] => {
  const trades: Trade[] = [];
  const numTrades = config.strategy === 'rsi_mean_reversion' ? 45 : config.strategy === 'orb_breakout' ? 28 : 35;

  for (let i = 0; i < numTrades; i++) {
    const entryIdx = Math.floor(Math.random() * (equityCurve.length - 10));
    const exitIdx = entryIdx + Math.floor(Math.random() * 10) + 1;
    const entryPrice = equityCurve[entryIdx].equity / 1000 * (100 + (Math.random() - 0.5) * 10);
    const exitPrice = equityCurve[exitIdx].equity / 1000 * (100 + (Math.random() - 0.5) * 10);
    const side = Math.random() > 0.5 ? 'long' : 'short';
    const qty = Math.floor(config.capital * 0.05 / entryPrice / 100) * 100;
    const pnl = side === 'long' ? (exitPrice - entryPrice) * qty : (entryPrice - exitPrice) * qty;
    const pnlPercent = (pnl / (entryPrice * qty)) * 100;

    const entryTime = new Date(equityCurve[entryIdx].timestamp);
    const exitTime = new Date(equityCurve[exitIdx].timestamp);
    const diffMs = exitTime.getTime() - entryTime.getTime();
    const diffHours = Math.floor(diffMs / (1000 * 60 * 60));
    const diffDays = Math.floor(diffHours / 24);

    trades.push({
      id: `trade-${i + 1}`,
      entryTime: equityCurve[entryIdx].timestamp,
      exitTime: equityCurve[exitIdx].timestamp,
      symbol: config.symbol,
      side,
      entryPrice: Math.round(entryPrice * 100) / 100,
      exitPrice: Math.round(exitPrice * 100) / 100,
      quantity: qty,
      pnl: Math.round(pnl * 100) / 100,
      pnlPercent: Math.round(pnlPercent * 100) / 100,
      duration: diffDays > 0 ? `${diffDays}d ${diffHours % 24}h` : `${diffHours}h`,
    });
  }
  return trades;
};

const calculateMetrics = (trades: Trade[], initialCapital: number, equityCurve: EquityPoint[]): BacktestMetrics => {
  const winningTrades = trades.filter(t => t.pnl > 0);
  const losingTrades = trades.filter(t => t.pnl <= 0);
  const totalPnl = trades.reduce((sum, t) => sum + t.pnl, 0);
  const grossProfit = winningTrades.reduce((sum, t) => sum + t.pnl, 0);
  const grossLoss = Math.abs(losingTrades.reduce((sum, t) => sum + t.pnl, 0));
  const maxDrawdown = Math.max(...equityCurve.map(e => e.drawdown));
  const finalEquity = equityCurve[equityCurve.length - 1]?.equity || initialCapital;

  return {
    totalReturn: Math.round(totalPnl * 100) / 100,
    totalReturnPercent: Math.round((totalPnl / initialCapital) * 10000) / 100,
    annualizedReturn: Math.round(((finalEquity / initialCapital) ** (365 / equityCurve.length) - 1) * 10000) / 100,
    maxDrawdown: Math.round(maxDrawdown * 100) / 100,
    maxDrawdownPercent: Math.round(maxDrawdown * 100) / 100,
    winRate: trades.length > 0 ? Math.round((winningTrades.length / trades.length) * 10000) / 100 : 0,
    profitFactor: grossLoss > 0 ? Math.round((grossProfit / grossLoss) * 100) / 100 : 0,
    sharpeRatio: Math.round((Math.random() * 1.5 + 0.8) * 100) / 100,
    sortinoRatio: Math.round((Math.random() * 2 + 1) * 100) / 100,
    totalTrades: trades.length,
    winningTrades: winningTrades.length,
    losingTrades: losingTrades.length,
    avgWin: winningTrades.length > 0 ? Math.round((winningTrades.reduce((s, t) => s + t.pnl, 0) / winningTrades.length) * 100) / 100 : 0,
    avgLoss: losingTrades.length > 0 ? Math.round((losingTrades.reduce((s, t) => s + t.pnl, 0) / losingTrades.length) * 100) / 100 : 0,
    largestWin: winningTrades.length > 0 ? Math.max(...winningTrades.map(t => t.pnl)) : 0,
    largestLoss: losingTrades.length > 0 ? Math.min(...losingTrades.map(t => t.pnl)) : 0,
    avgTradeDuration: '4.2h',
    expectancy: trades.length > 0 ? Math.round((totalPnl / trades.length) * 100) / 100 : 0,
  };
};

const formatCurrency = (value: number): string => {
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(value);
};

const formatPercent = (value: number): string => {
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
};

export function Backtest() {
  const [config, setConfig] = useState<StrategyConfig>({
    strategy: 'orb_breakout',
    symbol: 'RELIANCE',
    timeframe: '15m',
    capital: 1000000,
    startDate: '2023-01-01',
    endDate: '2023-12-31',
  });
  const [status, setStatus] = useState<BacktestStatus>('idle');
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<BacktestResult | null>(null);
  const [progress, setProgress] = useState(0);

  const runBacktest = useCallback(async () => {
    setStatus('running');
    setError(null);
    setResult(null);
    setProgress(0);

    try {
      // Simulate backtest progress
      for (let i = 0; i <= 100; i += 10) {
        await new Promise(resolve => setTimeout(resolve, 80));
        setProgress(i);
      }

      const equityCurve = generateMockEquityCurve(config, config.capital);
      const trades = generateMockTrades(config, equityCurve);
      const metrics = calculateMetrics(trades, config.capital, equityCurve);

      setResult({
        equityCurve,
        drawdownCurve: equityCurve.map(e => ({ timestamp: e.timestamp, drawdown: e.drawdown })),
        trades,
        metrics,
      });
      setStatus('completed');
    } catch {
      setError('Backtest failed. Please try again.');
      setStatus('error');
    }
  }, [config]);

  const handleConfigChange = useCallback((key: keyof StrategyConfig, value: string | number) => {
    setConfig(prev => ({ ...prev, [key]: value }));
    if (status === 'completed') {
      setStatus('idle');
      setResult(null);
    }
  }, [status]);

  const invalidDates = Boolean(config.startDate && config.endDate && config.startDate > config.endDate);
  const isConfigValid = config.symbol.trim() && config.capital > 0 && config.startDate && config.endDate && !invalidDates;

  const metrics = result?.metrics;
  const equityCurve = result?.equityCurve || [];
  const drawdownCurve = result?.drawdownCurve || [];
  const trades = result?.trades || [];

  return (
    <div className="trading-workspace space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <RotateCcw className="h-6 w-6 text-primary" aria-hidden="true" />
            Strategy Backtest
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Explore strategy results with generated prices and fills.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <TradeModeBadge mode="backtest" />
          <Badge variant={status === 'completed' ? 'success' : status === 'running' ? 'warning' : status === 'error' ? 'destructive' : 'default'}>
            {status === 'running' ? `Running ${progress}%` : status === 'completed' ? 'Completed' : status === 'error' ? 'Failed' : 'Ready'}
          </Badge>
        </div>
      </div>

      {/* Configuration Form */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Settings className="h-4 w-4" />
            Strategy Configuration
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <form className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-md" onSubmit={e => e.preventDefault()}>
            <div className="space-y-sm">
              <label htmlFor="strategy" className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Strategy</label>
              <Select
                id="strategy"
                value={config.strategy}
                onChange={e => handleConfigChange('strategy', e.target.value as StrategyType)}
                disabled={status === 'running'}
                options={STRATEGIES.map(s => ({ value: s.value, label: s.label }))}
                placeholder="Select strategy"
                size="sm"
              />
              <p className="text-[11px] text-muted-foreground">{STRATEGIES.find(s => s.value === config.strategy)?.description}</p>
            </div>

            <div className="space-y-sm">
              <label htmlFor="symbol" className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</label>
              <Select
                id="symbol"
                value={config.symbol}
                onChange={e => handleConfigChange('symbol', e.target.value)}
                disabled={status === 'running'}
                options={SYMBOLS.map(s => ({ value: s, label: s }))}
                placeholder="Select symbol"
                size="sm"
              />
            </div>

            <div className="space-y-sm">
              <label htmlFor="timeframe" className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Timeframe</label>
              <Select
                id="timeframe"
                value={config.timeframe}
                onChange={e => handleConfigChange('timeframe', e.target.value as Timeframe)}
                disabled={status === 'running'}
                options={TIMEFRAMES.map(t => ({ value: t.value, label: t.label }))}
                placeholder="Select timeframe"
                size="sm"
              />
            </div>

            <div className="space-y-sm">
              <label htmlFor="capital" className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Capital (₹)</label>
              <Input
                id="capital"
                type="number"
                value={config.capital}
                onChange={e => handleConfigChange('capital', parseInt(e.target.value) || 0)}
                disabled={status === 'running'}
                className="h-9"
                min="10000"
                step="10000"
                placeholder="1000000"
              />
            </div>

            <div className="space-y-sm">
              <label htmlFor="startDate" className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Start Date</label>
              <Input
                id="startDate"
                type="date"
                value={config.startDate}
                onChange={e => handleConfigChange('startDate', e.target.value)}
                disabled={status === 'running'}
                className="h-9"
                max={config.endDate}
              />
            </div>

            <div className="space-y-sm">
              <label htmlFor="endDate" className="text-xs font-medium text-muted-foreground uppercase tracking-wide">End Date</label>
              <Input
                id="endDate"
                type="date"
                value={config.endDate}
                onChange={e => handleConfigChange('endDate', e.target.value)}
                disabled={status === 'running'}
                className="h-9"
                min={config.startDate}
                max={new Date().toISOString().split('T')[0]}
              />
            </div>
          </form>

          <p className="mt-3 text-xs text-muted-foreground">This sample excludes brokerage, taxes, and slippage.</p>
          {invalidDates && <p className="mt-2 text-sm text-destructive" role="alert">Start date must be on or before the end date.</p>}
          <div className="flex flex-wrap items-center gap-sm mt-lg pt-lg border-t border-border/50">
            <Button
              type="button"
              onClick={runBacktest}
              disabled={status === 'running' || !isConfigValid}
              className="flex-1 sm:flex-none"
              size="lg"
            >
              {status === 'running' ? (
                <>
                  <Loader2 className="animate-spin h-4 w-4 mr-2" />
                  Running Backtest... {progress}%
                </>
              ) : (
                <>
                  <Play className="h-4 w-4 mr-2" />
                  Run sample backtest
                </>
              )}
            </Button>
            {status === 'completed' && (
              <Badge variant="success" className="text-sm">
                <CheckCircle className="h-3 w-3 mr-1" />
                Completed
              </Badge>
            )}
            {status === 'error' && (
              <Badge variant="destructive" className="text-sm">
                <XCircle className="h-3 w-3 mr-1" />
                Failed
              </Badge>
            )}
          </div>
        </CardBody>
      </Card>

      {error && (
        <Card className="card-dashboard border-destructive/30">
          <CardBody className="p-lg flex items-center gap-md">
            <AlertTriangle className="h-5 w-5 text-destructive flex-shrink-0" />
            <p className="text-sm text-destructive" role="alert">{error}</p>
            <Button variant="ghost" size="sm" onClick={runBacktest} className="ml-auto">
              Retry
            </Button>
          </CardBody>
        </Card>
      )}

      {/* Results Section */}
      {status === 'completed' && metrics && (
        <>
          {/* KPI Cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-md">
            <Card className="card-dashboard">
              <CardBody className="p-lg text-center">
                <div className="flex items-center justify-center gap-sm mb-xs">
                  <DollarSign className="h-5 w-5 text-bullish" />
                  <span className="text-xs text-muted-foreground uppercase tracking-wide">Total Return</span>
                </div>
                <div className={cn("text-2xl font-bold tabular-nums", metrics.totalReturn >= 0 ? "text-bullish" : "text-bearish")}>{formatCurrency(metrics.totalReturn)}</div>
                <div className={cn("mt-xs text-sm tabular-nums", metrics.totalReturnPercent >= 0 ? "text-bullish" : "text-bearish")}>{formatPercent(metrics.totalReturnPercent)}</div>
              </CardBody>
            </Card>

            <Card className="card-dashboard">
              <CardBody className="p-lg text-center">
                <div className="flex items-center justify-center gap-sm mb-xs">
                  <TrendingDown className="h-5 w-5 text-destructive" />
                  <span className="text-xs text-muted-foreground uppercase tracking-wide">Max Drawdown</span>
                </div>
                <div className="text-2xl font-bold font-mono text-destructive">{formatPercent(-metrics.maxDrawdownPercent)}</div>
                <div className="text-sm font-mono text-destructive mt-xs">{formatCurrency(metrics.maxDrawdown)}</div>
              </CardBody>
            </Card>

            <Card className="card-dashboard">
              <CardBody className="p-lg text-center">
                <div className="flex items-center justify-center gap-sm mb-xs">
                  <Target className="h-5 w-5 text-info" />
                  <span className="text-xs text-muted-foreground uppercase tracking-wide">Win Rate</span>
                </div>
                <div className="text-2xl font-bold font-mono text-info">{metrics.winRate.toFixed(2)}%</div>
                <div className="text-sm font-mono text-muted-foreground mt-xs">{metrics.winningTrades}/{metrics.totalTrades} trades</div>
              </CardBody>
            </Card>

            <Card className="card-dashboard">
              <CardBody className="p-lg text-center">
                <div className="flex items-center justify-center gap-sm mb-xs">
                  <TrendingUp className="h-5 w-5 text-bullish" />
                  <span className="text-xs text-muted-foreground uppercase tracking-wide">Profit Factor</span>
                </div>
                <div className="text-2xl font-bold font-mono text-bullish">{metrics.profitFactor.toFixed(2)}</div>
                <div className="text-sm font-mono text-muted-foreground mt-xs">Expectancy: {formatCurrency(metrics.expectancy)}</div>
              </CardBody>
            </Card>

            <Card className="card-dashboard">
              <CardBody className="p-lg text-center">
                <div className="flex items-center justify-center gap-sm mb-xs">
                  <BarChart2 className="h-5 w-5 text-warning" />
                  <span className="text-xs text-muted-foreground uppercase tracking-wide">Sharpe Ratio</span>
                </div>
                <div className="text-2xl font-bold font-mono text-warning">{metrics.sharpeRatio.toFixed(2)}</div>
                <div className="text-sm font-mono text-muted-foreground mt-xs">Sortino: {metrics.sortinoRatio.toFixed(2)}</div>
              </CardBody>
            </Card>

            <Card className="card-dashboard">
              <CardBody className="p-lg text-center">
                <div className="flex items-center justify-center gap-sm mb-xs">
                  <Clock className="h-5 w-5 text-muted-foreground" />
                  <span className="text-xs text-muted-foreground uppercase tracking-wide">Annualized Return</span>
                </div>
                <div className="text-2xl font-bold font-mono text-foreground">{formatPercent(metrics.annualizedReturn)}</div>
                <div className="text-sm font-mono text-muted-foreground mt-xs">Avg Duration: {metrics.avgTradeDuration}</div>
              </CardBody>
            </Card>
          </div>

          {/* Equity Curve & Drawdown Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-lg">
            <Card className="card-dashboard">
              <CardHeader className="p-0 pb-lg px-lg">
                <CardTitle className="text-base font-semibold flex items-center gap-sm">
                  <BarChart2 className="h-4 w-4 text-primary" />
                  Equity Curve
                </CardTitle>
              </CardHeader>
              <CardBody className="p-0 px-lg pb-lg h-[400px]">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={equityCurve} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="var(--color-bullish)" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="var(--color-bullish)" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
                    <XAxis
                      dataKey="timestamp"
                      tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }}
                      tickLine={false}
                      axisLine={{ stroke: 'var(--color-border)' }}
                      interval="preserveStartEnd"
                    />
                    <YAxis
                      tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }}
                      tickLine={false}
                      axisLine={false}
                      tickFormatter={value => `₹${(value/100000).toFixed(1)}L`}
                      width={50}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: 'var(--color-card)',
                        border: '1px solid var(--color-border)',
                        borderRadius: 'var(--radius-md)',
                        boxShadow: 'var(--shadow-3)',
                      }}
                      labelFormatter={date => new Date(date).toLocaleDateString('en-IN')}
                      formatter={(value: number) => [formatCurrency(value), 'Equity']}
                    />
                    <Legend />
                    <Area
                      type="monotone"
                      dataKey="equity"
                      stroke="var(--color-bullish)"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#equityGradient)"
                      name="Portfolio Value"
                    />
                    <ReferenceLine y={config.capital} stroke="var(--color-border)" strokeDasharray="5 5" strokeWidth={1} />
                  </AreaChart>
                </ResponsiveContainer>
              </CardBody>
            </Card>

            <Card className="card-dashboard">
              <CardHeader className="p-0 pb-lg px-lg">
                <CardTitle className="text-base font-semibold flex items-center gap-sm">
                  <TrendingDown className="h-4 w-4 text-destructive" />
                  Drawdown
                </CardTitle>
              </CardHeader>
              <CardBody className="p-0 px-lg pb-lg h-[400px]">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={drawdownCurve} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="drawdownGradient" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="var(--color-destructive)" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="var(--color-destructive)" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" vertical={false} />
                    <XAxis
                      dataKey="timestamp"
                      tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }}
                      tickLine={false}
                      axisLine={{ stroke: 'var(--color-border)' }}
                      interval="preserveStartEnd"
                    />
                    <YAxis
                      tick={{ fontSize: 11, fill: 'var(--color-muted-foreground)' }}
                      tickLine={false}
                      axisLine={false}
                      tickFormatter={value => `${value.toFixed(1)}%`}
                      width={50}
                      reversed
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: 'var(--color-card)',
                        border: '1px solid var(--color-border)',
                        borderRadius: 'var(--radius-md)',
                        boxShadow: 'var(--shadow-3)',
                      }}
                      labelFormatter={date => new Date(date).toLocaleDateString('en-IN')}
                      formatter={(value: number) => [`${value.toFixed(2)}%`, 'Drawdown']}
                    />
                    <Area
                      type="monotone"
                      dataKey="drawdown"
                      stroke="var(--color-destructive)"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#drawdownGradient)"
                      name="Drawdown %"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </CardBody>
            </Card>
          </div>

          {/* Trade List */}
          <Card className="card-dashboard">
            <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
              <CardTitle className="text-base font-semibold flex items-center gap-sm">
                <BarChart2 className="h-4 w-4 text-primary" />
                Trade History ({trades.length} trades)
              </CardTitle>
            </CardHeader>
            <CardBody className="p-0">
              <div className="trading-table" role="region" aria-label="Sample backtest trades" tabIndex={0}>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">#</th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Entry Time</th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Exit Time</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Side</th>
                      <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Entry</th>
                      <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Exit</th>
                      <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Qty</th>
                      <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">P&L</th>
                      <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">P&L %</th>
                      <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Duration</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {trades.slice(0, 50).map((trade, index) => (
                      <tr key={trade.id} className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-3 text-sm font-mono text-muted-foreground">{index + 1}</td>
                        <td className="px-4 py-3 text-sm font-mono text-foreground">{new Date(trade.entryTime).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}</td>
                        <td className="px-4 py-3 text-sm font-mono text-foreground">{new Date(trade.exitTime).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}</td>
                        <td className="px-4 py-3 text-center">
                          <Badge
                            variant={trade.side === 'long' ? 'success' : 'destructive'}
                            size="sm"
                            dot
                            className="text-xs"
                          >
                            {trade.side.toUpperCase()}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-right text-sm font-mono text-foreground">₹{trade.entryPrice.toFixed(2)}</td>
                        <td className="px-4 py-3 text-right text-sm font-mono text-foreground">₹{trade.exitPrice.toFixed(2)}</td>
                        <td className="px-4 py-3 text-right text-sm font-mono text-muted-foreground">{trade.quantity.toLocaleString()}</td>
                        <td className="px-4 py-3 text-right text-sm font-mono font-semibold">
                          <span className={trade.pnl >= 0 ? 'text-bullish' : 'text-bearish'}>
                            {trade.pnl >= 0 ? '+' : ''}{formatCurrency(trade.pnl)}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right text-sm font-mono font-semibold">
                          <span className={trade.pnlPercent >= 0 ? 'text-bullish' : 'text-bearish'}>
                            {formatPercent(trade.pnlPercent)}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right text-sm font-mono text-muted-foreground">{trade.duration}</td>
                      </tr>
                    ))}
                    {trades.length > 50 && (
                      <tr>
                        <td colSpan={10} className="px-4 py-4 text-center text-sm text-muted-foreground">
                          Showing 50 of {trades.length} trades
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </CardBody>
          </Card>

          {/* Detailed Metrics Grid */}
          <Card className="card-dashboard">
            <CardHeader className="p-0 pb-lg px-lg">
              <CardTitle className="text-base font-semibold flex items-center gap-sm">
                <Target className="h-4 w-4 text-primary" />
                Detailed Metrics
              </CardTitle>
            </CardHeader>
            <CardBody className="p-0 px-lg pb-lg">
              <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-md">
                {[
                  { label: 'Total Trades', value: metrics.totalTrades, icon: BarChart2 },
                  { label: 'Winning Trades', value: metrics.winningTrades, icon: CheckCircle, color: 'text-bullish' },
                  { label: 'Losing Trades', value: metrics.losingTrades, icon: XCircle, color: 'text-destructive' },
                  { label: 'Avg Win', value: formatCurrency(metrics.avgWin), icon: TrendingUp, color: 'text-bullish' },
                  { label: 'Avg Loss', value: formatCurrency(metrics.avgLoss), icon: TrendingDown, color: 'text-destructive' },
                  { label: 'Largest Win', value: formatCurrency(metrics.largestWin), icon: TrendingUp, color: 'text-bullish' },
                  { label: 'Largest Loss', value: formatCurrency(metrics.largestLoss), icon: TrendingDown, color: 'text-destructive' },
                  { label: 'Expectancy', value: formatCurrency(metrics.expectancy), icon: Target, color: metrics.expectancy >= 0 ? 'text-bullish' : 'text-destructive' },
                ].map((item, i) => (
                  <div key={i} className="p-md bg-muted/30 rounded-lg border border-border/50">
                    <div className="flex items-center gap-sm mb-xs">
                      <item.icon className={cn('h-4 w-4', item.color || 'text-muted-foreground')} aria-hidden="true" />
                      <span className="text-xs text-muted-foreground uppercase tracking-wide">{item.label}</span>
                    </div>
                    <div className="font-mono font-semibold text-foreground {item.color || ''}">{item.value}</div>
                  </div>
                ))}
              </div>
            </CardBody>
          </Card>
        </>
      )}

      {/* Empty State */}
      {status === 'idle' && !result && (
        <Card className="card-dashboard">
          <CardBody className="p-lg flex flex-col items-center justify-center py-16 text-center">
            <RotateCcw className="h-16 w-16 text-muted-foreground/30 mb-md" aria-hidden="true" />
            <h3 className="text-lg font-semibold text-foreground mb-sm">Configure & Run a Backtest</h3>
            <p className="text-muted-foreground text-sm max-w-md">
              Choose a strategy and date range to review sample P&L, drawdown, and trade outcomes.
            </p>
            <div className="mt-lg flex flex-wrap items-center justify-center gap-sm text-xs text-muted-foreground">
              <span className="flex items-center gap-xs">
                <BarChart2 className="h-3.5 w-3.5" />
                Equity curve & drawdown charts
              </span>
              <span className="flex items-center gap-xs">
                <Target className="h-3.5 w-3.5" />
                Win rate, profit factor, Sharpe
              </span>
              <span className="flex items-center gap-xs">
                <RotateCcw className="h-3.5 w-3.5" />
                Full trade list with P&L
              </span>
            </div>
          </CardBody>
        </Card>
      )}

      {/* Loading State */}
      {status === 'running' && !result && (
        <Card className="card-dashboard">
          <CardBody className="p-lg">
            <div className="space-y-md" role="status" aria-label="Running backtest">
              <div className="flex items-center justify-between mb-md">
                <span className="text-sm text-muted-foreground">Processing historical data...</span>
                <span className="text-sm font-mono text-primary">{progress}%</span>
              </div>
              <div className="h-2 bg-muted rounded-full overflow-hidden">
                <div
                  className="h-full bg-primary rounded-full transition-[width] duration-base"
                  style={{ width: `${progress}%` }}
                  role="progressbar"
                  aria-valuenow={progress}
                  aria-valuemin={0}
                  aria-valuemax={100}
                />
              </div>
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                <span>Simulating trades...</span>
                <span>Est. {Math.max(1, Math.round((100 - progress) * 0.08))}s remaining</span>
              </div>
            </div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

export default Backtest;