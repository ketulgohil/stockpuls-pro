import { useQuery } from '@tanstack/react-query';
import { ResearchSortHeader, ResearchTableRegion } from '@/features/research/researchTable';
import '@/features/research/research.css';
import { formatFeedTime } from '@/features/feeds/FeedEntry';
import { formatQuoteChange, formatQuotePrice } from '@/api/liveQuotes';
import { api } from '@/api/client';

import { useState, useMemo } from 'react';
import { Building2, Loader2, TrendingUp, RefreshCw, Filter, Search, DollarSign, PieChart, ExternalLink, Settings, AlertTriangle } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';

type MFCategory = 'all' | 'equity' | 'debt' | 'hybrid' | 'solution' | 'other';
type SortDirection = 'asc' | 'desc';
type SortKey = 'name' | 'category' | 'nav' | 'return1y' | 'return3y';

interface MutualFund {
  id: string;
  name: string;
  category: MFCategory;
  subCategory: string;
  nav: number;
  return1y?: number;
  return3y?: number;

}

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
];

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

const EMPTY_FUNDS: MutualFund[] = [];

function getReturnColor(value: number | undefined) {
  if (value === undefined || !Number.isFinite(value) || value === 0) return 'text-muted-foreground';
  return value > 0 ? 'text-bullish' : 'text-bearish';
}

export function MutualFunds() {
  const [categoryFilter, setCategoryFilter] = useState<MFCategory>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortConfig, setSortConfig] = useState<{ key: SortKey; direction: SortDirection }>({ key: 'name', direction: 'asc' });
  const funds = useQuery({
    queryKey: ['mutual-fund-directory'],
    queryFn: async ({ signal }): Promise<MutualFund[]> => {
      const rows = await api.get<Array<{ name: string; nav: number; category: string; schemeCode: string; returns?: Record<string, number> }>>('/mutual-funds', { signal });
      return rows.filter(fund => fund.nav > 0 && fund.name).map(fund => {
        const group = fund.category?.toLowerCase() || '';
        const category = (['equity', 'debt', 'hybrid', 'solution'] as const).find(value => group.includes(value)) ?? 'other';
        return {
          id: fund.schemeCode || fund.name, name: fund.name, category, subCategory: fund.category ?? '',
          nav: fund.nav, return1y: fund.returns?.['1Y'], return3y: fund.returns?.['3Y'],
        };
      });
    },
    retry: false,
  });
  const mfs = funds.data ?? EMPTY_FUNDS;
  const isLoading = funds.isPending;
  const error = funds.isError;
  const fetchData = () => { if (!funds.isFetching) void funds.refetch(); };

  const filteredMFs = useMemo(() => {
    let result = [...mfs];

    if (categoryFilter !== 'all') {
      result = result.filter(mf => mf.category === categoryFilter);
    }

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(mf =>
        mf.name.toLowerCase().includes(query) ||
        mf.subCategory.toLowerCase().includes(query)
      );
    }

    result.sort((a, b) => {
      const aVal = a[sortConfig.key];
      const bVal = b[sortConfig.key];
      const direction = sortConfig.direction === 'asc' ? 1 : -1;

      const missing = (value: string | number | undefined) => value === undefined || (typeof value === 'number' && !Number.isFinite(value));
      if (missing(aVal) || missing(bVal)) return Number(missing(aVal)) - Number(missing(bVal)) || a.id.localeCompare(b.id);
      return (typeof aVal === 'number' && typeof bVal === 'number' ? aVal - bVal : String(aVal).localeCompare(String(bVal))) * direction || a.id.localeCompare(b.id);
    });

    return result;
  }, [mfs, categoryFilter, searchQuery, sortConfig]);

  const handleSort = (key: SortKey) => {
    setSortConfig(prev => ({
      key,
      direction: prev.key === key && prev.direction === 'desc' ? 'asc' : 'desc',
    }));
  };

  const equityCount = mfs.filter(m => m.category === 'equity').length;
  const debtCount = mfs.filter(m => m.category === 'debt').length;
  const hybridCount = mfs.filter(m => m.category === 'hybrid').length;
  const solutionCount = mfs.filter(m => m.category === 'solution').length;

  return (
    <div className="research-workspace space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Building2 className="h-6 w-6 text-primary" aria-hidden="true" />
            Mutual Funds
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Fund NAV per unit and available one- and three-year returns.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={fetchData} aria-disabled={funds.isFetching}>
            <RefreshCw className={cn('h-4 w-4', funds.isFetching && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Feed received: {funds.dataUpdatedAt ? formatFeedTime(funds.dataUpdatedAt) : '—'}
          </span>
        </div>
      </div>

      {/* Summary Stats */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-md">
        <StatCard title="Total Funds" value={mfs.length} icon={Building2} color="text-primary" />
        <StatCard title="Equity" value={equityCount} icon={TrendingUp} color="text-bullish" />
        <StatCard title="Debt" value={debtCount} icon={DollarSign} color="text-info" />
        <StatCard title="Hybrid" value={hybridCount} icon={PieChart} color="text-warning" />
        <StatCard title="Solution" value={solutionCount} icon={Settings} color="text-destructive" />
      </div>

      {/* Filters */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-col sm:flex-row gap-md items-start sm:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <Input
                type="text"
                aria-label="Search fund name or category"
                placeholder="Search fund name or category…"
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
                  aria-pressed={categoryFilter === cat.value}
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
                aria-label="Sort funds"
                placeholder="Sort by…"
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
            <p role="status" className="text-sm text-destructive">{mfs.length ? 'Refresh failed. Showing the last available NAV data.' : 'Fund data unavailable.'}</p>
            <Button variant="ghost" size="sm" onClick={fetchData} className="ml-auto">Retry</Button>
          </CardBody>
        </Card>
      )}

      {/* MF Table */}
      {(!error || mfs.length > 0) && (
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
              <ResearchTableRegion label="Fund directory, scroll for more columns">
                <table className="w-full text-sm" aria-label="Fund NAV and returns">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      {SORT_OPTIONS.map(column => <ResearchSortHeader key={column.value}
                        numeric={column.value !== 'name' && column.value !== 'category'}
                        direction={sortConfig.key === column.value ? sortConfig.direction : undefined}
                        onSort={() => handleSort(column.value)}>{column.label}{column.value === 'nav' ? ' (₹ per unit)' : ''}</ResearchSortHeader>)}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {filteredMFs.map((mf, index) => {
                      const categoryBadge = getCategoryBadge(mf.category);

                      return (
                        <tr key={mf.id} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                          <td className="px-4 py-3">
                            <div>
                              <p className="font-medium text-foreground truncate max-w-[200px]">{mf.name}</p>
                              <p className="text-xs text-muted-foreground truncate max-w-[200px]">{mf.subCategory}</p>
                            </div>
                          </td>
                          <td className="px-4 py-3 text-center">
                            <Badge variant={categoryBadge.variant} size="sm" className="text-[10px]">
                              {categoryBadge.label}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatQuotePrice(mf.nav)}</td>
                          <td className="px-4 py-3 text-right">
                            <span className={cn('font-bold font-mono text-sm', getReturnColor(mf.return1y))}>
                              {formatQuoteChange(mf.return1y)}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-right">
                            <span className={cn('font-bold font-mono text-sm', getReturnColor(mf.return3y))}>
                              {formatQuoteChange(mf.return3y)}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </ResearchTableRegion>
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