'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { FileSpreadsheet, Loader2, Calendar, TrendingUp, TrendingDown, RefreshCw, Filter, Search, Target, DollarSign, AlertTriangle, ExternalLink } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';

type ResultStatus = 'upcoming' | 'beat' | 'miss' | 'inline' | 'all';
type ResultPeriod = 'Q1' | 'Q2' | 'Q3' | 'Q4' | 'FY';
type SortDirection = 'asc' | 'desc';
type SortKey = 'company' | 'period' | 'reportDate' | 'consensusEPS' | 'actualEPS' | 'surprise' | 'surprisePercent' | 'marketCap';

interface QuarterlyResult {
  id: string;
  symbol: string;
  company: string;
  period: ResultPeriod;
  fiscalYear: string;
  reportDate: string;
  reportTime: string; // 'pre-market' | 'post-market' | 'during-market'
  consensusEPS: number | null;
  actualEPS: number | null;
  surprise: number | null;
  surprisePercent: number | null;
  revenueConsensus: number | null;
  revenueActual: number | null;
  revenueSurprisePercent: number | null;
  status: ResultStatus;
  sector: string;
  marketCap: number;
  yoyEPSGrowth: number | null;
  yoyRevenueGrowth: number | null;
  guidance: string | null;
}

const MOCK_RESULTS: QuarterlyResult[] = [
  {
    id: '1',
    symbol: 'TCS',
    company: 'Tata Consultancy Services',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-11',
    reportTime: 'post-market',
    consensusEPS: 32.50,
    actualEPS: 33.20,
    surprise: 0.70,
    surprisePercent: 2.15,
    revenueConsensus: 61200,
    revenueActual: 61500,
    revenueSurprisePercent: 0.49,
    status: 'beat',
    sector: 'IT',
    marketCap: 14_90_00_00_00_000,
    yoyEPSGrowth: 8.2,
    yoyRevenueGrowth: 4.5,
    guidance: 'FY25 revenue growth 8-10% in CC terms',
  },
  {
    id: '2',
    symbol: 'INFY',
    company: 'Infosys',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-11',
    reportTime: 'post-market',
    consensusEPS: 18.80,
    actualEPS: 18.20,
    surprise: -0.60,
    surprisePercent: -3.19,
    revenueConsensus: 39500,
    revenueActual: 39200,
    revenueSurprisePercent: -0.76,
    status: 'miss',
    sector: 'IT',
    marketCap: 7_65_00_00_00_000,
    yoyEPSGrowth: 5.1,
    yoyRevenueGrowth: 1.3,
    guidance: 'FY25 revenue growth 4-7% in CC terms',
  },
  {
    id: '3',
    symbol: 'HDFCBANK',
    company: 'HDFC Bank',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-16',
    reportTime: 'post-market',
    consensusEPS: 22.40,
    actualEPS: 22.40,
    surprise: 0.00,
    surprisePercent: 0.00,
    revenueConsensus: 48500,
    revenueActual: 48500,
    revenueSurprisePercent: 0.00,
    status: 'inline',
    sector: 'Banking',
    marketCap: 9_75_00_00_00_000,
    yoyEPSGrowth: 22.8,
    yoyRevenueGrowth: 34.2,
    guidance: 'Credit growth 15-17%, NIM stable',
  },
  {
    id: '4',
    symbol: 'ICICIBANK',
    company: 'ICICI Bank',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-20',
    reportTime: 'post-market',
    consensusEPS: 12.80,
    actualEPS: 13.50,
    surprise: 0.70,
    surprisePercent: 5.47,
    revenueConsensus: 38200,
    revenueActual: 39100,
    revenueSurprisePercent: 2.36,
    status: 'beat',
    sector: 'Banking',
    marketCap: 8_65_00_00_00_000,
    yoyEPSGrowth: 35.4,
    yoyRevenueGrowth: 24.8,
    guidance: 'Loan growth 15-20%, asset quality improving',
  },
  {
    id: '5',
    symbol: 'RELIANCE',
    company: 'Reliance Industries',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-19',
    reportTime: 'post-market',
    consensusEPS: 18.50,
    actualEPS: 19.20,
    surprise: 0.70,
    surprisePercent: 3.78,
    revenueConsensus: 245000,
    revenueActual: 248000,
    revenueSurprisePercent: 1.22,
    status: 'beat',
    sector: 'Energy',
    marketCap: 20_15_00_00_00_000,
    yoyEPSGrowth: 12.5,
    yoyRevenueGrowth: 3.2,
    guidance: 'O2C margins improving, retail growth strong',
  },
  {
    id: '6',
    symbol: 'HINDUNILVR',
    company: 'Hindustan Unilever',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-18',
    reportTime: 'pre-market',
    consensusEPS: 12.40,
    actualEPS: 11.80,
    surprise: -0.60,
    surprisePercent: -4.84,
    revenueConsensus: 15800,
    revenueActual: 15400,
    revenueSurprisePercent: -2.53,
    status: 'miss',
    sector: 'FMCG',
    marketCap: 6_05_00_00_00_000,
    yoyEPSGrowth: -2.1,
    yoyRevenueGrowth: -0.8,
    guidance: 'Rural recovery gradual, premiumization focus',
  },
  {
    id: '7',
    symbol: 'ITC',
    company: 'ITC',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-25',
    reportTime: 'pre-market',
    consensusEPS: 5.20,
    actualEPS: 5.45,
    surprise: 0.25,
    surprisePercent: 4.81,
    revenueConsensus: 18500,
    revenueActual: 18900,
    revenueSurprisePercent: 2.16,
    status: 'beat',
    sector: 'FMCG',
    marketCap: 5_80_00_00_00_000,
    yoyEPSGrowth: 15.2,
    yoyRevenueGrowth: 2.8,
    guidance: 'Cigarette volume stable, FMCG growth 8-10%',
  },
  {
    id: '8',
    symbol: 'SBIN',
    company: 'State Bank of India',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-02-02',
    reportTime: 'post-market',
    consensusEPS: 16.80,
    actualEPS: 17.20,
    surprise: 0.40,
    surprisePercent: 2.38,
    revenueConsensus: 42500,
    revenueActual: 43200,
    revenueSurprisePercent: 1.65,
    status: 'beat',
    sector: 'Banking',
    marketCap: 7_00_00_00_00_000,
    yoyEPSGrowth: 28.7,
    yoyRevenueGrowth: 19.4,
    guidance: 'Credit growth 14-16%, slippages contained',
  },
  {
    id: '9',
    symbol: 'BHARTIARTL',
    company: 'Bharti Airtel',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-02-05',
    reportTime: 'post-market',
    consensusEPS: 2.80,
    actualEPS: 2.95,
    surprise: 0.15,
    surprisePercent: 5.36,
    revenueConsensus: 37500,
    revenueActual: 38200,
    revenueSurprisePercent: 1.87,
    status: 'beat',
    sector: 'Telecom',
    marketCap: 6_65_00_00_00_000,
    yoyEPSGrowth: 42.5,
    yoyRevenueGrowth: 6.8,
    guidance: 'ARPU improvement, 5G monetization',
  },
  {
    id: '10',
    symbol: 'KOTAKBANK',
    company: 'Kotak Mahindra Bank',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-20',
    reportTime: 'post-market',
    consensusEPS: 19.50,
    actualEPS: 18.80,
    surprise: -0.70,
    surprisePercent: -3.59,
    revenueConsensus: 14800,
    revenueActual: 14500,
    revenueSurprisePercent: -2.03,
    status: 'miss',
    sector: 'Banking',
    marketCap: 3_85_00_00_00_000,
    yoyEPSGrowth: 18.2,
    yoyRevenueGrowth: 12.5,
    guidance: 'NIM stable, loan growth 16-18%',
  },
  {
    id: '11',
    symbol: 'LT',
    company: 'Larsen & Toubro',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-30',
    reportTime: 'post-market',
    consensusEPS: 38.50,
    actualEPS: 38.50,
    surprise: 0.00,
    surprisePercent: 0.00,
    revenueConsensus: 58500,
    revenueActual: 58500,
    revenueSurprisePercent: 0.00,
    status: 'inline',
    sector: 'Capital Goods',
    marketCap: 4_75_00_00_00_000,
    yoyEPSGrowth: 22.1,
    yoyRevenueGrowth: 18.7,
    guidance: 'Order inflow ₹2L Cr+, margin expansion',
  },
  {
    id: '12',
    symbol: 'BAJFINANCE',
    company: 'Bajaj Finance',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-31',
    reportTime: 'post-market',
    consensusEPS: 85.50,
    actualEPS: 88.20,
    surprise: 2.70,
    surprisePercent: 3.16,
    revenueConsensus: 14200,
    revenueActual: 14600,
    revenueSurprisePercent: 2.82,
    status: 'beat',
    sector: 'Financial Services',
    marketCap: 4_85_00_00_00_000,
    yoyEPSGrowth: 24.5,
    yoyRevenueGrowth: 31.2,
    guidance: 'AUM growth 25%+, asset quality stable',
  },
  {
    id: '13',
    symbol: 'SUNPHARMA',
    company: 'Sun Pharmaceutical',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-02-01',
    reportTime: 'post-market',
    consensusEPS: 15.20,
    actualEPS: 15.80,
    surprise: 0.60,
    surprisePercent: 3.95,
    revenueConsensus: 12500,
    revenueActual: 12800,
    revenueSurprisePercent: 2.40,
    status: 'beat',
    sector: 'Pharma',
    marketCap: 3_55_00_00_00_000,
    yoyEPSGrowth: 18.7,
    yoyRevenueGrowth: 9.3,
    guidance: 'US specialty pipeline, Taro integration',
  },
  {
    id: '14',
    symbol: 'TITAN',
    company: 'Titan Company',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-02-06',
    reportTime: 'post-market',
    consensusEPS: 12.80,
    actualEPS: 13.50,
    surprise: 0.70,
    surprisePercent: 5.47,
    revenueConsensus: 13500,
    revenueActual: 14200,
    revenueSurprisePercent: 5.19,
    status: 'beat',
    sector: 'Consumer Durables',
    marketCap: 3_27_00_00_00_000,
    yoyEPSGrowth: 28.4,
    yoyRevenueGrowth: 22.8,
    guidance: 'Jewellery growth 15-20%, watches strong',
  },
  {
    id: '15',
    symbol: 'MARUTI',
    company: 'Maruti Suzuki',
    period: 'Q3',
    fiscalYear: 'FY24',
    reportDate: '2024-01-31',
    reportTime: 'post-market',
    consensusEPS: 145.50,
    actualEPS: 152.80,
    surprise: 7.30,
    surprisePercent: 5.02,
    revenueConsensus: 33500,
    revenueActual: 34200,
    revenueSurprisePercent: 2.09,
    status: 'beat',
    sector: 'Auto',
    marketCap: 3_88_00_00_00_000,
    yoyEPSGrowth: 35.2,
    yoyRevenueGrowth: 14.8,
    guidance: 'SUV mix improvement, EV launch FY25',
  },
];

const STATUS_FILTERS: { value: ResultStatus; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'upcoming', label: 'Upcoming' },
  { value: 'beat', label: 'Beat' },
  { value: 'miss', label: 'Miss' },
  { value: 'inline', label: 'In-line' },
];

const PERIOD_FILTERS: { value: ResultPeriod | 'all'; label: string }[] = [
  { value: 'all', label: 'All Periods' },
  { value: 'Q1', label: 'Q1' },
  { value: 'Q2', label: 'Q2' },
  { value: 'Q3', label: 'Q3' },
  { value: 'Q4', label: 'Q4' },
  { value: 'FY', label: 'Full Year' },
];

const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: 'company', label: 'Company' },
  { value: 'reportDate', label: 'Report Date' },
  { value: 'surprisePercent', label: 'Surprise %' },
  { value: 'marketCap', label: 'Market Cap' },
];

const formatDate = (dateStr: string): string => {
  return new Date(dateStr).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' });
};


const formatPercent = (value: number | null): string => {
  if (value === null) return '—';
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
};

const formatEPS = (eps: number | null): string => {
  if (eps === null) return '—';
  return `₹${eps.toFixed(2)}`;
};

const getStatusBadge = (status: ResultStatus): { variant: BadgeProps['variant']; label: string; icon: typeof TrendingUp } => {
  switch (status) {
    case 'beat': return { variant: 'success', label: 'Beat', icon: TrendingUp };
    case 'miss': return { variant: 'destructive', label: 'Miss', icon: TrendingDown };
    case 'inline': return { variant: 'warning', label: 'In-line', icon: Target };
    case 'upcoming': return { variant: 'info', label: 'Upcoming', icon: Calendar };
    default: return { variant: 'default', label: 'All', icon: Target };
  }
};

const getSurpriseColor = (surprise: number | null): string => {
  if (surprise === null) return 'text-muted-foreground';
  if (surprise > 0) return 'text-bullish';
  if (surprise < 0) return 'text-destructive';
  return 'text-warning';
};

export function Results() {
  const [results, setResults] = useState<QuarterlyResult[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<ResultStatus>('all');
  const [periodFilter, setPeriodFilter] = useState<ResultPeriod | 'all'>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortConfig, setSortConfig] = useState<{ key: SortKey; direction: SortDirection }>({ key: 'reportDate', direction: 'asc' });
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setResults(MOCK_RESULTS);
      setLastUpdated(new Date());
    } catch {
      setError('Failed to load results data. Please try again.');
      setResults([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const filteredResults = useMemo(() => {
    let result = [...results];

    if (statusFilter !== 'all') {
      result = result.filter(r => r.status === statusFilter);
    }

    if (periodFilter !== 'all') {
      result = result.filter(r => r.period === periodFilter);
    }

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(r =>
        r.company.toLowerCase().includes(query) ||
        r.symbol.toLowerCase().includes(query) ||
        r.sector.toLowerCase().includes(query)
      );
    }

    result.sort((a, b) => {
      const aVal = a[sortConfig.key];
      const bVal = b[sortConfig.key];
      const direction = sortConfig.direction === 'asc' ? 1 : -1;

      if (aVal === null && bVal === null) return 0;
      if (aVal === null) return 1 * direction;
      if (bVal === null) return -1 * direction;

      if (typeof aVal === 'number' && typeof bVal === 'number') {
        return (aVal - bVal) * direction;
      }
      if (typeof aVal === 'string' && typeof bVal === 'string' && !isNaN(Date.parse(aVal)) && !isNaN(Date.parse(bVal))) {
        return (new Date(aVal).getTime() - new Date(bVal).getTime()) * direction;
      }
      return String(aVal).localeCompare(String(bVal)) * direction;
    });

    return result;
  }, [results, statusFilter, periodFilter, searchQuery, sortConfig]);

  const handleSort = useCallback((key: SortKey) => {
    setSortConfig(prev => ({
      key,
      direction: prev.key === key && prev.direction === 'desc' ? 'asc' : 'desc',
    }));
  }, []);

  const beatCount = results.filter(r => r.status === 'beat').length;
  const missCount = results.filter(r => r.status === 'miss').length;
  const inlineCount = results.filter(r => r.status === 'inline').length;
  const upcomingCount = results.filter(r => r.status === 'upcoming').length;
  const avgSurprise = results
    .filter(r => r.surprisePercent !== null)
    .reduce((sum, r) => sum + (r.surprisePercent || 0), 0) /
    results.filter(r => r.surprisePercent !== null).length;

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <FileSpreadsheet className="h-6 w-6 text-primary" aria-hidden="true" />
            Quarterly Results
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Earnings schedule, result surprises, historical profit trends, and post-earnings drift analytics
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated.toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}
          </span>
        </div>
      </div>

      {/* Summary Stats */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-md">
        <StatCard title="Beat" value={beatCount} icon={TrendingUp} color="text-bullish" />
        <StatCard title="Miss" value={missCount} icon={TrendingDown} color="text-destructive" />
        <StatCard title="In-line" value={inlineCount} icon={Target} color="text-warning" />
        <StatCard title="Upcoming" value={upcomingCount} icon={Calendar} color="text-info" />
        <StatCard title="Avg Surprise" value={avgSurprise !== null && !isNaN(avgSurprise) ? formatPercent(avgSurprise) : '—'} icon={DollarSign} color={avgSurprise > 0 ? 'text-bullish' : 'text-destructive'} />
      </div>

      {/* Filters */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-col sm:flex-row gap-md items-start sm:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <Input
                type="text"
                placeholder="Search company, symbol, sector..."
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                className="pl-10 h-9"
              />
            </div>
            <div className="flex flex-wrap gap-sm">
              <span className="text-xs text-muted-foreground uppercase tracking-wide self-center">Status:</span>
              {STATUS_FILTERS.map((filter) => (
                <Button
                  key={filter.value}
                  variant={statusFilter === filter.value ? 'primary' : 'outline'}
                  size="sm"
                  onClick={() => setStatusFilter(filter.value)}
                  className="transition-colors"
                >
                  {filter.label}
                </Button>
              ))}
            </div>
            <div className="flex flex-wrap gap-sm">
              <span className="text-xs text-muted-foreground uppercase tracking-wide self-center">Period:</span>
              {PERIOD_FILTERS.map((filter) => (
                <Button
                  key={filter.value}
                  variant={periodFilter === filter.value ? 'primary' : 'outline'}
                  size="sm"
                  onClick={() => setPeriodFilter(filter.value)}
                  className="transition-colors"
                >
                  {filter.label}
                </Button>
              ))}
            </div>
            <div className="flex items-center gap-sm">
              <Select
                value={`${sortConfig.key}-${sortConfig.direction}`}
                onChange={e => {
                  const [key, direction] = e.target.value.split('-');
                  setSortConfig({ key: key as SortKey, direction: direction as SortDirection });
                }}
                options={SORT_OPTIONS.flatMap(opt => [
                  { value: `${opt.value}-desc`, label: `${opt.label} ↓` },
                  { value: `${opt.value}-asc`, label: `${opt.label} ↑` },
                ])}
                placeholder="Sort by..."
                size="sm"
                className="w-40"
              />
            </div>
          </div>
        </CardBody>
      </Card>

      {error && (
        <Card className="card-dashboard border-destructive/30">
          <CardBody className="p-lg flex items-center gap-md">
            <AlertTriangle className="h-5 w-5 text-destructive flex-shrink-0" />
            <p className="text-sm text-destructive">{error}</p>
            <Button variant="ghost" size="sm" onClick={fetchData} className="ml-auto">Retry</Button>
          </CardBody>
        </Card>
      )}

      {/* Results Table */}
      {!error && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <FileSpreadsheet className="h-4 w-4 text-primary" />
              Results Calendar ({filteredResults.length} entries)
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            {isLoading ? (
              <div className="h-[400px] flex items-center justify-center">
                <Loader2 className="h-8 w-8 animate-spin text-primary" />
              </div>
            ) : filteredResults.length === 0 ? (
              <div className="h-[400px] flex flex-col items-center justify-center text-center">
                <Filter className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                <p className="text-muted-foreground">No results match your filter</p>
                <p className="text-xs text-muted-foreground/70 mt-xs">Try adjusting your filters</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full" role="table">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('company')} className="flex items-center gap-1 hover:text-foreground transition-colors">
                          Company {sortConfig.key === 'company' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Period</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('reportDate')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          Report Date {sortConfig.key === 'reportDate' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Time</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Consensus EPS</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Actual EPS</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('surprisePercent')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          Surprise % {sortConfig.key === 'surprisePercent' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Status</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Revenue Surprise</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">YoY EPS</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Sector</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {filteredResults.map((result, index) => {
                      const statusBadge = getStatusBadge(result.status);

                      return (
                        <tr key={result.id} className={cn(index % 2 === 0 ? 'bg-muted/20' : '', result.status === 'upcoming' && 'bg-info/5')}>
                          <td className="px-4 py-3">
                            <div>
                              <p className="font-semibold text-foreground truncate max-w-[180px]">{result.company}</p>
                              <p className="text-xs font-mono text-muted-foreground">{result.symbol}</p>
                            </div>
                          </td>
                          <td className="px-4 py-3 text-center font-mono text-sm">
                            <Badge variant="default" size="sm" className="text-[10px]">
                              {result.period} {result.fiscalYear}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{formatDate(result.reportDate)}</td>
                          <td className="px-4 py-3 text-center">
                            <Badge variant="default" size="sm" className="text-[10px]">
                              {result.reportTime === 'pre-market' ? 'Pre-Market' : result.reportTime === 'post-market' ? 'Post-Market' : 'During Market'}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">{formatEPS(result.consensusEPS)}</td>
                          <td className="px-4 py-3 text-center font-mono text-sm font-semibold text-foreground">{formatEPS(result.actualEPS)}</td>
                          <td className="px-4 py-3 text-center">
                            {result.surprisePercent !== null ? (
                              <span className={cn('font-bold font-mono text-sm', getSurpriseColor(result.surprisePercent))}>
                                {result.surprisePercent >= 0 ? '+' : ''}{result.surprisePercent.toFixed(2)}%
                              </span>
                            ) : (
                              <span className="text-xs text-muted-foreground">—</span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-center">
                            <Badge variant={statusBadge.variant} size="sm" dot className="text-[10px]">
                              <statusBadge.icon className="h-2.5 w-2.5 mr-1" />
                              {statusBadge.label}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-center">
                            {result.revenueSurprisePercent !== null ? (
                              <span className={cn('font-bold font-mono text-sm', getSurpriseColor(result.revenueSurprisePercent))}>
                                {result.revenueSurprisePercent >= 0 ? '+' : ''}{result.revenueSurprisePercent.toFixed(2)}%
                              </span>
                            ) : (
                              <span className="text-xs text-muted-foreground">—</span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-center">
                            {result.yoyEPSGrowth !== null ? (
                              <span className={cn('font-bold font-mono text-sm', getSurpriseColor(result.yoyEPSGrowth))}>
                                {result.yoyEPSGrowth >= 0 ? '+' : ''}{result.yoyEPSGrowth.toFixed(1)}%
                              </span>
                            ) : (
                              <span className="text-xs text-muted-foreground">—</span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-center">
                            <Badge variant="default" size="sm" className="text-[10px]">{result.sector}</Badge>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </CardBody>
        </Card>
      )}

      {/* Quick Links */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <ExternalLink className="h-4 w-4 text-primary" />
            Earnings Resources
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-md">
            <QuickLink title="NSE Results" url="https://www.nseindia.com/companies-listing/corporate-filings-financial-results" description="NSE corporate filings" icon={ExternalLink} />
            <QuickLink title="BSE Results" url="https://www.bseindia.com/corporates/ann.html" description="BSE corporate announcements" icon={ExternalLink} />
            <QuickLink title="Moneycontrol" url="https://www.moneycontrol.com/earnings/" description="Earnings calendar & analysis" icon={ExternalLink} />
            <QuickLink title="Screener.in" url="https://www.screener.in/company/" description="Financial analysis" icon={ExternalLink} />
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

function StatCard({ title, value, icon: Icon, color }: { title: string; value: number | string; icon: typeof TrendingUp; color: string }) {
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

function QuickLink({ title, url, description, icon: Icon }: { title: string; url: string; description: string; icon: typeof ExternalLink }) {
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="p-md bg-muted/30 rounded-lg border border-border/50 hover:border-primary/50 hover:bg-muted/50 transition-colors">
      <div className="flex items-center gap-sm mb-sm">
        <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
        <span className="font-semibold text-foreground">{title}</span>
      </div>
      <p className="text-xs text-muted-foreground">{description}</p>
    </a>
  );
}

import type { BadgeProps } from '@/components/ui/badge';

export default Results;