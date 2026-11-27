'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Building2, Loader2, TrendingUp, RefreshCw, Filter, Search, DollarSign, PieChart, ExternalLink, Settings, AlertTriangle } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';

type MFCategory = 'all' | 'equity' | 'debt' | 'hybrid' | 'solution' | 'other';
type SortDirection = 'asc' | 'desc';
type SortKey = 'name' | 'category' | 'nav' | 'return1y' | 'return3y' | 'return5y' | 'aum';

interface MutualFund {
  id: string;
  name: string;
  category: MFCategory;
  subCategory: string;
  nav: number;
  return1y: number;
  return3y: number;
  return5y: number;
  aum: number;
  expenseRatio: number;
  fundManager: string;
  minSip: number;
  rating: number; // 1-5 stars
  amc: string;
  riskLevel: 'low' | 'moderate' | 'high' | 'very-high';
}

const MOCK_MFS: MutualFund[] = [
  {
    id: '1',
    name: 'SBI Large & Midcap Fund',
    category: 'equity',
    subCategory: 'Large & Mid Cap',
    nav: 245.67,
    return1y: 28.45,
    return3y: 18.72,
    return5y: 16.34,
    aum: 18500,
    expenseRatio: 0.68,
    fundManager: 'Sohini Andani',
    minSip: 500,
    rating: 5,
    amc: 'SBI Mutual Fund',
    riskLevel: 'high',
  },
  {
    id: '2',
    name: 'HDFC Flexi Cap Fund',
    category: 'equity',
    subCategory: 'Flexi Cap',
    nav: 1890.45,
    return1y: 26.78,
    return3y: 19.23,
    return5y: 17.12,
    aum: 42800,
    expenseRatio: 0.72,
    fundManager: 'Prashant Jain',
    minSip: 500,
    rating: 5,
    amc: 'HDFC Mutual Fund',
    riskLevel: 'high',
  },
  {
    id: '3',
    name: 'Axis Bluechip Fund',
    category: 'equity',
    subCategory: 'Large Cap',
    nav: 52.34,
    return1y: 22.15,
    return3y: 15.67,
    return5y: 14.23,
    aum: 35600,
    expenseRatio: 0.55,
    fundManager: 'Shreyash Devalkar',
    minSip: 500,
    rating: 4,
    amc: 'Axis Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '4',
    name: 'Parag Parikh Flexi Cap Fund',
    category: 'equity',
    subCategory: 'Flexi Cap',
    nav: 65.78,
    return1y: 31.23,
    return3y: 22.45,
    return5y: 19.87,
    aum: 28900,
    expenseRatio: 0.62,
    fundManager: 'Raunak Onkar',
    minSip: 1000,
    rating: 5,
    amc: 'PPFAS Mutual Fund',
    riskLevel: 'high',
  },
  {
    id: '5',
    name: 'Mirae Asset Large Cap Fund',
    category: 'equity',
    subCategory: 'Large Cap',
    nav: 89.45,
    return1y: 24.67,
    return3y: 16.89,
    return5y: 15.34,
    aum: 38200,
    expenseRatio: 0.58,
    fundManager: 'Gaurav Misra',
    minSip: 500,
    rating: 4,
    amc: 'Mirae Asset Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '6',
    name: 'Kotak Small Cap Fund',
    category: 'equity',
    subCategory: 'Small Cap',
    nav: 234.56,
    return1y: 42.12,
    return3y: 28.76,
    return5y: 22.45,
    aum: 12400,
    expenseRatio: 0.78,
    fundManager: 'Pankaj Tibrewal',
    minSip: 500,
    rating: 4,
    amc: 'Kotak Mutual Fund',
    riskLevel: 'very-high',
  },
  {
    id: '7',
    name: 'Nippon India Small Cap Fund',
    category: 'equity',
    subCategory: 'Small Cap',
    nav: 156.78,
    return1y: 38.90,
    return3y: 26.45,
    return5y: 21.23,
    aum: 24500,
    expenseRatio: 0.82,
    fundManager: 'Samir Rachh',
    minSip: 500,
    rating: 4,
    amc: 'Nippon India Mutual Fund',
    riskLevel: 'very-high',
  },
  {
    id: '8',
    name: 'ICICI Prudential Bluechip Fund',
    category: 'equity',
    subCategory: 'Large Cap',
    nav: 78.90,
    return1y: 23.45,
    return3y: 16.23,
    return5y: 14.78,
    aum: 45600,
    expenseRatio: 0.65,
    fundManager: 'Anish Tawakley',
    minSip: 100,
    rating: 4,
    amc: 'ICICI Prudential Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '9',
    name: 'UTI Nifty 50 Index Fund',
    category: 'equity',
    subCategory: 'Index Fund',
    nav: 145.67,
    return1y: 24.89,
    return3y: 17.34,
    return5y: 15.67,
    aum: 8900,
    expenseRatio: 0.18,
    fundManager: 'Sharwan Kumar Goyal',
    minSip: 500,
    rating: 4,
    amc: 'UTI Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '10',
    name: 'HDFC Corporate Bond Fund',
    category: 'debt',
    subCategory: 'Corporate Bond',
    nav: 28.45,
    return1y: 7.23,
    return3y: 6.45,
    return5y: 6.89,
    aum: 28700,
    expenseRatio: 0.35,
    fundManager: 'Anil Bamboli',
    minSip: 500,
    rating: 5,
    amc: 'HDFC Mutual Fund',
    riskLevel: 'low',
  },
  {
    id: '11',
    name: 'ICICI Prudential Corporate Bond Fund',
    category: 'debt',
    subCategory: 'Corporate Bond',
    nav: 25.67,
    return1y: 7.45,
    return3y: 6.78,
    return5y: 7.12,
    aum: 19800,
    expenseRatio: 0.32,
    fundManager: 'Rohit Lakhotia',
    minSip: 500,
    rating: 4,
    amc: 'ICICI Prudential Mutual Fund',
    riskLevel: 'low',
  },
  {
    id: '12',
    name: 'Aditya Birla Sun Life Corporate Bond Fund',
    category: 'debt',
    subCategory: 'Corporate Bond',
    nav: 98.45,
    return1y: 7.12,
    return3y: 6.34,
    return5y: 6.78,
    aum: 15600,
    expenseRatio: 0.38,
    fundManager: 'Kaustubh Gupta',
    minSip: 1000,
    rating: 4,
    amc: 'Aditya Birla Sun Life Mutual Fund',
    riskLevel: 'low',
  },
  {
    id: '13',
    name: 'SBI Banking & PSU Fund',
    category: 'debt',
    subCategory: 'Banking & PSU',
    nav: 2678.45,
    return1y: 7.67,
    return3y: 6.89,
    return5y: 7.23,
    aum: 23400,
    expenseRatio: 0.25,
    fundManager: 'Rajeev Radhakrishnan',
    minSip: 500,
    rating: 5,
    amc: 'SBI Mutual Fund',
    riskLevel: 'low',
  },
  {
    id: '14',
    name: 'HDFC Hybrid Equity Fund',
    category: 'hybrid',
    subCategory: 'Aggressive Hybrid',
    nav: 89.34,
    return1y: 20.45,
    return3y: 14.67,
    return5y: 13.23,
    aum: 22300,
    expenseRatio: 0.72,
    fundManager: 'Prashant Jain',
    minSip: 500,
    rating: 4,
    amc: 'HDFC Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '15',
    name: 'ICICI Prudential Equity & Debt Fund',
    category: 'hybrid',
    subCategory: 'Aggressive Hybrid',
    nav: 245.67,
    return1y: 22.78,
    return3y: 16.34,
    return5y: 14.56,
    aum: 28900,
    expenseRatio: 0.78,
    fundManager: 'Sankaran Naren',
    minSip: 100,
    rating: 5,
    amc: 'ICICI Prudential Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '16',
    name: 'SBI Equity Hybrid Fund',
    category: 'hybrid',
    subCategory: 'Aggressive Hybrid',
    nav: 234.78,
    return1y: 19.23,
    return3y: 13.78,
    return5y: 12.67,
    aum: 45600,
    expenseRatio: 0.68,
    fundManager: 'R. Srinivasan',
    minSip: 500,
    rating: 4,
    amc: 'SBI Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '17',
    name: 'Nippon India Balanced Advantage Fund',
    category: 'hybrid',
    subCategory: 'Balanced Advantage',
    nav: 145.89,
    return1y: 16.45,
    return3y: 12.34,
    return5y: 11.23,
    aum: 8900,
    expenseRatio: 0.65,
    fundManager: 'Ashutosh Bhargava',
    minSip: 500,
    rating: 4,
    amc: 'Nippon India Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '18',
    name: 'ICICI Prudential Balanced Advantage Fund',
    category: 'hybrid',
    subCategory: 'Balanced Advantage',
    nav: 56.78,
    return1y: 14.23,
    return3y: 11.67,
    return5y: 10.45,
    aum: 42800,
    expenseRatio: 0.72,
    fundManager: 'S. Naren',
    minSip: 100,
    rating: 5,
    amc: 'ICICI Prudential Mutual Fund',
    riskLevel: 'moderate',
  },
  {
    id: '19',
    name: 'HDFC Retirement Savings Fund - Equity Plan',
    category: 'solution',
    subCategory: 'Retirement Fund',
    nav: 34.56,
    return1y: 25.67,
    return3y: 18.34,
    return5y: 16.23,
    aum: 5600,
    expenseRatio: 0.85,
    fundManager: 'Chirag Setalvad',
    minSip: 500,
    rating: 4,
    amc: 'HDFC Mutual Fund',
    riskLevel: 'high',
  },
  {
    id: '20',
    name: 'ICICI Prudential Child Care Fund',
    category: 'solution',
    subCategory: 'Children\'s Fund',
    nav: 23.45,
    return1y: 18.78,
    return3y: 14.23,
    return5y: 12.89,
    aum: 3400,
    expenseRatio: 0.78,
    fundManager: 'Lalit Malik',
    minSip: 500,
    rating: 4,
    amc: 'ICICI Prudential Mutual Fund',
    riskLevel: 'moderate',
  },
];

const CATEGORIES: { value: MFCategory; label: string }[] = [
  { value: 'all', label: 'All Categories' },
  { value: 'equity', label: 'Equity' },
  { value: 'debt', label: 'Debt' },
  { value: 'hybrid', label: 'Hybrid' },
  { value: 'solution', label: 'Solution Oriented' },
  { value: 'other', label: 'Other' },
];

const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: 'name', label: 'Fund Name' },
  { value: 'category', label: 'Category' },
  { value: 'nav', label: 'NAV' },
  { value: 'return1y', label: '1Y Return' },
  { value: 'return3y', label: '3Y Return' },
  { value: 'return5y', label: '5Y Return' },
  { value: 'aum', label: 'AUM' },
];

const formatAUM = (aum: number): string => {
  if (aum >= 1_00_000) return `₹${(aum / 1_00_000).toFixed(1)}L Cr`;
  if (aum >= 1_000) return `₹${(aum / 1_000).toFixed(1)}K Cr`;
  return `₹${aum.toLocaleString('en-IN')} Cr`;
};

const formatPercent = (value: number): string => {
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
};

const getRiskBadge = (risk: string): { variant: BadgeProps['variant']; label: string } => {
  switch (risk) {
    case 'low': return { variant: 'success', label: 'Low' };
    case 'moderate': return { variant: 'warning', label: 'Moderate' };
    case 'high': return { variant: 'destructive', label: 'High' };
    case 'very-high': return { variant: 'destructive', label: 'Very High' };
    default: return { variant: 'default', label: risk };
  }
};

const getCategoryBadge = (category: MFCategory): { variant: BadgeProps['variant']; label: string } => {
  switch (category) {
    case 'equity': return { variant: 'default', label: 'Equity' };
    case 'debt': return { variant: 'info', label: 'Debt' };
    case 'hybrid': return { variant: 'warning', label: 'Hybrid' };
    case 'solution': return { variant: 'destructive', label: 'Solution' };
    case 'other': return { variant: 'default', label: 'Other' };
    default: return { variant: 'default', label: 'All' };
  }
};

const getReturnColor = (returnVal: number): string => {
  if (returnVal > 15) return 'text-bullish';
  if (returnVal > 10) return 'text-bullish/70';
  if (returnVal > 0) return 'text-bullish/50';
  if (returnVal > -5) return 'text-destructive/50';
  return 'text-destructive';
};

const getRatingStars = (rating: number): string => {
  return '★'.repeat(rating) + '☆'.repeat(5 - rating);
};

export function MutualFunds() {
  const [mfs, setMfs] = useState<MutualFund[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<MFCategory>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortConfig, setSortConfig] = useState<{ key: SortKey; direction: SortDirection }>({ key: 'aum', direction: 'desc' });
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setMfs(MOCK_MFS);
      setLastUpdated(new Date());
    } catch {
      setError('Failed to load mutual fund data. Please try again.');
      setMfs([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const filteredMFs = useMemo(() => {
    let result = [...mfs];

    if (categoryFilter !== 'all') {
      result = result.filter(mf => mf.category === categoryFilter);
    }

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(mf =>
        mf.name.toLowerCase().includes(query) ||
        mf.amc.toLowerCase().includes(query) ||
        mf.fundManager.toLowerCase().includes(query)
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
  }, [mfs, categoryFilter, searchQuery, sortConfig]);

  const handleSort = useCallback((key: SortKey) => {
    setSortConfig(prev => ({
      key,
      direction: prev.key === key && prev.direction === 'desc' ? 'asc' : 'desc',
    }));
  }, []);

  const equityCount = mfs.filter(m => m.category === 'equity').length;
  const debtCount = mfs.filter(m => m.category === 'debt').length;
  const hybridCount = mfs.filter(m => m.category === 'hybrid').length;
  const solutionCount = mfs.filter(m => m.category === 'solution').length;
  const totalAUM = mfs.reduce((sum, m) => sum + m.aum, 0);

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Building2 className="h-6 w-6 text-primary" aria-hidden="true" />
            Mutual Funds
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Fund NAVs, returns, AUM, expense ratios, and SIP calculators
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
      <div className="grid grid-cols-2 md:grid-cols-6 gap-md">
        <StatCard title="Total Funds" value={mfs.length} icon={Building2} color="text-primary" />
        <StatCard title="Equity" value={equityCount} icon={TrendingUp} color="text-bullish" />
        <StatCard title="Debt" value={debtCount} icon={DollarSign} color="text-info" />
        <StatCard title="Hybrid" value={hybridCount} icon={PieChart} color="text-warning" />
        <StatCard title="Solution" value={solutionCount} icon={Settings} color="text-destructive" />
        <StatCard title="Total AUM" value={formatAUM(totalAUM)} icon={DollarSign} color="text-primary" />
      </div>

      {/* Filters */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-col sm:flex-row gap-md items-start sm:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <Input
                type="text"
                placeholder="Search funds (name, AMC, manager)..."
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                className="pl-10 h-9"
              />
            </div>
            <div className="flex flex-wrap gap-sm">
              <span className="text-xs text-muted-foreground uppercase tracking-wide self-center">Category:</span>
              {CATEGORIES.map((cat) => (
                <Button
                  key={cat.value}
                  variant={categoryFilter === cat.value ? 'primary' : 'outline'}
                  size="sm"
                  onClick={() => setCategoryFilter(cat.value)}
                  className="transition-colors"
                >
                  {cat.label}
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

      {/* MF Table */}
      {!error && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <Building2 className="h-4 w-4 text-primary" />
              Fund Directory ({filteredMFs.length} funds)
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            {isLoading ? (
              <div className="h-[400px] flex items-center justify-center">
                <Loader2 className="h-8 w-8 animate-spin text-primary" />
              </div>
            ) : filteredMFs.length === 0 ? (
              <div className="h-[400px] flex flex-col items-center justify-center text-center">
                <Filter className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                <p className="text-muted-foreground">No funds match your filter</p>
                <p className="text-xs text-muted-foreground/70 mt-xs">Try adjusting your filters</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full" role="table">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('name')} className="flex items-center gap-1 hover:text-foreground transition-colors">
                          Fund Name {sortConfig.key === 'name' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('category')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          Category {sortConfig.key === 'category' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('nav')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          NAV {sortConfig.key === 'nav' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('return1y')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          1Y {sortConfig.key === 'return1y' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('return3y')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          3Y {sortConfig.key === 'return3y' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('return5y')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          5Y {sortConfig.key === 'return5y' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('aum')} className="flex items-center gap-1 hover:text-foreground transition-colors justify-center">
                          AUM {sortConfig.key === 'aum' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Expense</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Risk</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Rating</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {filteredMFs.map((mf, index) => {
                      const riskBadge = getRiskBadge(mf.riskLevel);
                      const categoryBadge = getCategoryBadge(mf.category);

                      return (
                        <tr key={mf.id} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                          <td className="px-4 py-3">
                            <div>
                              <p className="font-medium text-foreground truncate max-w-[200px]">{mf.name}</p>
                              <p className="text-xs text-muted-foreground truncate max-w-[200px]">{mf.amc}</p>
                            </div>
                          </td>
                          <td className="px-4 py-3 text-center">
                            <Badge variant={categoryBadge.variant} size="sm" className="text-[10px]">
                              {categoryBadge.label}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-center font-mono text-sm text-foreground">₹{mf.nav.toFixed(2)}</td>
                          <td className="px-4 py-3 text-center">
                            <span className={cn('font-bold font-mono text-sm', getReturnColor(mf.return1y))}>
                              {formatPercent(mf.return1y)}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-center">
                            <span className={cn('font-bold font-mono text-sm', getReturnColor(mf.return3y))}>
                              {formatPercent(mf.return3y)}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-center">
                            <span className={cn('font-bold font-mono text-sm', getReturnColor(mf.return5y))}>
                              {formatPercent(mf.return5y)}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{formatAUM(mf.aum)}</td>
                          <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">{mf.expenseRatio.toFixed(2)}%</td>
                          <td className="px-4 py-3 text-center">
                            <Badge variant={riskBadge.variant} size="sm" dot className="text-[10px]">
                              {riskBadge.label}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-center font-mono text-warning">
                            {getRatingStars(mf.rating)}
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
            MF Resources
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-md">
            <QuickLink title="AMFI NAV" url="https://www.amfiindia.com/nav-history-download" description="Official NAV history" icon={ExternalLink} />
            <QuickLink title="Value Research" url="https://www.valueresearchonline.com" description="Fund ratings & analysis" icon={ExternalLink} />
            <QuickLink title="Morningstar India" url="https://www.morningstar.in" description="Global fund research" icon={ExternalLink} />
            <QuickLink title="SEBI MF Regulations" url="https://www.sebi.gov.in/legal/circulars" description="Regulatory updates" icon={ExternalLink} />
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

function StatCard({ title, value, icon: Icon, color }: { title: string; value: number | string; icon: typeof Building2; color: string }) {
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

export default MutualFunds;