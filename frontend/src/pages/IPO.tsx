'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Rocket, Loader2, TrendingUp, Search, RefreshCw, Filter, ExternalLink, DollarSign, BarChart2, AlertTriangle } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';

type IPOStatus = 'upcoming' | 'open' | 'closed' | 'listed';
type IPOCategory = 'mainboard' | 'sme' | 'all';

interface IPO {
  id: string;
  company: string;
  symbol: string;
  priceBand: string;
  lotSize: number;
  issueSize: number;
  openDate: string;
  closeDate: string;
  listingDate: string;
  status: IPOStatus;
  category: IPOCategory;
  gmp: number | null;
  subscription: {
    qib: number;
    nii: number;
    rii: number;
    total: number;
  } | null;
  registrar: string;
  leadManagers: string[];
  description: string;
}

const MOCK_IPOS: IPO[] = [
  {
    id: '1',
    company: 'Hyundai Motor India Ltd',
    symbol: 'HYUNDAI',
    priceBand: '₹1,865 - ₹1,960',
    lotSize: 7,
    issueSize: 27870,
    openDate: '2024-10-15',
    closeDate: '2024-10-17',
    listingDate: '2024-10-22',
    status: 'upcoming',
    category: 'mainboard',
    gmp: 285,
    subscription: null,
    registrar: 'KFin Technologies Ltd',
    leadManagers: ['Kotak Mahindra Capital', 'Citigroup Global Markets', 'HSBC Securities', 'JP Morgan India'],
    description: 'India\'s 2nd largest passenger vehicle manufacturer. Strong brand, expanding EV portfolio, export hub.',
  },
  {
    id: '2',
    company: 'Swiggy Ltd',
    symbol: 'SWIGGY',
    priceBand: '₹371 - ₹390',
    lotSize: 38,
    issueSize: 11327,
    openDate: '2024-11-06',
    closeDate: '2024-11-08',
    listingDate: '2024-11-13',
    status: 'upcoming',
    category: 'mainboard',
    gmp: 45,
    subscription: null,
    registrar: 'Link Intime India Pvt Ltd',
    leadManagers: ['Kotak Mahindra Capital', 'Morgan Stanley India', 'JM Financial', 'BofA Securities'],
    description: 'Leading food delivery & quick commerce platform. Market leader in food delivery, growing Instamart.',
  },
  {
    id: '3',
    company: 'NTPC Green Energy Ltd',
    symbol: 'NTPCGREEN',
    priceBand: '₹102 - ₹108',
    lotSize: 138,
    issueSize: 10000,
    openDate: '2024-11-19',
    closeDate: '2024-11-21',
    listingDate: '2024-11-27',
    status: 'upcoming',
    category: 'mainboard',
    gmp: 12,
    subscription: null,
    registrar: 'KFin Technologies Ltd',
    leadManagers: ['ICICI Securities', 'HDFC Bank', 'IIFL Securities', 'Nuvama Wealth'],
    description: 'NTPC\'s renewable energy subsidiary. 3.3 GW operational, 17 GW pipeline. Government backing.',
  },
  {
    id: '4',
    company: 'Vishal Mega Mart Ltd',
    symbol: 'VISHAL',
    priceBand: '₹74 - ₹78',
    lotSize: 192,
    issueSize: 8000,
    openDate: '2024-11-20',
    closeDate: '2024-11-22',
    listingDate: '2024-11-28',
    status: 'open',
    category: 'mainboard',
    gmp: 8,
    subscription: { qib: 1.45, nii: 2.12, rii: 3.87, total: 2.34 },
    registrar: 'Link Intime India Pvt Ltd',
    leadManagers: ['Kotak Mahindra Capital', 'ICICI Securities', 'Intensive Fiscal Services'],
    description: 'Fashion-led hypermarket chain. 550+ stores across India. Strong private label portfolio.',
  },
  {
    id: '5',
    company: 'Sai Life Sciences Ltd',
    symbol: 'SAILIFE',
    priceBand: '₹515 - ₹542',
    lotSize: 27,
    issueSize: 3000,
    openDate: '2024-12-03',
    closeDate: '2024-12-05',
    listingDate: '2024-12-10',
    status: 'upcoming',
    category: 'mainboard',
    gmp: 185,
    subscription: null,
    registrar: 'KFin Technologies Ltd',
    leadManagers: ['Kotak Mahindra Capital', 'Jefferies India', 'Morgan Stanley India'],
    description: 'Leading CDMO for pharma/biotech. 70+ clients globally. Strong biologics capability.',
  },
  {
    id: '6',
    company: 'Unimech Aerospace Ltd',
    symbol: 'UNIMECH',
    priceBand: '₹760 - ₹780',
    lotSize: 19,
    issueSize: 500,
    openDate: '2024-10-01',
    closeDate: '2024-10-03',
    listingDate: '2024-10-09',
    status: 'listed',
    category: 'sme',
    gmp: 320,
    subscription: { qib: 45.2, nii: 89.5, rii: 156.3, total: 92.8 },
    registrar: 'Bigshare Services Pvt Ltd',
    leadManagers: ['GYR Capital Advisors'],
    description: 'Precision machining for aerospace/defense. ISRO/DRDO approved. Strong order book.',
  },
  {
    id: '7',
    company: 'KRONOX Lab Sciences Ltd',
    symbol: 'KRONOX',
    priceBand: '₹126 - ₹136',
    lotSize: 110,
    issueSize: 130,
    openDate: '2024-09-23',
    closeDate: '2024-09-25',
    listingDate: '2024-10-01',
    status: 'listed',
    category: 'sme',
    gmp: 85,
    subscription: { qib: 12.4, nii: 28.7, rii: 45.2, total: 29.6 },
    registrar: 'Link Intime India Pvt Ltd',
    leadManagers: ['Hem Securities'],
    description: 'High-purity specialty chemicals for pharma/biotech. 500+ products, global exports.',
  },
  {
    id: '8',
    company: 'PNB Housing Finance Ltd',
    symbol: 'PNBHOUSING',
    priceBand: '₹340 - ₹360',
    lotSize: 41,
    issueSize: 2500,
    openDate: '2024-09-18',
    closeDate: '2024-09-20',
    listingDate: '2024-09-26',
    status: 'listed',
    category: 'mainboard',
    gmp: 45,
    subscription: { qib: 3.2, nii: 1.8, rii: 2.1, total: 2.4 },
    registrar: 'KFin Technologies Ltd',
    leadManagers: ['ICICI Securities', 'Citigroup Global Markets', 'Kotak Mahindra Capital'],
    description: '5th largest housing finance co. Strong retail franchise. Improving asset quality.',
  },
  {
    id: '9',
    company: 'Bansal Wire Industries Ltd',
    symbol: 'BANSALWIRE',
    priceBand: '₹243 - ₹255',
    lotSize: 58,
    issueSize: 745,
    openDate: '2024-07-03',
    closeDate: '2024-07-05',
    listingDate: '2024-07-10',
    status: 'listed',
    category: 'mainboard',
    gmp: 65,
    subscription: { qib: 8.5, nii: 12.3, rii: 18.7, total: 13.2 },
    registrar: 'Link Intime India Pvt Ltd',
    leadManagers: ['Axis Capital', 'ICICI Securities', 'JM Financial'],
    description: 'Largest stainless steel wire manufacturer. Diverse product portfolio. Export oriented.',
  },
  {
    id: '10',
    company: 'Akums Drugs & Pharmaceuticals Ltd',
    symbol: 'AKUMS',
    priceBand: '₹646 - ₹679',
    lotSize: 22,
    issueSize: 1856,
    openDate: '2024-07-30',
    closeDate: '2024-08-01',
    listingDate: '2024-08-06',
    status: 'listed',
    category: 'mainboard',
    gmp: 120,
    subscription: { qib: 4.2, nii: 6.8, rii: 9.1, total: 6.5 },
    registrar: 'KFin Technologies Ltd',
    leadManagers: ['ICICI Securities', 'Citigroup Global Markets', 'JM Financial', 'Kotak Mahindra Capital'],
    description: 'India\'s largest CDMO for formulations. 4,500+ products. 9 Mfg facilities.',
  },
];

const formatDate = (dateStr: string): string => {
  return new Date(dateStr).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
};

const formatCurrency = (value: number): string => {
  if (value >= 1_00_00_000) return `₹${(value / 1_00_00_000).toFixed(1)} Cr`;
  if (value >= 1_00_000) return `₹${(value / 1_00_000).toFixed(1)} L`;
  return `₹${value.toLocaleString('en-IN')}`;
};

const getStatusBadge = (status: IPOStatus): { variant: BadgeProps['variant']; label: string; icon: typeof Rocket } => {
  switch (status) {
    case 'upcoming': return { variant: 'info', label: 'Upcoming', icon: Rocket };
    case 'open': return { variant: 'success', label: 'Open', icon: TrendingUp };
    case 'closed': return { variant: 'warning', label: 'Closed', icon: AlertTriangle };
    case 'listed': return { variant: 'default', label: 'Listed', icon: BarChart2 };
  }
};

const getCategoryBadge = (category: IPOCategory): { variant: BadgeProps['variant']; label: string } => {
  switch (category) {
    case 'mainboard': return { variant: 'default', label: 'Mainboard' };
    case 'sme': return { variant: 'info', label: 'SME' };
    default: return { variant: 'default', label: 'All' };
  }
};

const STATUS_FILTERS: { value: IPOStatus | 'all'; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'upcoming', label: 'Upcoming' },
  { value: 'open', label: 'Open' },
  { value: 'closed', label: 'Closed' },
  { value: 'listed', label: 'Listed' },
];

const CATEGORY_FILTERS: { value: IPOCategory; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'mainboard', label: 'Mainboard' },
  { value: 'sme', label: 'SME' },
];

export function IPO() {
  const [ipos, setIpos] = useState<IPO[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<IPOStatus | 'all'>('all');
  const [categoryFilter, setCategoryFilter] = useState<IPOCategory>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setIpos(MOCK_IPOS);
      setLastUpdated(new Date());
    } catch {
      setError('Failed to load IPO data. Please try again.');
      setIpos([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const filteredIPOs = useMemo(() => {
    let result = [...ipos];

    if (statusFilter !== 'all') {
      result = result.filter(ipo => ipo.status === statusFilter);
    }

    if (categoryFilter !== 'all') {
      result = result.filter(ipo => ipo.category === categoryFilter);
    }

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(ipo =>
        ipo.company.toLowerCase().includes(query) ||
        ipo.symbol.toLowerCase().includes(query) ||
        ipo.description.toLowerCase().includes(query)
      );
    }

    // Sort: upcoming first, then by date
    return result.sort((a, b) => {
      const statusOrder = { upcoming: 0, open: 1, closed: 2, listed: 3 };
      if (statusOrder[a.status] !== statusOrder[b.status]) {
        return statusOrder[a.status] - statusOrder[b.status];
      }
      return new Date(a.openDate).getTime() - new Date(b.openDate).getTime();
    });
  }, [ipos, statusFilter, categoryFilter, searchQuery]);

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Rocket className="h-6 w-6 text-primary" aria-hidden="true" />
            IPO Tracker
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Mainboard & SME IPO calendar, subscription data, GMP tracking, and listing analytics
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

      {/* Filters */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-col sm:flex-row gap-md items-start sm:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <Input
                type="text"
                placeholder="Search IPOs (company, symbol)..."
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
              <span className="text-xs text-muted-foreground uppercase tracking-wide self-center">Category:</span>
              {CATEGORY_FILTERS.map((filter) => (
                <Button
                  key={filter.value}
                  variant={categoryFilter === filter.value ? 'primary' : 'outline'}
                  size="sm"
                  onClick={() => setCategoryFilter(filter.value)}
                  className="transition-colors"
                >
                  {filter.label}
                </Button>
              ))}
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

      {/* IPO List */}
      {!error && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <Rocket className="h-4 w-4 text-primary" />
              IPOs ({filteredIPOs.length})
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            {isLoading ? (
              <div className="h-[400px] flex items-center justify-center">
                <Loader2 className="h-8 w-8 animate-spin text-primary" />
              </div>
            ) : filteredIPOs.length === 0 ? (
              <div className="h-[400px] flex flex-col items-center justify-center text-center">
                <Filter className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                <p className="text-muted-foreground">No IPOs match your filter</p>
                <p className="text-xs text-muted-foreground/70 mt-xs">Try adjusting your filters</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full" role="table">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Company</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Price Band</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Lot Size</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Issue Size</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Open - Close</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Listing</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Status</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Category</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">GMP</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Sub. (Total)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {filteredIPOs.map((ipo, index) => {
                      const statusBadge = getStatusBadge(ipo.status);
                      const categoryBadge = getCategoryBadge(ipo.category);

                      return (
                        <tr key={ipo.id} className={cn(index % 2 === 0 ? 'bg-muted/20' : '', ipo.status === 'open' && 'ring-1 ring-success/20')}>
                          <td className="px-4 py-3">
                            <div>
                              <p className="font-semibold text-foreground truncate max-w-[200px]">{ipo.company}</p>
                              <p className="text-xs text-muted-foreground truncate max-w-[200px]">{ipo.description}</p>
                            </div>
                          </td>
                          <td className="px-4 py-3 text-center font-mono text-sm font-semibold text-foreground">{ipo.symbol}</td>
                          <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{ipo.priceBand}</td>
                          <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">{ipo.lotSize} shares</td>
                          <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{formatCurrency(ipo.issueSize)}</td>
                          <td className="px-4 py-3 text-center font-mono text-xs text-muted-foreground">
                            {formatDate(ipo.openDate)} - {formatDate(ipo.closeDate)}
                          </td>
                          <td className="px-4 py-3 text-center font-mono text-xs">
                            <span className={cn(ipo.status === 'listed' ? 'text-bullish' : 'text-muted-foreground')}>
                              {formatDate(ipo.listingDate)}
                            </span>
                          </td>
                          <td className="px-4 py-3 text-center">
                            <Badge variant={statusBadge.variant} size="sm" dot className="text-[10px]">
                              <statusBadge.icon className="h-2.5 w-2.5 mr-1" />
                              {statusBadge.label}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-center">
                            <Badge variant={categoryBadge.variant} size="sm" className="text-[10px]">
                              {categoryBadge.label}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-center">
                            {ipo.gmp !== null ? (
                              <span className={cn('font-bold font-mono text-sm', ipo.gmp > 100 ? 'text-bullish' : ipo.gmp > 0 ? 'text-bullish/70' : 'text-destructive')}>
                                {ipo.gmp >= 0 ? '+' : ''}₹{ipo.gmp}
                              </span>
                            ) : (
                              <span className="text-xs text-muted-foreground">—</span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-center">
                            {ipo.subscription ? (
                              <span className={cn('font-bold font-mono text-sm', ipo.subscription.total >= 10 ? 'text-bullish' : ipo.subscription.total >= 1 ? 'text-warning' : 'text-muted-foreground')}>
                                {ipo.subscription.total.toFixed(1)}x
                              </span>
                            ) : (
                              <span className="text-xs text-muted-foreground">—</span>
                            )}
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

      {/* Summary Stats */}
      {!error && !isLoading && ipos.length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-md">
          <StatCard title="Upcoming" value={ipos.filter(i => i.status === 'upcoming').length} icon={Rocket} color="text-info" />
          <StatCard title="Open Now" value={ipos.filter(i => i.status === 'open').length} icon={TrendingUp} color="text-bullish" />
          <StatCard title="Closed" value={ipos.filter(i => i.status === 'closed').length} icon={AlertTriangle} color="text-warning" />
          <StatCard title="Listed" value={ipos.filter(i => i.status === 'listed').length} icon={BarChart2} color="text-primary" />
          <StatCard title="Total Issue Size" value={formatCurrency(ipos.reduce((sum, i) => sum + i.issueSize, 0))} icon={DollarSign} color="text-bullish" />
        </div>
      )}

      {/* Quick Links */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <ExternalLink className="h-4 w-4 text-primary" />
            Useful Links
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-md">
            <QuickLink title="NSE IPO" url="https://www.nseindia.com/market-data/initial-public-offers" description="NSE IPO page" icon={ExternalLink} />
            <QuickLink title="BSE IPO" url="https://www.bseindia.com/markets/MarketInfo/IPO.aspx" description="BSE IPO page" icon={ExternalLink} />
            <QuickLink title="SEBI Scorecard" url="https://www.sebi.gov.in/sebiweb/other/OtherAction.do?doRecognised=yes" description="Registrar scorecard" icon={ExternalLink} />
            <QuickLink title="Chittorgarh" url="https://www.chittorgarh.com/ipo/" description="IPO analysis & reviews" icon={ExternalLink} />
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

function StatCard({ title, value, icon: Icon, color }: { title: string; value: number | string; icon: typeof Rocket; color: string }) {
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

export default IPO;