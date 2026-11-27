'use client';

import * as React from 'react';
import {
  Area,
  Line,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  ReferenceLine,
  ComposedChart,
  Cell,
} from 'recharts';
import { Card, CardHeader, CardTitle, CardBody, CardFooter } from '@/components/ui/card';
import { Select, type SelectOption } from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { RotateCcw } from 'lucide-react';
import { cn, formatCurrency, formatPercent } from '@/components/ui/cn';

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
      <div className="card-base p-3 min-w-[200px]">
        <p className="text-xs font-mono text-muted-foreground mb-2">{label}</p>
        {payload.map((entry) => (
          <p key={entry.name} className="text-sm font-mono flex items-center justify-between gap-2" style={{ color: entry.color }}>
            <span>{entry.name}:</span>
            <span>
              {entry.value !== null
                ? typeof entry.value === 'number'
                  ? entry.name.includes('%')
                    ? formatPercent(entry.value)
                    : formatCurrency(entry.value)
                  : entry.value
                : '—'}
            </span>
          </p>
        ))}
      </div>
    );
  }
  return null;
};

const TIMEFRAME_OPTIONS: SelectOption[] = [
  { value: '1D', label: '1 Day' },
  { value: '1W', label: '1 Week' },
  { value: '1M', label: '1 Month' },
  { value: '3M', label: '3 Months' },
  { value: '6M', label: '6 Months' },
  { value: '1Y', label: '1 Year' },
  { value: 'ALL', label: 'All Time' },
];

const TIMEFRAME_DAYS: Record<string, number> = {
  '1D': 1,
  '1W': 7,
  '1M': 30,
  '3M': 90,
  '6M': 180,
  '1Y': 365,
  'ALL': 9999,
};

export function EquityCurve() {
  const { equityCurve, initialCapital, cash, getTotalPnl, getTotalPnlPct, getMaxDrawdown } = usePaperTradingStore();
  const [timeframe, setTimeframe] = React.useState('1M');
  const [showDrawdown, setShowDrawdown] = React.useState(true);

  const currentEquity = equityCurve[equityCurve.length - 1]?.equity || initialCapital;
  const totalPnl = getTotalPnl();
  const totalPnlPct = getTotalPnlPct();
  const maxDrawdown = getMaxDrawdown();
  const peakEquity = Math.max(...equityCurve.map(e => e.equity), initialCapital);

  // Filter data based on timeframe
  const filteredData = React.useMemo(() => {
    const days = TIMEFRAME_DAYS[timeframe] || 30;
    const cutoff = Date.now() - days * 86400000;

    if (timeframe === 'ALL') return equityCurve;
    return equityCurve.filter(point => point.timestamp >= cutoff);
  }, [equityCurve, timeframe]);

  // Calculate daily returns for bar chart
  const dailyReturns = React.useMemo(() => {
    if (filteredData.length < 2) return [];

    const returns = [];
    for (let i = 1; i < filteredData.length; i++) {
      const prev = filteredData[i - 1];
      const curr = filteredData[i];
      const ret = ((curr.equity - prev.equity) / prev.equity) * 100;
      returns.push({
        date: new Date(curr.timestamp).toLocaleDateString('en-IN', { month: 'short', day: 'numeric' }),
        return: ret,
        equity: curr.equity,
      });
    }
    return returns;
  }, [filteredData]);

  // Monthly aggregation for longer timeframes
  const monthlyData = React.useMemo(() => {
    if (['1D', '1W'].includes(timeframe)) return [];

    const months = new Map<string, { equity: number; first: number; last: number }>();
    filteredData.forEach(point => {
      const key = new Date(point.timestamp).toLocaleDateString('en-IN', { month: 'short', year: '2-digit' });
      if (!months.has(key)) {
        months.set(key, { equity: point.equity, first: point.equity, last: point.equity });
      } else {
        const m = months.get(key)!;
        m.last = point.equity;
      }
    });

    return Array.from(months.entries()).map(([month, data]) => ({
      month,
      return: ((data.last - data.first) / data.first) * 100,
      equity: data.last,
    }));
  }, [filteredData, timeframe]);

  const legendLabels = React.useMemo(() => ({
    equity: { label: 'Equity', color: COLORS.bullish },
    cash: { label: 'Cash', color: COLORS.info },
    drawdownPct: { label: 'Drawdown %', color: COLORS.bearish },
  }), []);

  return (
    <Card className="h-full flex flex-col card-base">
      <CardHeader className="p-4 pb-2">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <CardTitle className="text-base font-semibold">Equity Curve</CardTitle>
            <Badge variant="default" size="sm">{filteredData.length} points</Badge>
          </div>
          <div className="flex items-center gap-2">
            <Select
              options={TIMEFRAME_OPTIONS}
              placeholder="Timeframe"
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value)}
              className="w-[130px]"
            />
            <Button variant="ghost" size="icon" className="h-8 w-8" onClick={() => setShowDrawdown(!showDrawdown)} aria-label={showDrawdown ? 'Hide drawdown' : 'Show drawdown'}>
              <RotateCcw className={cn('h-4 w-4', showDrawdown && 'text-primary')} />
            </Button>
          </div>
        </div>

        {/* Summary Stats */}
        <div className="flex flex-wrap items-center gap-4 mt-2 text-sm font-mono">
          <div className={cn('flex items-center gap-1', totalPnl >= 0 ? 'text-bullish' : 'text-bearish')}>
            <span>Total P&L: {totalPnl >= 0 ? '+' : ''}{formatCurrency(totalPnl)} ({totalPnlPct >= 0 ? '+' : ''}{totalPnlPct.toFixed(2)}%)</span>
          </div>
          <div className="flex items-center gap-1 text-muted-foreground">
            <span>Current Equity: {formatCurrency(currentEquity)}</span>
          </div>
          <div className="flex items-center gap-1 text-warning">
            <span>Max DD: {formatPercent(maxDrawdown)}</span>
          </div>
          <div className="flex items-center gap-1 text-info">
            <span>Cash: {formatCurrency(cash)}</span>
          </div>
        </div>
      </CardHeader>

      <CardBody className="p-4 pt-0 flex-1 min-h-0">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={filteredData}
            margin={{ top: 10, right: 30, left: 0, bottom: 0 }}
          >
            <defs>
              <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor={COLORS.bullish} stopOpacity={0.4} />
                <stop offset="95%" stopColor={COLORS.bullish} stopOpacity={0} />
              </linearGradient>
              <linearGradient id="cashGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor={COLORS.info} stopOpacity={0.2} />
                <stop offset="95%" stopColor={COLORS.info} stopOpacity={0} />
              </linearGradient>
              {showDrawdown && (
                <linearGradient id="ddGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={COLORS.bearish} stopOpacity={0.3} />
                  <stop offset="95%" stopColor={COLORS.bearish} stopOpacity={0} />
                </linearGradient>
              )}
            </defs>

            <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />

            <XAxis
              dataKey="time"
              tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
              axisLine={{ stroke: COLORS.grid }}
              tickLine={{ stroke: COLORS.grid }}
              interval="preserveStartEnd"
              tickFormatter={(value) => {
                if (timeframe === '1D') {
                  return new Date(value).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
                }
                return value;
              }}
            />

            <YAxis
              yAxisId="left"
              orientation="right"
              tick={{ fill: COLORS.textMuted, fontSize: 10, fontFamily: 'Fira Code' }}
              axisLine={{ stroke: COLORS.grid }}
              tickLine={{ stroke: COLORS.grid }}
              tickFormatter={(value) => {
                if (value >= 10000000) return `₹${(value / 10000000).toFixed(1)}Cr`;
                if (value >= 100000) return `₹${(value / 100000).toFixed(1)}L`;
                return `₹${value.toLocaleString()}`;
              }}
              domain={['dataMin - 0.05 * (dataMax - dataMin)', 'dataMax + 0.05 * (dataMax - dataMin)']}
            />

            {showDrawdown && (
              <YAxis
                yAxisId="right"
                orientation="left"
                tick={{ fill: COLORS.bearish, fontSize: 10, fontFamily: 'Fira Code' }}
                axisLine={{ stroke: COLORS.grid }}
                tickLine={{ stroke: COLORS.grid }}
                tickFormatter={(value) => `${value.toFixed(1)}%`}
                domain={[0, Math.max(...filteredData.map(d => d.drawdownPct || 0), 5)]}
                hide={!showDrawdown}
              />
            )}

            <Tooltip
              content={<CustomTooltip />}
              labelFormatter={(timestamp) => {
                const date = new Date(timestamp);
                if (timeframe === '1D') {
                  return date.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
                }
                return date.toLocaleDateString('en-IN', { month: 'short', day: 'numeric', year: '2-digit' });
              }}
            />

            <Legend
              wrapperStyle={{ paddingTop: 10, paddingRight: 40 }}
              formatter={(value) => {
                const label = legendLabels[value as keyof typeof legendLabels];
                return label?.label || value;
              }}
            />

            <ReferenceLine y={initialCapital} stroke={COLORS.warning} strokeWidth={1} strokeDasharray="4 4" label={{ value: 'Initial Capital', position: 'right', fill: COLORS.warning, fontSize: 10, offset: 10 }} />
            <ReferenceLine y={peakEquity} stroke={COLORS.bullish} strokeWidth={1} strokeDasharray="4 4" label={{ value: 'Peak Equity', position: 'right', fill: COLORS.bullish, fontSize: 10, offset: 25 }} />

            {/* Equity Area */}
            <Area
              yAxisId="left"
              type="monotone"
              dataKey="equity"
              name="Equity"
              stroke={COLORS.bullish}
              strokeWidth={2}
              fillOpacity={1}
              fill="url(#equityGradient)"
              isAnimationActive={false}
            />

            {/* Cash Line */}
            <Line
              yAxisId="left"
              type="monotone"
              dataKey="cash"
              name="Cash"
              stroke={COLORS.info}
              strokeWidth={1.5}
              strokeDasharray="5 5"
              dot={false}
              isAnimationActive={false}
            />

            {/* Drawdown Area */}
            {showDrawdown && (
              <Area
                yAxisId="right"
                type="monotone"
                dataKey="drawdownPct"
                name="Drawdown %"
                stroke={COLORS.bearish}
                strokeWidth={1.5}
                fillOpacity={1}
                fill="url(#ddGradient)"
                isAnimationActive={false}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </CardBody>

      {/* Daily/Monthly Returns Bar Chart */}
      {(dailyReturns.length > 0 || monthlyData.length > 0) && (
        <CardFooter className="p-4 pt-0 border-t border-border">
          <div className="h-[150px]">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart
                data={monthlyData.length > 0 ? monthlyData : dailyReturns}
                margin={{ top: 5, right: 10, left: 0, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke={COLORS.grid} vertical={false} />
                <XAxis
                  dataKey={monthlyData.length > 0 ? 'month' : 'date'}
                  tick={{ fill: COLORS.textMuted, fontSize: 9, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                />
                <YAxis
                  tick={{ fill: COLORS.textMuted, fontSize: 9, fontFamily: 'Fira Code' }}
                  axisLine={{ stroke: COLORS.grid }}
                  tickLine={{ stroke: COLORS.grid }}
                  tickFormatter={(value) => `${value.toFixed(1)}%`}
                />
                <Tooltip content={<CustomTooltip />} />
                <ReferenceLine y={0} stroke={COLORS.muted} strokeWidth={1} />
                <Bar
                  dataKey="return"
                  name="Return %"
                  radius={[2, 2, 0, 0]}
                >
                  {(monthlyData.length > 0 ? monthlyData : dailyReturns).map((entry, index) => (
                    <Cell key={`ret-${index}`} fill={entry.return >= 0 ? COLORS.bullish : COLORS.bearish} />
                  ))}
                </Bar>
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </CardFooter>
      )}
    </Card>
  );
}