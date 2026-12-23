
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { paperAutoTrialOptions } from '@/features/trading/paperAutoTrial';
import { ApiError } from '@/api/client';
import { TrendingUp, Target, Award, AlertTriangle } from 'lucide-react';
import { cn, formatCurrency, formatNumber, formatPercent } from '@/components/ui/cn';

const COLORS = {
  bullish: 'var(--color-chart-bullish)',
  bearish: 'var(--color-chart-bearish)',
  warning: 'var(--color-chart-warning)',
  info: 'var(--color-chart-info)',
  muted: 'var(--color-chart-text-muted)',
  grid: 'var(--color-chart-grid)',
  text: 'var(--color-chart-text)',
  textMuted: 'var(--color-chart-text-muted)',
};

interface TooltipPayload {
  name: string;
  value: number | string | null;
  color: string;
}

interface CustomTooltipProps {
  active?: boolean;
  payload?: TooltipPayload[];
  label?: string;
}

const CustomTooltip = ({ active, payload, label }: CustomTooltipProps) => {
  if (active && payload && payload.length) {
    return (
      <div className="bg-card border border-border rounded-lg p-3 shadow-3">
        <p className="text-xs font-mono text-muted-foreground mb-1">{label}</p>
        {payload.map((entry) => (
          <p key={entry.name} className="text-sm font-mono" style={{ color: entry.color }}>
            {entry.name}: {entry.value !== null ? (typeof entry.value === 'number' ? entry.value.toFixed(2) : entry.value) : '—'}
          </p>
        ))}
      </div>
    );
  }
  return null;
};

const formatTooltipValue = (value: number, name: string) => {
  if (name.includes('P&L') || name.includes('Equity') || name.includes('Cash') || name.includes('Drawdown')) {
    return formatCurrency(value);
  }
  if (name.includes('%') || name.includes('Rate') || name.includes('Ratio')) {
    return formatPercent(value);
  }
  return formatNumber(value);
};

export function AnalyticsDashboard() {
  const {
    trades: manualTrades,
    equityCurve: manualEquityCurve,
    getTotalPnl,
    getTotalPnlPct,
    getWinRate,
    getProfitFactor,
    getSharpeRatio,
    getMaxDrawdown,
    getAvgWin,
    getAvgLoss,
    getExpectancy,
    initialCapital: manualInitialCapital,
    cash: manualCash,
  } = usePaperTradingStore();

  const autoTrial = useQuery({
    ...paperAutoTrialOptions,
    refetchInterval: query => query.state.error instanceof ApiError && query.state.error.status === 401 ? false : 15000,
  });

  const [sourceChoice, setSourceChoice] = useState<'auto' | 'manual' | null>(null);
  const autoNeedsKey = autoTrial.error instanceof ApiError && autoTrial.error.status === 401;
  const hasAutoTrades = Boolean(autoTrial.data && autoTrial.data.positions.length > 0);
  const activeSource: 'auto' | 'manual' =
    sourceChoice ?? (hasAutoTrades || (manualTrades.length === 0 && Boolean(autoTrial.data)) ? 'auto' : 'manual');

  const autoMetrics = useMemo(() => {
    const trial = autoTrial.data;
    if (!trial) return null;
    const closed = trial.positions
      .filter(p => p.status === 'CLOSED')
      .sort((a, b) => Date.parse(a.closed_at ?? a.created_at ?? '') - Date.parse(b.closed_at ?? b.created_at ?? ''));
    const wins = closed.filter(p => p.realized_pnl > 0);
    const losses = closed.filter(p => p.realized_pnl < 0);
    const grossWins = wins.reduce((sum, p) => sum + p.realized_pnl, 0);
    const grossLosses = Math.abs(losses.reduce((sum, p) => sum + p.realized_pnl, 0));
    const totalPnl = trial.realized_pnl + trial.unrealized_pnl;
    const totalPnlPct = trial.initial_capital > 0 ? (totalPnl / trial.initial_capital) * 100 : 0;
    const winRate = closed.length > 0 ? (wins.length / closed.length) * 100 : 0;
    const profitFactor = grossLosses > 0 ? grossWins / grossLosses : grossWins > 0 ? Infinity : 0;
    const avgWin = wins.length > 0 ? grossWins / wins.length : 0;
    const avgLoss = losses.length > 0 ? losses.reduce((sum, p) => sum + p.realized_pnl, 0) / losses.length : 0;
    const expectancy = closed.length > 0 ? closed.reduce((sum, p) => sum + p.realized_pnl, 0) / closed.length : 0;

    let runningEquity = trial.initial_capital;
    let peak = trial.initial_capital;
    let maxDrawdown = 0;
    const curve: { timestamp: number; equity: number; cash: number; drawdown: number; drawdownPct: number }[] = [
      { timestamp: Date.parse(closed[0]?.created_at ?? trial.last_scan ?? new Date().toISOString()) || Date.now(), equity: runningEquity, cash: runningEquity, drawdown: 0, drawdownPct: 0 },
    ];
    for (const pos of closed) {
      runningEquity += pos.realized_pnl;
      if (runningEquity > peak) peak = runningEquity;
      const drawdown = runningEquity - peak;
      const drawdownPct = peak > 0 ? (drawdown / peak) * 100 : 0;
      if (Math.abs(drawdownPct) > maxDrawdown) maxDrawdown = Math.abs(drawdownPct);
      curve.push({
        timestamp: Date.parse(pos.closed_at ?? pos.created_at ?? '') || Date.now(),
        equity: runningEquity,
        cash: runningEquity,
        drawdown,
        drawdownPct,
      });
    }
    const currentEquity = trial.total_portfolio_value;
    if (currentEquity > peak) peak = currentEquity;
    const endDrawdown = currentEquity - peak;
    const endDrawdownPct = peak > 0 ? (endDrawdown / peak) * 100 : 0;
    if (Math.abs(endDrawdownPct) > maxDrawdown) maxDrawdown = Math.abs(endDrawdownPct);
    curve.push({
      timestamp: Date.parse(trial.last_scan ?? '') || Date.now(),
      equity: currentEquity,
      cash: trial.cash,
      drawdown: endDrawdown,
      drawdownPct: endDrawdownPct,
    });

    const tradeReturns = closed.map(p => (trial.initial_capital > 0 ? p.realized_pnl / trial.initial_capital : 0));
    let sharpeRatio = 0;
    if (tradeReturns.length > 1) {
      const mean = tradeReturns.reduce((a, b) => a + b, 0) / tradeReturns.length;
      const variance = tradeReturns.reduce((a, b) => a + (b - mean) ** 2, 0) / tradeReturns.length;
      const std = Math.sqrt(variance);
      sharpeRatio = std > 0 ? (mean / std) * Math.sqrt(tradeReturns.length) : 0;
    }

    return {
      trades: closed.map(p => ({ pnl: p.realized_pnl, symbol: p.symbol })),
      openCount: trial.positions.filter(p => p.status === 'OPEN').length,
      equityCurve: curve,
      totalPnl,
      totalPnlPct,
      winRate,
      profitFactor,
      sharpeRatio,
      maxDrawdown,
      avgWin,
      avgLoss,
      expectancy,
      initialCapital: trial.initial_capital,
      cash: trial.cash,
      currentEquity,
      peakEquity: peak,
    };
  }, [autoTrial.data]);

  const useAuto = activeSource === 'auto' && autoMetrics !== null;
  const trades = useAuto ? autoMetrics.trades : manualTrades;
  const equityCurve = useAuto ? autoMetrics.equityCurve : manualEquityCurve;
  const initialCapital = useAuto ? autoMetrics.initialCapital : manualInitialCapital;
  const cash = useAuto ? autoMetrics.cash : manualCash;

  const totalPnl = useAuto ? autoMetrics.totalPnl : getTotalPnl();
  const totalPnlPct = useAuto ? autoMetrics.totalPnlPct : getTotalPnlPct();
  const winRate = useAuto ? autoMetrics.winRate : getWinRate();
  const profitFactor = useAuto ? autoMetrics.profitFactor : getProfitFactor();
  const sharpeRatio = useAuto ? autoMetrics.sharpeRatio : getSharpeRatio();
  const maxDrawdown = useAuto ? autoMetrics.maxDrawdown : getMaxDrawdown();
  const avgWin = useAuto ? autoMetrics.avgWin : getAvgWin();
  const avgLoss = useAuto ? autoMetrics.avgLoss : getAvgLoss();
  const expectancy = useAuto ? autoMetrics.expectancy : getExpectancy();

  const currentEquity = useAuto ? autoMetrics.currentEquity : (equityCurve[equityCurve.length - 1]?.equity || initialCapital);
  const peakEquity = useAuto ? autoMetrics.peakEquity : Math.max(...equityCurve.map(e => e.equity), initialCapital);

  // Prepare data for charts
  const equityData = equityCurve.map((point) => ({
    time: new Date(point.timestamp).toLocaleDateString('en-IN', { month: 'short', day: 'numeric' }),
    equity: point.equity,
    cash: point.cash,
    drawdown: point.drawdown,
    drawdownPct: point.drawdownPct,
  }));

  const monthlyReturns = equityCurve
    .filter((_, i, arr) => i === 0 || i === arr.length - 1 || new Date(arr[i].timestamp).getMonth() !== new Date(arr[i - 1].timestamp).getMonth())
    .map((point, i, arr) => {
      const prev = arr[i - 1] || { equity: initialCapital };
      return {
        month: new Date(point.timestamp).toLocaleDateString('en-IN', { month: 'short', year: '2-digit' }),
        return: prev.equity > 0 ? ((point.equity - prev.equity) / prev.equity) * 100 : 0,
      };
    });

  const winLossData = [
    { name: 'Wins', value: trades.filter(t => t.pnl > 0).length, color: COLORS.bullish },
    { name: 'Losses', value: trades.filter(t => t.pnl < 0).length, color: COLORS.bearish },
  ];

  const pnlDistribution = trades.map((t, i) => ({
    trade: i + 1,
    pnl: t.pnl,
    color: t.pnl >= 0 ? COLORS.bullish : COLORS.bearish,
  }));

  const statCards = [
    {
      label: 'Total P&L',
      value: formatCurrency(totalPnl),
      pct: formatPercent(totalPnlPct),
      icon: TrendingUp,
      trend: totalPnl >= 0 ? 'positive' : 'negative',
    },
    {
      label: 'Win Rate',
      value: `${winRate.toFixed(1)}%`,
      pct: winRate >= 50 ? 'Above average' : 'Below average',
      icon: Target,
      trend: winRate >= 50 ? 'positive' : 'negative',
    },
    {
      label: 'Profit Factor',
      value: profitFactor === Infinity ? '∞' : profitFactor.toFixed(2),
      pct: profitFactor > 1.5 ? 'Excellent' : profitFactor > 1 ? 'Good' : 'Poor',
      icon: Award,
      trend: profitFactor > 1 ? 'positive' : 'negative',
    },
    {
      label: 'Sharpe Ratio',
      value: sharpeRatio.toFixed(2),
      pct: sharpeRatio > 1 ? 'Good' : sharpeRatio > 0 ? 'Fair' : 'Poor',
      icon: TrendingUp,
      trend: sharpeRatio > 1 ? 'positive' : sharpeRatio > 0 ? 'neutral' : 'negative',
    },
    {
      label: 'Max Drawdown',
      value: formatPercent(maxDrawdown),
      pct: maxDrawdown < 10 ? 'Conservative' : maxDrawdown < 20 ? 'Moderate' : 'Aggressive',
      icon: AlertTriangle,
      trend: maxDrawdown < 10 ? 'positive' : maxDrawdown < 20 ? 'neutral' : 'negative',
    },
    {
      label: 'Expectancy',
      value: formatCurrency(expectancy),
      pct: expectancy > 0 ? 'Positive edge' : 'Negative edge',
      icon: Target,
      trend: expectancy > 0 ? 'positive' : 'negative',
    },
  ];

  return (
    <div className="space-y-4">
      {/* Source Selector */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant={useAuto ? 'primary' : 'outline'} disabled={!autoMetrics} onClick={() => setSourceChoice('auto')}>
            Auto Trade
          </Button>
          <Button size="sm" variant={!useAuto ? 'primary' : 'outline'} onClick={() => setSourceChoice('manual')}>
            Manual
          </Button>
          <Badge variant={useAuto ? 'info' : 'default'} size="sm">
            {useAuto
              ? `${autoMetrics.trades.length} closed · ${autoMetrics.openCount} open`
              : `${manualTrades.length} closed`}
          </Badge>
        </div>
        {autoNeedsKey && (
          <Link to="/paper-trading/auto-trade" className="text-xs text-primary underline">
            Connect Auto Trade to view auto analytics
          </Link>
        )}
      </div>

      {/* Stat Cards Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-3">
        {statCards.map((stat, i) => (
          <Card key={i} className="card-base hover:shadow-2 transition-shadow">
            <CardBody className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-muted-foreground">{stat.label}</p>
                  <div className="flex items-baseline gap-2 mt-1">
                    <p className="text-xl font-bold font-mono text-foreground">{stat.value}</p>
                    <span className={cn(
                      'text-xs font-medium px-1.5 py-0.5 rounded',
                      stat.trend === 'positive' && 'bg-bullish/10 text-bullish',
                      stat.trend === 'negative' && 'bg-bearish/10 text-bearish',
                      stat.trend === 'neutral' && 'bg-warning/10 text-warning'
                    )}>
                      {stat.pct}
                    </span>
                  </div>
                </div>
                <div className={cn(
                  'h-8 w-8 rounded-lg flex items-center justify-center',
                  stat.trend === 'positive' && 'bg-bullish/10 text-bullish',
                  stat.trend === 'negative' && 'bg-bearish/10 text-bearish',
                  stat.trend === 'neutral' && 'bg-warning/10 text-warning'
                )}>
                  <stat.icon className="h-4 w-4" />
                </div>
              </div>
            </CardBody>
          </Card>
        ))}
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Equity Curve */}
        <Card className="lg:col-span-2 card-base">
          <CardHeader className="p-4 pb-2">
            <CardTitle className="text-base font-semibold">Equity Curve & Drawdown</CardTitle>
          </CardHeader>
          <CardBody className="p-4 pt-0 h-[350px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={equityData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={COLORS.bullish} stopOpacity={0.3} />
                    <stop offset="95%" stopColor={COLORS.bullish} stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="cashGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={COLORS.info} stopOpacity={0.2} />
                    <stop offset="95%" stopColor={COLORS.info} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
                <XAxis
                  dataKey="time"
                  tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                  interval="preserveStartEnd"
                />
                <YAxis
                  tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                  tickFormatter={(value) => initialCapital < 100000 ? `₹${(value / 1000).toFixed(1)}k` : `₹${(value / 100000).toFixed(1)}L`}
                  orientation="right"
                />
                <Tooltip content={<CustomTooltip />} />
                <Area
                  type="monotone"
                  dataKey="equity"
                  name="Equity"
                  stroke={COLORS.bullish}
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#equityGradient)"
                />
                <Area
                  type="monotone"
                  dataKey="cash"
                  name="Cash"
                  stroke={COLORS.info}
                  strokeWidth={1}
                  strokeDasharray="5 5"
                  fillOpacity={1}
                  fill="url(#cashGradient)"
                />
                <ReferenceLine y={initialCapital} stroke={COLORS.warning} strokeWidth={1} strokeDasharray="4 4" label={{ value: 'Initial Capital', position: 'left', fill: COLORS.warning, fontSize: 10 }} />
              </AreaChart>
            </ResponsiveContainer>
          </CardBody>
        </Card>

        {/* Monthly Returns */}
        <Card className="card-base">
          <CardHeader className="p-4 pb-2">
            <CardTitle className="text-base font-semibold">Monthly Returns</CardTitle>
          </CardHeader>
          <CardBody className="p-4 pt-0 h-[300px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={monthlyReturns} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
                <XAxis
                  dataKey="month"
                  tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                />
                <YAxis
                  tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                  tickFormatter={(value) => `${value.toFixed(1)}%`}
                />
                <Tooltip content={<CustomTooltip />} />
                <Bar
                  dataKey="return"
                  name="Return %"
                  radius={[4, 4, 0, 0]}
                >
                  {monthlyReturns.map((entry, index) => (
                    <Cell key={`bar-${index}`} fill={entry.return >= 0 ? COLORS.bullish : COLORS.bearish} />
                  ))}
                </Bar>
                <ReferenceLine y={0} stroke={COLORS.muted} strokeWidth={1} />
              </BarChart>
            </ResponsiveContainer>
          </CardBody>
        </Card>

        {/* Win/Loss Pie */}
        <Card className="card-base">
          <CardHeader className="p-4 pb-2">
            <CardTitle className="text-base font-semibold">Win / Loss Distribution</CardTitle>
          </CardHeader>
          <CardBody className="p-4 pt-0 h-[300px]">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={winLossData}
                  cx="50%"
                  cy="50%"
                  innerRadius={60}
                  outerRadius={100}
                  paddingAngle={2}
                  dataKey="value"
                  nameKey="name"
                  label={({ name, percent }) => `${name} ${(percent * 100).toFixed(1)}%`}
                  labelLine={false}
                  startAngle={90}
                  endAngle={-270}
                >
                  {winLossData.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip content={<CustomTooltip />} />
                <Legend
                  layout="vertical"
                  align="right"
                  verticalAlign="middle"
                  iconType="circle"
                  iconSize={8}
                  formatter={(value) => {
                    const entry = winLossData.find(d => d.name === value);
                    const pct = trades.length > 0 && entry ? ((entry.value / trades.length) * 100).toFixed(1) : '0.0';
                    return entry ? `${entry.name}: ${entry.value} (${pct}%)` : value;
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
          </CardBody>
        </Card>

        {/* P&L Distribution */}
        <Card className="lg:col-span-2 card-base">
          <CardHeader className="p-4 pb-2">
            <CardTitle className="text-base font-semibold">Trade P&L Distribution</CardTitle>
          </CardHeader>
          <CardBody className="p-4 pt-0 h-[300px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={pnlDistribution} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
                <XAxis
                  dataKey="trade"
                  tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                />
                <YAxis
                  tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                  tickFormatter={(value) => formatCurrency(value)}
                />
                <Tooltip content={<CustomTooltip />} formatter={formatTooltipValue} />
                <Bar
                  dataKey="pnl"
                  name="P&L"
                  radius={[2, 2, 0, 0]}
                >
                  {pnlDistribution.map((entry, index) => (
                    <Cell key={`pnl-${index}`} fill={entry.color} />
                  ))}
                </Bar>
                <ReferenceLine y={0} stroke={COLORS.muted} strokeWidth={1} />
              </BarChart>
            </ResponsiveContainer>
          </CardBody>
        </Card>

        {/* Drawdown Chart */}
        <Card>
          <CardHeader className="p-4 pb-2">
            <CardTitle className="text-base font-semibold">Drawdown %</CardTitle>
          </CardHeader>
          <CardBody className="p-4 pt-0 h-[300px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={equityData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="ddGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={COLORS.bearish} stopOpacity={0.3} />
                    <stop offset="95%" stopColor={COLORS.bearish} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
                <XAxis
                  dataKey="time"
                  tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                  interval="preserveStartEnd"
                />
                <YAxis
                  tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                  tickFormatter={(value) => `${value.toFixed(1)}%`}
                />
                <Tooltip content={<CustomTooltip />} />
                <Area
                  type="monotone"
                  dataKey="drawdownPct"
                  stroke={COLORS.bearish}
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#ddGradient)"
                />
                <ReferenceLine y={0} stroke={COLORS.muted} strokeWidth={1} />
              </AreaChart>
            </ResponsiveContainer>
          </CardBody>
        </Card>

        {/* Key Metrics Detail */}
        <Card>
          <CardHeader className="p-4 pb-2">
            <CardTitle className="text-base font-semibold">Detailed Metrics</CardTitle>
          </CardHeader>
          <CardBody className="p-4 pt-0">
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div className="p-3 bg-muted/50 rounded-lg">
                  <p className="text-xs text-muted-foreground">Avg Win</p>
                  <p className="font-mono text-bullish font-semibold">{formatCurrency(avgWin)}</p>
                </div>
                <div className="p-3 bg-muted/50 rounded-lg">
                  <p className="text-xs text-muted-foreground">Avg Loss</p>
                  <p className="font-mono text-bearish font-semibold">{formatCurrency(avgLoss)}</p>
                </div>
                <div className="p-3 bg-muted/50 rounded-lg">
                  <p className="text-xs text-muted-foreground">Risk/Reward</p>
                  <p className="font-mono font-semibold">{avgLoss !== 0 ? (avgWin / Math.abs(avgLoss)).toFixed(2) : '∞'}</p>
                </div>
                <div className="p-3 bg-muted/50 rounded-lg">
                  <p className="text-xs text-muted-foreground">Total Trades</p>
                  <p className="font-mono font-semibold">{trades.length}</p>
                </div>
              </div>
              <div className="pt-2 border-t border-border">
                <p className="text-xs text-muted-foreground mb-2">Capital Allocation</p>
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">Current Equity</span>
                    <span className="font-mono font-semibold text-foreground">{formatCurrency(currentEquity)}</span>
                  </div>
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">Available Cash</span>
                    <span className="font-mono font-semibold text-foreground">{formatCurrency(cash)}</span>
                  </div>
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">Deployed</span>
                    <span className="font-mono font-semibold text-foreground">{formatCurrency(currentEquity - cash)}</span>
                  </div>
                  <div className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">Peak Equity</span>
                    <span className="font-mono font-semibold text-foreground">{formatCurrency(peakEquity)}</span>
                  </div>
                </div>
              </div>
            </div>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}