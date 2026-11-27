'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Briefcase, TrendingUp, TrendingDown, DollarSign, PieChart, BarChart2, RefreshCw, Loader2, ExternalLink, AlertTriangle, Search } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';

type Holding = {
  id: string;
  symbol: string;
  name: string;
  quantity: number;
  avgPrice: number;
  currentPrice: number;
  invested: number;
  currentValue: number;
  pnl: number;
  pnlPercent: number;
  dayChange: number;
  dayChangePercent: number;
  sector: string;
  marketCap: string;
  weight: number;
};

type SectorExposure = {
  sector: string;
  value: number;
  percentage: number;
  color: string;
  holdings: number;
};

type PortfolioSummary = {
  totalInvested: number;
  currentValue: number;
  totalPnL: number;
  totalPnLPercent: number;
  dayPnL: number;
  dayPnLPercent: number;
  realizedPnL: number;
  unrealizedPnL: number;
  cash: number;
};

const MOCK_HOLDINGS: Holding[] = [
  {
    id: '1',
    symbol: 'RELIANCE',
    name: 'Reliance Industries Ltd',
    quantity: 250,
    avgPrice: 2450.00,
    currentPrice: 2980.40,
    invested: 612500,
    currentValue: 745100,
    pnl: 132600,
    pnlPercent: 21.65,
    dayChange: 6250,
    dayChangePercent: 0.85,
    sector: 'Energy',
    marketCap: 'Large Cap',
    weight: 18.5,
  },
  {
    id: '2',
    symbol: 'TCS',
    name: 'Tata Consultancy Services',
    quantity: 180,
    avgPrice: 3420.50,
    currentPrice: 4120.10,
    invested: 615690,
    currentValue: 741618,
    pnl: 125928,
    pnlPercent: 20.45,
    dayChange: 7560,
    dayChangePercent: 1.03,
    sector: 'IT',
    marketCap: 'Large Cap',
    weight: 18.4,
  },
  {
    id: '3',
    symbol: 'HDFCBANK',
    name: 'HDFC Bank Ltd',
    quantity: 300,
    avgPrice: 1520.00,
    currentPrice: 1742.60,
    invested: 456000,
    currentValue: 522780,
    pnl: 66780,
    pnlPercent: 14.64,
    dayChange: 4950,
    dayChangePercent: 0.96,
    sector: 'Banking',
    marketCap: 'Large Cap',
    weight: 13.0,
  },
  {
    id: '4',
    symbol: 'INFY',
    name: 'Infosys Ltd',
    quantity: 220,
    avgPrice: 1680.00,
    currentPrice: 1845.00,
    invested: 369600,
    currentValue: 405900,
    pnl: 36300,
    pnlPercent: 9.82,
    dayChange: -3300,
    dayChangePercent: -0.81,
    sector: 'IT',
    marketCap: 'Large Cap',
    weight: 10.1,
  },
  {
    id: '5',
    symbol: 'ICICIBANK',
    name: 'ICICI Bank Ltd',
    quantity: 400,
    avgPrice: 980.50,
    currentPrice: 1089.30,
    invested: 392200,
    currentValue: 435720,
    pnl: 43520,
    pnlPercent: 11.10,
    dayChange: 13600,
    dayChangePercent: 1.26,
    sector: 'Banking',
    marketCap: 'Large Cap',
    weight: 10.8,
  },
  {
    id: '6',
    symbol: 'SBIN',
    name: 'State Bank of India',
    quantity: 500,
    avgPrice: 620.00,
    currentPrice: 825.40,
    invested: 310000,
    currentValue: 412700,
    pnl: 102700,
    pnlPercent: 33.13,
    dayChange: 3750,
    dayChangePercent: 0.92,
    sector: 'Banking',
    marketCap: 'Large Cap',
    weight: 10.2,
  },
  {
    id: '7',
    symbol: 'BHARTIARTL',
    name: 'Bharti Airtel Ltd',
    quantity: 280,
    avgPrice: 980.00,
    currentPrice: 1456.70,
    invested: 274400,
    currentValue: 407876,
    pnl: 133476,
    pnlPercent: 48.64,
    dayChange: -4760,
    dayChangePercent: -1.15,
    sector: 'Telecom',
    marketCap: 'Large Cap',
    weight: 10.1,
  },
  {
    id: '8',
    symbol: 'ITC',
    name: 'ITC Ltd',
    quantity: 600,
    avgPrice: 380.00,
    currentPrice: 468.25,
    invested: 228000,
    currentValue: 280950,
    pnl: 52950,
    pnlPercent: 23.22,
    dayChange: 840,
    dayChangePercent: 0.30,
    sector: 'FMCG',
    marketCap: 'Large Cap',
    weight: 7.0,
  },
  {
    id: '9',
    symbol: 'LT',
    name: 'Larsen & Toubro Ltd',
    quantity: 100,
    avgPrice: 2850.00,
    currentPrice: 3456.80,
    invested: 285000,
    currentValue: 345680,
    pnl: 60680,
    pnlPercent: 21.29,
    dayChange: 5770,
    dayChangePercent: 1.70,
    sector: 'Capital Goods',
    marketCap: 'Large Cap',
    weight: 8.6,
  },
  {
    id: '10',
    symbol: 'AXISBANK',
    name: 'Axis Bank Ltd',
    quantity: 200,
    avgPrice: 950.00,
    currentPrice: 1156.90,
    invested: 190000,
    currentValue: 231380,
    pnl: 41380,
    pnlPercent: 21.78,
    dayChange: -560,
    dayChangePercent: -0.24,
    sector: 'Banking',
    marketCap: 'Large Cap',
    weight: 5.7,
  },
];

const SECTOR_COLORS: Record<string, string> = {
  'Energy': '#F59E0B',
  'IT': '#3B82F6',
  'Banking': '#22C55E',
  'Telecom': '#8B5CF6',
  'FMCG': '#EC4899',
  'Capital Goods': '#06B6D4',
};

const formatCurrency = (value: number): string => {
  if (value >= 1_00_00_000) return `₹${(value / 1_00_00_000).toFixed(2)} Cr`;
  if (value >= 1_00_000) return `₹${(value / 1_00_000).toFixed(2)} L`;
  if (value >= 1_000) return `₹${(value / 1_000).toFixed(1)} K`;
  return `₹${value.toLocaleString('en-IN')}`;
};

const formatPercent = (value: number): string => {
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
};

const formatNumber = (value: number): string => {
  return value.toLocaleString('en-IN');
};

export function Portfolio() {
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState('');
  const [sortConfig, setSortConfig] = useState<{ key: keyof Holding; direction: 'asc' | 'desc' }>({ key: 'weight', direction: 'desc' });
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setLastUpdated(new Date());
    } catch {
      // Error handling can be added here if needed
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const summary = useMemo((): PortfolioSummary => {
    const totalInvested = MOCK_HOLDINGS.reduce((sum, h) => sum + h.invested, 0);
    const currentValue = MOCK_HOLDINGS.reduce((sum, h) => sum + h.currentValue, 0);
    const totalPnL = currentValue - totalInvested;
    const totalPnLPercent = (totalPnL / totalInvested) * 100;
    const dayPnL = MOCK_HOLDINGS.reduce((sum, h) => sum + h.dayChange, 0);
    const dayPnLPercent = (dayPnL / (currentValue - dayPnL)) * 100;
    const cash = 5_00_000; // Cash component
    return {
      totalInvested,
      currentValue: currentValue + cash,
      totalPnL,
      totalPnLPercent,
      dayPnL,
      dayPnLPercent,
      realizedPnL: 1_25_000,
      unrealizedPnL: totalPnL,
      cash,
    };
  }, []);

  const sectorExposure = useMemo((): SectorExposure[] => {
    const sectorMap = new Map<string, { value: number; holdings: number }>();
    MOCK_HOLDINGS.forEach(h => {
      const existing = sectorMap.get(h.sector) || { value: 0, holdings: 0 };
      sectorMap.set(h.sector, {
        value: existing.value + h.currentValue,
        holdings: existing.holdings + 1,
      });
    });
    const totalValue = Array.from(sectorMap.values()).reduce((sum, s) => sum + s.value, 0);
    return Array.from(sectorMap.entries())
      .map(([sector, data]) => ({
        sector,
        value: data.value,
        percentage: (data.value / totalValue) * 100,
        color: SECTOR_COLORS[sector] || '#6B7280',
        holdings: data.holdings,
      }))
      .sort((a, b) => b.value - a.value);
  }, []);

  const filteredHoldings = useMemo(() => {
    let result = [...MOCK_HOLDINGS];
    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(h =>
        h.symbol.toLowerCase().includes(query) ||
        h.name.toLowerCase().includes(query) ||
        h.sector.toLowerCase().includes(query)
      );
    }
    result.sort((a, b) => {
      const aVal = a[sortConfig.key];
      const bVal = b[sortConfig.key];
      const direction = sortConfig.direction === 'asc' ? 1 : -1;
      if (typeof aVal === 'number' && typeof bVal === 'number') {
        return (aVal - bVal) * direction;
      }
      return String(aVal).localeCompare(String(bVal)) * direction;
    });
    return result;
  }, [searchQuery, sortConfig]);

  const handleSort = useCallback((key: keyof Holding) => {
    setSortConfig(prev => ({
      key,
      direction: prev.key === key && prev.direction === 'desc' ? 'asc' : 'desc',
    }));
  }, []);

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Briefcase className="h-6 w-6 text-primary" aria-hidden="true" />
            Portfolio & Holdings
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Real-time equity portfolio tracking, sector exposure breakdown, and capital distribution
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
          </span>
        </div>
      </div>

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-md">
        <KPICard
          title="Total Invested"
          value={formatCurrency(summary.totalInvested)}
          icon={DollarSign}
          color="text-muted-foreground"
        />
        <KPICard
          title="Current Value"
          value={formatCurrency(summary.currentValue)}
          icon={TrendingUp}
          color="text-foreground"
        />
        <KPICard
          title="Total P&L"
          value={formatCurrency(summary.totalPnL)}
          subtitle={formatPercent(summary.totalPnLPercent)}
          icon={summary.totalPnL >= 0 ? TrendingUp : TrendingDown}
          color={summary.totalPnL >= 0 ? 'text-bullish' : 'text-destructive'}
        />
        <KPICard
          title="Day P&L"
          value={formatCurrency(summary.dayPnL)}
          subtitle={formatPercent(summary.dayPnLPercent)}
          icon={summary.dayPnL >= 0 ? TrendingUp : TrendingDown}
          color={summary.dayPnL >= 0 ? 'text-bullish' : 'text-destructive'}
        />
      </div>

      {/* Sector Exposure & Holdings Table */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-md">
        {/* Sector Exposure */}
        <Card className="card-dashboard lg:col-span-1">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <PieChart className="h-4 w-4 text-primary" />
              Sector Exposure
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0">
            <div className="space-y-sm">
              {sectorExposure.map((sector) => (
                <SectorRow key={sector.sector} sector={sector} />
              ))}
            </div>
            <div className="pt-md border-t border-border/50 text-sm text-muted-foreground">
              <p>Total: {formatCurrency(sectorExposure.reduce((sum, s) => sum + s.value, 0))}</p>
            </div>
          </CardBody>
        </Card>

        {/* Holdings Table */}
        <Card className="card-dashboard lg:col-span-2">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <BarChart2 className="h-4 w-4 text-primary" />
              Holdings ({filteredHoldings.length})
            </CardTitle>
            <div className="flex items-center gap-sm">
              <div className="relative">
                <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground pointer-events-none" />
                <Input
                  type="text"
                  placeholder="Search holdings..."
                  value={searchQuery}
                  onChange={e => setSearchQuery(e.target.value)}
                  className="pl-8 pr-2 py-1.5 text-sm w-48"
                />
              </div>
            </div>
          </CardHeader>
          <CardBody className="p-0">
            {isLoading ? (
              <div className="h-[400px] flex items-center justify-center">
                <Loader2 className="h-8 w-8 animate-spin text-primary" />
              </div>
            ) : filteredHoldings.length === 0 ? (
              <div className="h-[200px] flex flex-col items-center justify-center text-center">
                <AlertTriangle className="h-12 w-12 text-muted-foreground/50 mb-md" />
                <p className="text-muted-foreground">No holdings match your search</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full" role="table">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('symbol')} className="flex items-center gap-1 hover:text-foreground transition-colors">
                          Symbol {sortConfig.key === 'symbol' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Name</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Qty</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Avg Price</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">LTP</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Invested</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Current</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('pnl')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          P&L {sortConfig.key === 'pnl' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Day Chg</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Weight</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Sector</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {filteredHoldings.map((holding, index) => (
                      <tr key={holding.id} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                        <td className="px-4 py-3 font-semibold text-foreground font-mono">{holding.symbol}</td>
                        <td className="px-4 py-3">
                          <p className="text-sm font-medium text-foreground truncate max-w-[180px]">{holding.name}</p>
                        </td>
                        <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{formatNumber(holding.quantity)}</td>
                        <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">{formatCurrency(holding.avgPrice)}</td>
                        <td className="px-4 py-3 text-center font-mono text-sm font-semibold text-foreground">{formatCurrency(holding.currentPrice)}</td>
                        <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">{formatCurrency(holding.invested)}</td>
                        <td className="px-4 py-3 text-center font-mono text-sm font-semibold text-foreground">{formatCurrency(holding.currentValue)}</td>
                        <td className="px-4 py-3 text-center">
                          <span className={cn('font-bold font-mono text-sm', holding.pnl >= 0 ? 'text-bullish' : 'text-destructive')}>
                            {formatCurrency(holding.pnl)} ({formatPercent(holding.pnlPercent)})
                          </span>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <span className={cn('font-bold font-mono text-sm', holding.dayChange >= 0 ? 'text-bullish' : 'text-destructive')}>
                            {formatPercent(holding.dayChangePercent)}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-center font-mono text-sm font-semibold text-muted-foreground">{holding.weight.toFixed(1)}%</td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant="default" size="sm" className="text-[10px]" style={{ backgroundColor: `${SECTOR_COLORS[holding.sector]}20`, color: SECTOR_COLORS[holding.sector] }}>
                            {holding.sector}
                          </Badge>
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

      {/* Summary Details */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">P&L Breakdown</CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0 space-y-md">
            <PnLRow label="Unrealized P&L" value={summary.unrealizedPnL} positive={summary.unrealizedPnL >= 0} />
            <PnLRow label="Realized P&L" value={summary.realizedPnL} positive={summary.realizedPnL >= 0} />
            <PnLRow label="Day P&L" value={summary.dayPnL} positive={summary.dayPnL >= 0} />
            <PnLRow label="Cash Balance" value={summary.cash} positive />
            <div className="pt-md border-t border-border/50">
              <PnLRow label="Net Portfolio Value" value={summary.currentValue} positive={summary.totalPnL >= 0} isTotal />
            </div>
          </CardBody>
        </Card>

        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Quick Actions</CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-md">
              <QuickAction title="Rebalance" description="Adjust to target allocation" icon={TrendingUp} />
              <QuickAction title="Tax Harvest" description="Optimize capital gains" icon={DollarSign} />
              <QuickAction title="Export Report" description="Download portfolio CSV" icon={ExternalLink} />
              <QuickAction title="Set Alerts" description="Price & P&L notifications" icon={AlertTriangle} />
            </div>
          </CardBody>
        </Card>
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

function SectorRow({ sector }: { sector: SectorExposure }) {
  return (
    <div className="space-y-xs">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-sm">
          <div className="w-3 h-3 rounded-full flex-shrink-0" style={{ backgroundColor: sector.color }} />
          <span className="text-sm text-foreground font-medium">{sector.sector}</span>
          <Badge variant="default" size="sm" className="text-[10px] text-muted-foreground">{sector.holdings} stocks</Badge>
        </div>
        <span className="text-sm font-mono text-foreground">{formatCurrency(sector.value)}</span>
      </div>
      <div className="flex items-center gap-sm">
        <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
          <div className="h-full rounded-full transition-all" style={{ width: `${sector.percentage}%`, backgroundColor: sector.color }} />
        </div>
        <span className="text-sm font-mono text-foreground w-14 text-right">{sector.percentage.toFixed(1)}%</span>
      </div>
    </div>
  );
}

function PnLRow({ label, value, positive, isTotal }: { label: string; value: number; positive: boolean; isTotal?: boolean }) {
  return (
    <div className="flex items-center justify-between" style={{ fontWeight: isTotal ? 'bold' : 'normal', fontSize: isTotal ? '1.125rem' : '0.875rem' }}>
      <span className={cn('text-foreground', isTotal && 'font-semibold')}>{label}</span>
      <span className={cn('font-mono', positive ? 'text-bullish' : 'text-destructive', isTotal && 'font-bold')}>
        {formatCurrency(value)}
      </span>
    </div>
  );
}

function QuickAction({ title, description, icon: Icon }: { title: string; description: string; icon: typeof TrendingUp }) {
  return (
    <button className="p-md bg-muted/30 rounded-lg border border-border/50 hover:border-primary/50 hover:bg-muted/50 transition-colors text-left">
      <div className="flex items-center gap-sm mb-sm">
        <Icon className="h-5 w-5 text-primary" aria-hidden="true" />
        <span className="font-semibold text-foreground">{title}</span>
      </div>
      <p className="text-xs text-muted-foreground">{description}</p>
    </button>
  );
}

export default Portfolio;