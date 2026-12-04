import { formatStockSymbol } from '@/lib/stockSymbol';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { FeedStatus } from '@/features/feeds/FeedEntry';
import { ResearchTableRegion } from '@/features/research/researchTable';
import '@/features/research/research.css';

import { useState, useMemo } from 'react';
import { Wallet, TrendingUp, TrendingDown, Target, PieChart, ArrowRight, ExternalLink, Calendar, CreditCard, Plus, PiggyBank, BarChart2, DollarSign, AlertTriangle } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Select } from '@/components/ui/select';
import { cn, formatCompactCurrency, formatPercent } from '@/components/ui/cn';
import {
  BarChart,
  Bar,
  PieChart as RechartsPieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
} from 'recharts';

type AllocationType = 'equity' | 'debt' | 'gold' | 'cash';
type GoalStatus = 'on-track' | 'behind' | 'achieved' | 'at-risk';
type SIPFrequency = 'monthly' | 'quarterly' | 'weekly';
type TimeRange = '1M' | '3M' | '6M' | '1Y' | '3Y' | '5Y' | 'ALL';

interface Allocation {
  type: AllocationType;
  label: string;
  value: number;
  percentage: number;
  color: string;
  targetPercentage: number;
}

interface Goal {
  id: string;
  name: string;
  targetAmount: number;
  currentAmount: number;
  targetDate: string;
  startDate: string;
  monthlySIP: number;
  expectedReturn: number;
  category: AllocationType;
  status: GoalStatus;
  progress: number;
}

interface SIP {
  id: string;
  fundName: string;
  symbol: string;
  amount: number;
  frequency: SIPFrequency;
  startDate: string;
  nextDate: string;
  units: number;
  nav: number;
  currentValue: number;
  totalInvested: number;
  returns: number;
  returnsPercent: number;
  status: 'active' | 'paused' | 'completed';
  category: AllocationType;
}

interface RecentInvestment {
  id: string;
  date: string;
  type: 'buy' | 'sip' | 'lumpsum' | 'dividend' | 'redemption';
  symbol: string;
  name: string;
  amount: number;
  units?: number;
  price?: number;
  category: AllocationType;
}

interface KPIData {
  totalInvested: number;
  currentValue: number;
  totalGain: number;
  gainPercent: number;
  equityValue: number;
  debtValue: number;
  goldValue: number;
  cashValue: number;
}

const MOCK_ALLOCATION: Allocation[] = [
  { type: 'equity', label: 'Equity', value: 65_00_000, percentage: 65, color: 'var(--color-primary)', targetPercentage: 60 },
  { type: 'debt', label: 'Debt', value: 20_00_000, percentage: 20, color: 'var(--color-info)', targetPercentage: 25 },
  { type: 'gold', label: 'Gold', value: 10_00_000, percentage: 10, color: 'var(--color-warning)', targetPercentage: 10 },
  { type: 'cash', label: 'Cash', value: 5_00_000, percentage: 5, color: 'var(--color-chart-text-muted)', targetPercentage: 5 },
];

const MOCK_GOALS: Goal[] = [
  {
    id: '1',
    name: 'Retirement Corpus',
    targetAmount: 5_00_00_000,
    currentAmount: 3_25_00_000,
    targetDate: '2040-03-01',
    startDate: '2020-04-01',
    monthlySIP: 50000,
    expectedReturn: 12,
    category: 'equity',
    status: 'on-track',
    progress: 65,
  },
  {
    id: '2',
    name: 'Child Education',
    targetAmount: 1_00_00_000,
    currentAmount: 55_00_000,
    targetDate: '2032-06-01',
    startDate: '2022-07-01',
    monthlySIP: 25000,
    expectedReturn: 10,
    category: 'equity',
    status: 'on-track',
    progress: 55,
  },
  {
    id: '3',
    name: 'House Down Payment',
    targetAmount: 80_00_000,
    currentAmount: 48_00_000,
    targetDate: '2027-12-01',
    startDate: '2023-01-01',
    monthlySIP: 40000,
    expectedReturn: 8,
    category: 'debt',
    status: 'behind',
    progress: 60,
  },
  {
    id: '4',
    name: 'Emergency Fund',
    targetAmount: 15_00_000,
    currentAmount: 15_00_000,
    targetDate: '2025-12-01',
    startDate: '2023-01-01',
    monthlySIP: 20000,
    expectedReturn: 6,
    category: 'debt',
    status: 'achieved',
    progress: 100,
  },
  {
    id: '5',
    name: 'Vacation Fund',
    targetAmount: 5_00_000,
    currentAmount: 2_20_000,
    targetDate: '2026-06-01',
    startDate: '2024-01-01',
    monthlySIP: 15000,
    expectedReturn: 7,
    category: 'debt',
    status: 'at-risk',
    progress: 44,
  },
];

const MOCK_SIPS: SIP[] = [
  {
    id: '1',
    fundName: 'Parag Parikh Flexi Cap Fund',
    symbol: 'PPFLEXI',
    amount: 25000,
    frequency: 'monthly',
    startDate: '2022-01-01',
    nextDate: '2024-12-01',
    units: 1245.50,
    nav: 62.45,
    currentValue: 77_78_000,
    totalInvested: 67_50_000,
    returns: 10_28_000,
    returnsPercent: 15.2,
    status: 'active',
    category: 'equity',
  },
  {
    id: '2',
    fundName: 'HDFC Mid-Cap Opportunities Fund',
    symbol: 'HDFCMID',
    amount: 15000,
    frequency: 'monthly',
    startDate: '2021-06-01',
    nextDate: '2024-12-01',
    units: 890.25,
    nav: 145.80,
    currentValue: 65_63_000,
    totalInvested: 58_50_000,
    returns: 7_13_000,
    returnsPercent: 12.2,
    status: 'active',
    category: 'equity',
  },
  {
    id: '3',
    fundName: 'ICICI Prudential Corporate Bond Fund',
    symbol: 'ICICICORP',
    amount: 20000,
    frequency: 'monthly',
    startDate: '2023-01-01',
    nextDate: '2024-12-01',
    units: 2150.75,
    nav: 25.40,
    currentValue: 54_63_000,
    totalInvested: 48_00_000,
    returns: 6_63_000,
    returnsPercent: 13.8,
    status: 'active',
    category: 'debt',
  },
  {
    id: '4',
    fundName: 'Nippon India ETF Gold BeES',
    symbol: 'GOLDBEES',
    amount: 10000,
    frequency: 'monthly',
    startDate: '2022-03-01',
    nextDate: '2024-12-01',
    units: 345.20,
    nav: 58.75,
    currentValue: 20_28_000,
    totalInvested: 17_00_000,
    returns: 3_28_000,
    returnsPercent: 19.3,
    status: 'active',
    category: 'gold',
  },
  {
    id: '5',
    fundName: 'SBI Small Cap Fund',
    symbol: 'SBISMALL',
    amount: 10000,
    frequency: 'monthly',
    startDate: '2023-06-01',
    nextDate: '2024-12-01',
    units: 567.80,
    nav: 112.30,
    currentValue: 63_76_000,
    totalInvested: 18_00_000,
    returns: 45_76_000,
    returnsPercent: 25.4,
    status: 'active',
    category: 'equity',
  },
];

const MOCK_RECENT: RecentInvestment[] = [
  { id: '1', date: '2024-11-20', type: 'sip', symbol: 'PPFLEXI', name: 'Parag Parikh Flexi Cap', amount: 25000, units: 40.05, price: 62.45, category: 'equity' },
  { id: '2', date: '2024-11-15', type: 'lumpsum', symbol: 'GOLDBEES', name: 'Nippon India Gold ETF', amount: 50000, units: 85.11, price: 58.75, category: 'gold' },
  { id: '3', date: '2024-11-10', type: 'sip', symbol: 'HDFCMID', name: 'HDFC Mid-Cap Opportunities', amount: 15000, units: 10.29, price: 145.80, category: 'equity' },
  { id: '4', date: '2024-11-05', type: 'dividend', symbol: 'ICICICORP', name: 'ICICI Corporate Bond', amount: 12500, category: 'debt' },
  { id: '5', date: '2024-10-28', type: 'sip', symbol: 'ICICICORP', name: 'ICICI Corporate Bond', amount: 20000, units: 78.74, price: 25.40, category: 'debt' },
  { id: '6', date: '2024-10-25', type: 'redemption', symbol: 'SBISMALL', name: 'SBI Small Cap', amount: 2_50_000, units: 222.50, price: 112.30, category: 'equity' },
  { id: '7', date: '2024-10-20', type: 'sip', symbol: 'SBISMALL', name: 'SBI Small Cap', amount: 10000, units: 8.90, price: 112.30, category: 'equity' },
  { id: '8', date: '2024-10-15', type: 'lumpsum', symbol: 'PPFLEXI', name: 'Parag Parikh Flexi Cap', amount: 1_00_000, units: 160.13, price: 62.45, category: 'equity' },
];

const MOCK_PORTFOLIO_HISTORY: { date: string; value: number }[] = [
  { date: '2023-11', value: 85_00_000 },
  { date: '2023-12', value: 88_50_000 },
  { date: '2024-01', value: 92_00_000 },
  { date: '2024-02', value: 90_20_000 },
  { date: '2024-03', value: 94_50_000 },
  { date: '2024-04', value: 96_80_000 },
  { date: '2024-05', value: 98_20_000 },
  { date: '2024-06', value: 99_50_000 },
  { date: '2024-07', value: 1_01_20_000 },
  { date: '2024-08', value: 1_00_80_000 },
  { date: '2024-09', value: 1_02_50_000 },
  { date: '2024-10', value: 1_04_80_000 },
  { date: '2024-11', value: 1_05_00_000 },
];

const TIME_RANGE_OPTIONS: { value: TimeRange; label: string }[] = [
  { value: '1M', label: '1M' },
  { value: '3M', label: '3M' },
  { value: '6M', label: '6M' },
  { value: '1Y', label: '1Y' },
  { value: '3Y', label: '3Y' },
  { value: '5Y', label: '5Y' },
  { value: 'ALL', label: 'All' },
];

const STATUS_COLORS: Record<GoalStatus, { bg: string; text: string; icon: typeof Target | typeof TrendingUp | typeof TrendingDown | typeof AlertTriangle }> = {
  'on-track': { bg: 'bg-bullish/10', text: 'text-bullish', icon: TrendingUp },
  'behind': { bg: 'bg-warning/10', text: 'text-warning', icon: AlertTriangle },
  'achieved': { bg: 'bg-primary/10', text: 'text-primary', icon: Target },
  'at-risk': { bg: 'bg-destructive/10', text: 'text-destructive', icon: TrendingDown },
};

const SIP_STATUS_COLORS: Record<SIP['status'], { bg: string; text: string }> = {
  'active': { bg: 'bg-bullish/10', text: 'text-bullish' },
  'paused': { bg: 'bg-warning/10', text: 'text-warning' },
  'completed': { bg: 'bg-primary/10', text: 'text-primary' },
};

const formatDate = (dateStr: string): string => {
  return new Date(dateStr).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
};

const getInvestmentTypeIcon = (type: RecentInvestment['type']) => {
  switch (type) {
    case 'sip': return Calendar;
    case 'lumpsum': return DollarSign;
    case 'dividend': return CreditCard;
    case 'redemption': return ArrowRight;
    default: return Plus;
  }
};

const getInvestmentTypeColor = (type: RecentInvestment['type']) => {
  switch (type) {
    case 'sip': return 'text-blue-400';
    case 'lumpsum': return 'text-green-400';
    case 'dividend': return 'text-purple-400';
    case 'redemption': return 'text-red-400';
    default: return 'text-muted-foreground';
  }
};

const getCategoryColor = (category: AllocationType) => {
  switch (category) {
    case 'equity': return 'text-green-400';
    case 'debt': return 'text-blue-400';
    case 'gold': return 'text-yellow-400';
    case 'cash': return 'text-gray-400';
  }
};

export function Invest() {
  const [timeRange, setTimeRange] = useState<TimeRange>('1Y');

  const kpiData = useMemo((): KPIData => {
    const totalInvested = MOCK_SIPS.reduce((sum, sip) => sum + sip.totalInvested, 0) + 15_00_000; // lumpsum investments
    const currentValue = MOCK_SIPS.reduce((sum, sip) => sum + sip.currentValue, 0) + 25_00_000; // other holdings
    const equityValue = MOCK_SIPS.filter(s => s.category === 'equity').reduce((sum, s) => sum + s.currentValue, 0) + 20_00_000;
    const debtValue = MOCK_SIPS.filter(s => s.category === 'debt').reduce((sum, s) => sum + s.currentValue, 0) + 5_00_000;
    const goldValue = MOCK_SIPS.filter(s => s.category === 'gold').reduce((sum, s) => sum + s.currentValue, 0);
    const cashValue = 5_00_000;
    const totalGain = currentValue - totalInvested;
    const gainPercent = (totalGain / totalInvested) * 100;
    return { totalInvested, currentValue, totalGain, gainPercent, equityValue, debtValue, goldValue, cashValue };
  }, []);

  const allocationData = useMemo(() => {
    const total = kpiData.currentValue;
    return MOCK_ALLOCATION.map(a => ({
      ...a,
      value: total * (a.percentage / 100),
    }));
  }, [kpiData.currentValue]);

  const filteredHistory = useMemo(() => {
    const monthsMap: Record<TimeRange, number> = { '1M': 1, '3M': 3, '6M': 6, '1Y': 12, '3Y': 36, '5Y': 60, 'ALL': 999 };
    const months = monthsMap[timeRange];
    return MOCK_PORTFOLIO_HISTORY.slice(-months);
  }, [timeRange]);

  const portfolioChartData = filteredHistory.map(d => ({
    date: d.date,
    value: d.value,
  }));

  const allocationChartData = allocationData.map(a => ({
    label: a.label,
    value: a.value,
    percentage: a.percentage,
    color: a.color,
  }));

  const categoryChartData = MOCK_SIPS.map(s => ({
    name: s.fundName.length > 15 ? s.fundName.slice(0, 15) + '...' : s.fundName,
    invested: s.totalInvested,
    current: s.currentValue,
  }));

  const totalSIPAmount = MOCK_SIPS.filter(s => s.status === 'active').reduce((sum, s) => sum + s.amount, 0);
  const totalSIPReturns = MOCK_SIPS.filter(s => s.status === 'active').reduce((sum, s) => sum + s.returns, 0);
  const avgSIPReturn = MOCK_SIPS.filter(s => s.status === 'active').reduce((sum, s) => sum + s.returnsPercent, 0) / MOCK_SIPS.filter(s => s.status === 'active').length;

  return (
    <div className="research-workspace space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Wallet className="h-6 w-6 text-primary" aria-hidden="true" />
            Wealth & Invest
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Sample investment plan, holdings, SIPs, and transactions.
          </p>
        </div>
        <FeedStatus variant="info">Sample portfolio</FeedStatus>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-md">
        <KPICard
          title="Total Invested"
          value={formatCompactCurrency(kpiData.totalInvested)}
          icon={PiggyBank}
          color="text-muted-foreground"
        />
        <KPICard
          title="Current Value"
          value={formatCompactCurrency(kpiData.currentValue)}
          icon={TrendingUp}
          color="text-foreground"
        />
        <KPICard
          title="Total Gain"
          value={formatCompactCurrency(kpiData.totalGain)}
          subtitle={formatPercent(kpiData.gainPercent)}
          icon={kpiData.totalGain >= 0 ? TrendingUp : TrendingDown}
          color={kpiData.totalGain >= 0 ? 'text-bullish' : 'text-destructive'}
        />
        <KPICard
          title="Monthly SIP"
          value={formatCompactCurrency(totalSIPAmount)}
          subtitle={`${MOCK_SIPS.filter(s => s.status === 'active').length} active SIPs`}
          icon={Calendar}
          color="text-primary"
        />
      </div>

      {/* Portfolio Chart & Allocation */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-md">
        {/* Portfolio Value Chart */}
        <Card className="card-dashboard lg:col-span-2">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <BarChart2 className="h-4 w-4 text-primary" />
              Portfolio Growth
            </CardTitle>
            <Select
              aria-label="Portfolio chart period"
              value={timeRange}
              onChange={e => setTimeRange(e.target.value as TimeRange)}
              options={TIME_RANGE_OPTIONS.map(o => ({ value: o.value, label: o.label }))}
              placeholder="Timeframe"
              size="sm"
              className="w-28"
            />
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0">
            <div className="h-[300px]">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={portfolioChartData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="portfolioFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="var(--color-info)" stopOpacity={0.45} />
                        <stop offset="100%" stopColor="var(--color-info)" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="var(--color-chart-grid)" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="date"
                      tick={{ fill: 'var(--color-chart-text-muted)', fontSize: 10 }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <YAxis
                      tickFormatter={(value) => formatCompactCurrency(Number(value))}
                      tick={{ fill: 'var(--color-chart-text-muted)', fontSize: 10 }}
                      axisLine={false}
                      tickLine={false}
                      width={72}
                    />
                    <RechartsTooltip
                      formatter={(value) => [`Portfolio: ${formatCompactCurrency(Number(value))}`, '']}
                      contentStyle={{
                        backgroundColor: 'var(--color-card)',
                        border: '1px solid var(--color-chart-grid)',
                        borderRadius: 8,
                        fontSize: 12,
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="value"
                      stroke="var(--color-info)"
                      strokeWidth={2}
                      fill="url(#portfolioFill)"
                      dot={false}
                      activeDot={{ r: 4 }}
                    />
                  </AreaChart>
                </ResponsiveContainer>
            </div>
          </CardBody>
        </Card>

        {/* Allocation Donut */}
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <PieChart className="h-4 w-4 text-primary" />
              Allocation
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0">
            <div className="h-[280px] flex items-center justify-center">
                <ResponsiveContainer width="100%" height="100%">
                  <RechartsPieChart>
                    <Pie
                      data={allocationChartData}
                      dataKey="value"
                      nameKey="label"
                      innerRadius="70%"
                      outerRadius="100%"
                      paddingAngle={2}
                      stroke="none"
                    >
                      {allocationChartData.map((entry) => (
                        <Cell key={entry.label} fill={entry.color} />
                      ))}
                    </Pie>
                    <RechartsTooltip
                      formatter={(value, _name, item) => {
                        const percentage = (item?.payload as { percentage?: number } | undefined)?.percentage;
                        return [
                          `${formatCompactCurrency(Number(value))}${percentage !== undefined ? ` (${percentage.toFixed(1)}%)` : ''}`,
                          (item?.payload as { label?: string } | undefined)?.label ?? '',
                        ];
                      }}
                      contentStyle={{
                        backgroundColor: 'var(--color-card)',
                        border: '1px solid var(--color-chart-grid)',
                        borderRadius: 8,
                        fontSize: 12,
                      }}
                    />
                  </RechartsPieChart>
                </ResponsiveContainer>
            </div>
            <div className="mt-lg space-y-sm">
              {allocationData.map((alloc) => (
                <AllocationRow key={alloc.type} alloc={alloc} target={alloc.targetPercentage} />
              ))}
            </div>
          </CardBody>
        </Card>
      </div>

      {/* Category Performance & SIP Tracker */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-md">
        {/* SIP Performance by Fund */}
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <DollarSign className="h-4 w-4 text-primary" />
              SIP Tracker
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0">
            <div className="space-y-sm mb-md">
              {MOCK_SIPS.filter(s => s.status === 'active').map((sip) => (
                <SIPRow key={sip.id} sip={sip} />
              ))}
            </div>
            <div className="pt-md border-t border-border/50 space-y-xs text-sm">
              <div className="flex justify-between text-muted-foreground">
                <span>Total SIP Amount</span>
                <span className="font-semibold text-foreground">{formatCompactCurrency(totalSIPAmount)}</span>
              </div>
              <div className="flex justify-between text-muted-foreground">
                <span>Total Returns</span>
                <span className="font-semibold text-bullish">{formatCompactCurrency(totalSIPReturns)}</span>
              </div>
              <div className="flex justify-between text-muted-foreground">
                <span>Avg Return</span>
                <span className="font-semibold text-bullish">{formatPercent(avgSIPReturn)}</span>
              </div>
            </div>
          </CardBody>
        </Card>

        {/* Category Performance */}
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <PieChart className="h-4 w-4 text-primary" />
              Fund Performance
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0">
            <div className="h-[280px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={categoryChartData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                    <CartesianGrid stroke="var(--color-chart-grid)" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="name"
                      tick={{ fill: 'var(--color-chart-text-muted)', fontSize: 10 }}
                      axisLine={false}
                      tickLine={false}
                      interval={0}
                      angle={-20}
                      textAnchor="end"
                      height={60}
                    />
                    <YAxis
                      tickFormatter={(value) => formatCompactCurrency(Number(value))}
                      tick={{ fill: 'var(--color-chart-text-muted)', fontSize: 10 }}
                      axisLine={false}
                      tickLine={false}
                      width={72}
                    />
                    <RechartsTooltip
                      formatter={(value) => formatCompactCurrency(Number(value))}
                      contentStyle={{
                        backgroundColor: 'var(--color-card)',
                        border: '1px solid var(--color-chart-grid)',
                        borderRadius: 8,
                        fontSize: 12,
                      }}
                    />
                    <Bar dataKey="invested" name="Invested" fill="var(--color-volume)" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="current" name="Current Value" fill="var(--color-info)" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
            </div>
          </CardBody>
        </Card>
      </div>

      {/* Goals Tracker */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Target className="h-4 w-4 text-primary" />
            Goal Tracker
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg pt-0">
          <ResearchTableRegion label="Sample goals, scroll for more columns">
            <table className="w-full text-sm" aria-label="Sample goals">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Goal</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Category</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Target</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Current</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Progress</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Monthly SIP</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Target Date</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {MOCK_GOALS.map((goal, index) => {
                  const statusConfig = STATUS_COLORS[goal.status];
                  const StatusIcon = statusConfig.icon;
                  return (
                    <tr key={goal.id} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-medium text-foreground">{goal.name}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="default" size="sm" className={cn('text-[10px]', getCategoryColor(goal.category))}>
                          {goal.category.charAt(0).toUpperCase() + goal.category.slice(1)}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatCompactCurrency(goal.targetAmount)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatCompactCurrency(goal.currentAmount)}</td>
                      <td className="px-4 py-3 text-center">
                        <div className="w-24 mx-auto">
                          <div className="h-2 bg-muted rounded-full overflow-hidden">
                            <div
                              className="h-full bg-primary rounded-full transition-[width]"
                              style={{ width: `${goal.progress}%` }}
                            />
                          </div>
                          <span className="text-xs font-mono text-muted-foreground mt-xs block text-center">{goal.progress}%</span>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatCompactCurrency(goal.monthlySIP)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatDate(goal.targetDate)}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="default" size="sm" className={cn(statusConfig.bg, statusConfig.text, 'text-[10px]')}>
                          <StatusIcon className="h-2.5 w-2.5 mr-1" />
                          {goal.status === 'on-track' ? 'On Track' : goal.status === 'behind' ? 'Behind' : goal.status === 'achieved' ? 'Achieved' : 'At Risk'}
                        </Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>

      {/* Recent Investments */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <ExternalLink className="h-4 w-4 text-primary" />
            Recent Activity
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg pt-0">
          <ResearchTableRegion label="Sample investment transactions, scroll for more columns">
            <table className="w-full text-sm" aria-label="Sample investment transactions">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Date</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Type</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Investment</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Category</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Amount</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Units</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Price</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {MOCK_RECENT.map((inv, index) => {
                  const TypeIcon = getInvestmentTypeIcon(inv.type);
                  return (
                    <tr key={inv.id} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-mono text-sm text-muted-foreground">{formatDate(inv.date)}</td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-sm">
                          <TypeIcon className={cn('h-3.5 w-3.5', getInvestmentTypeColor(inv.type))} />
                          <span className="text-sm capitalize font-medium">{inv.type}</span>
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <p className="font-medium text-foreground truncate max-w-[180px]">{inv.name}</p>
                        <p className="text-xs font-mono text-muted-foreground">{formatStockSymbol(inv.symbol)}</p>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="default" size="sm" className={cn('text-[10px]', getCategoryColor(inv.category))}>
                          {inv.category.charAt(0).toUpperCase() + inv.category.slice(1)}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">
                        {inv.type === 'redemption' ? '-' : '+'}{formatCompactCurrency(inv.amount)}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">
                        {inv.units ? inv.units.toFixed(2) : '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">
                        {inv.price ? `₹${inv.price.toFixed(2)}` : '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>

      <div className="flex flex-wrap gap-2">
        <Button variant="outline" asChild><Link to="/mutual-funds">Browse mutual funds</Link></Button>
        <Button variant="outline" asChild><Link to="/calculators">Open calculators</Link></Button>
      </div>
    </div>
  );
}

function KPICard({ title, value, subtitle, icon: Icon, color }: { title: string; value: string; subtitle?: string; icon: typeof TrendingUp; color: string }) {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-xs text-muted-foreground uppercase tracking-wide mb-xs">{title}</p>
            <p className="font-bold font-mono text-xl text-foreground">{value}</p>
            {subtitle && <p className="text-sm font-mono mt-xs" style={{ color }}>{subtitle}</p>}
          </div>
          <Icon className={cn('h-6 w-6', color)} aria-hidden="true" />
        </div>
      </CardBody>
    </Card>
  );
}

function AllocationRow({ alloc, target }: { alloc: Allocation; target: number }) {
  const diff = alloc.percentage - target;
  return (
    <div className="flex items-center gap-sm">
      <div className="w-3 h-3 rounded-full flex-shrink-0" style={{ backgroundColor: alloc.color }} />
      <span className="text-sm text-foreground font-medium w-20 truncate">{alloc.label}</span>
      <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
        <div
          className="h-full rounded-full transition-[width]"
          style={{ width: `${alloc.percentage}%`, backgroundColor: alloc.color }}
        />
      </div>
      <span className="text-sm font-mono text-foreground w-14 text-right">{alloc.percentage}%</span>
      <span className={cn('text-xs font-mono px-1.5 py-0.5 rounded', diff > 0 ? 'text-bullish bg-bullish/10' : diff < 0 ? 'text-destructive bg-destructive/10' : 'text-muted-foreground bg-muted')}>
        {diff > 0 ? '+' : ''}{diff.toFixed(1)}%
      </span>
    </div>
  );
}

function SIPRow({ sip }: { sip: SIP }) {
  const statusConfig = SIP_STATUS_COLORS[sip.status];
  return (
    <div className="p-sm bg-muted/30 rounded-lg">
      <div className="flex items-center justify-between mb-xs">
        <p className="font-medium text-foreground truncate max-w-[160px]">{sip.fundName}</p>
        <Badge variant="default" size="sm" className={cn(statusConfig.bg, statusConfig.text, 'text-[10px]')}>
          {sip.status.charAt(0).toUpperCase() + sip.status.slice(1)}
        </Badge>
      </div>
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>{formatCompactCurrency(sip.amount)}/{sip.frequency}</span>
        <span className="font-mono text-foreground">{formatPercent(sip.returnsPercent)}</span>
      </div>
      <div className="flex items-center justify-between text-xs text-muted-foreground mt-xs">
        <span>Invested: {formatCompactCurrency(sip.totalInvested)}</span>
        <span className="font-mono text-foreground">Value: {formatCompactCurrency(sip.currentValue)}</span>
      </div>
      <div className="mt-xs h-1.5 bg-muted rounded-full overflow-hidden">
        <div
          className="h-full bg-primary rounded-full"
          style={{ width: `${Math.min((sip.currentValue / sip.totalInvested) * 100, 200)}%` }}
        />
      </div>
    </div>
  );
}

export default Invest;
