'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Bookmark, Plus, Search, RefreshCw, TrendingUp, TrendingDown, Star, Bell, X, Tag, BarChart2, AlertTriangle, Loader2 } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';
import { Tabs, TabList, TabTrigger, TabContent } from '@/components/ui/tabs';

interface WatchlistItem {
  id: string;
  symbol: string;
  name: string;
  ltp: number;
  change: number;
  changePct: number;
  volume: string;
  high: number;
  low: number;
  open: number;
  prevClose: number;
  vwap: number;
  rsi: number;
  signal: 'STRONG BUY' | 'BUY' | 'HOLD' | 'SELL' | 'STRONG SELL';
  alerts: { type: string; value: number; enabled: boolean }[];
  addedAt: string;
  tags: string[];
  notes: string;
}

interface Watchlist {
  id: string;
  name: string;
  description: string;
  items: string[]; // symbol IDs
  createdAt: string;
  updatedAt: string;
  isDefault: boolean;
}

const MOCK_WATCHLISTS: Watchlist[] = [
  { id: 'wl-1', name: 'Core Portfolio', description: 'Long-term holdings & convictions', items: ['1', '2', '3', '4', '5'], createdAt: '2024-01-15', updatedAt: '2024-11-20', isDefault: true },
  { id: 'wl-2', name: 'Intraday Setups', description: 'High momentum ORB/breakout candidates', items: ['1', '6', '7', '8', '9', '10', '11'], createdAt: '2024-06-10', updatedAt: '2024-11-27', isDefault: false },
  { id: 'wl-3', name: 'Earnings Watch', description: 'Stocks reporting this week', items: ['2', '3', '4', '12', '13'], createdAt: '2024-11-01', updatedAt: '2024-11-25', isDefault: false },
  { id: 'wl-4', name: 'Dividend Aristocrats', description: 'Consistent dividend payers', items: ['5', '14', '15', '16'], createdAt: '2023-12-01', updatedAt: '2024-10-15', isDefault: false },
  { id: 'wl-5', name: 'Momentum Leaders', description: 'RSI > 60, volume surge, trending', items: ['1', '6', '9', '17', '18'], createdAt: '2024-09-15', updatedAt: '2024-11-26', isDefault: false },
];

const MOCK_ITEMS: WatchlistItem[] = [
  { id: '1', symbol: 'TATAMOTORS', name: 'Tata Motors Ltd', ltp: 985.40, change: 3.45, changePct: 3.45, volume: '4.8M', high: 992.00, low: 958.00, open: 962.50, prevClose: 952.00, vwap: 972.50, rsi: 68.5, signal: 'STRONG BUY', alerts: [{ type: 'Price Above', value: 980, enabled: true }, { type: 'RSI > 70', value: 70, enabled: true }], addedAt: '2024-11-01', tags: ['ORB', 'Auto', 'Momentum'], notes: 'ORB 15m breakout confirmed. Target 1015. SL 955.' },
  { id: '2', symbol: 'RELIANCE', name: 'Reliance Industries Ltd', ltp: 2980.40, change: 2.15, changePct: 2.15, volume: '3.2M', high: 2995.00, low: 2945.00, open: 2960.00, prevClose: 2918.00, vwap: 2965.80, rsi: 64.2, signal: 'BUY', alerts: [{ type: 'Price Above', value: 3000, enabled: false }, { type: 'VWAP Reclaim', value: 2965, enabled: true }], addedAt: '2024-01-20', tags: ['Core', 'Energy', 'Dividend'], notes: 'Q3 beat. O2C margins improving. Target 3200.' },
  { id: '3', symbol: 'TCS', name: 'Tata Consultancy Services', ltp: 4120.10, change: 1.85, changePct: 1.85, volume: '2.1M', high: 4145.00, low: 4085.00, open: 4100.00, prevClose: 4045.00, vwap: 4118.50, rsi: 58.3, signal: 'BUY', alerts: [{ type: 'Earnings', value: 0, enabled: true }], addedAt: '2024-02-15', tags: ['Core', 'IT', 'Quality'], notes: 'Steady compounder. FY25 guidance 8-10%.' },
  { id: '4', symbol: 'HDFCBANK', name: 'HDFC Bank Ltd', ltp: 1742.60, change: 0.95, changePct: 0.95, volume: '5.6M', high: 1750.00, low: 1725.00, open: 1735.00, prevClose: 1726.00, vwap: 1735.20, rsi: 55.8, signal: 'BUY', alerts: [{ type: 'Price Above', value: 1750, enabled: true }], addedAt: '2024-03-10', tags: ['Core', 'Banking', 'Merger'], notes: 'Merger integration ahead. Target 1950.' },
  { id: '5', symbol: 'ICICIBANK', name: 'ICICI Bank Ltd', ltp: 1089.30, change: 1.25, changePct: 1.25, volume: '2.8M', high: 1095.00, low: 1075.00, open: 1082.00, prevClose: 1076.00, vwap: 1078.50, rsi: 61.8, signal: 'BUY', alerts: [{ type: 'RSI > 60', value: 60, enabled: true }], addedAt: '2024-04-05', tags: ['Core', 'Banking', 'Growth'], notes: 'Consistent performer. Credit growth 18%.' },
  { id: '6', symbol: 'SBIN', name: 'State Bank of India', ltp: 825.40, change: 1.85, changePct: 1.85, volume: '5.1M', high: 832.00, low: 810.00, open: 818.00, prevClose: 810.00, vwap: 818.20, rsi: 71.3, signal: 'STRONG BUY', alerts: [{ type: 'ORB Breakout', value: 822, enabled: true }], addedAt: '2024-07-20', tags: ['Banking', 'Value', 'PSU'], notes: 'ORB 15m+30m breakout. Asset quality improving.' },
  { id: '7', symbol: 'BAJFINANCE', name: 'Bajaj Finance Ltd', ltp: 7245.60, change: 2.80, changePct: 2.80, volume: '890K', high: 7280.00, low: 7120.00, open: 7180.00, prevClose: 7050.00, vwap: 7120.40, rsi: 69.1, signal: 'BUY', alerts: [{ type: 'Cup & Handle', value: 7250, enabled: true }], addedAt: '2024-08-10', tags: ['NBFC', 'Growth', 'Pattern'], notes: 'Cup & handle breakout. Target 7800.' },
  { id: '8', symbol: 'LT', name: 'Larsen & Toubro Ltd', ltp: 3456.80, change: 1.67, changePct: 1.67, volume: '1.2M', high: 3475.00, low: 3410.00, open: 3425.00, prevClose: 3400.00, vwap: 3420.50, rsi: 66.8, signal: 'BUY', alerts: [{ type: 'Order Inflow', value: 0, enabled: true }], addedAt: '2024-09-01', tags: ['Capital Goods', 'Infra', 'Order Book'], notes: 'Strong order book. Margin expansion.' },
  { id: '9', symbol: 'AXISBANK', name: 'Axis Bank Ltd', ltp: 1156.90, change: -0.28, changePct: -0.28, volume: '2.1M', high: 1165.00, low: 1148.00, open: 1160.00, prevClose: 1160.00, vwap: 1158.40, rsi: 48.5, signal: 'HOLD', alerts: [], addedAt: '2024-10-10', tags: ['Banking', 'Turnaround'], notes: 'Waiting for ORB 30m confirmation.' },
  { id: '10', symbol: 'BHARTIARTL', name: 'Bharti Airtel Ltd', ltp: 1456.70, change: -0.32, changePct: -0.32, volume: '1.8M', high: 1468.00, low: 1445.00, open: 1462.00, prevClose: 1461.00, vwap: 1458.20, rsi: 52.1, signal: 'HOLD', alerts: [], addedAt: '2024-10-15', tags: ['Telecom', '5G', 'ARPU'], notes: 'ARPU improvement story. 5G rollout.' },
  { id: '11', symbol: 'ITC', name: 'ITC Ltd', ltp: 468.25, change: 0.18, changePct: 0.18, volume: '2.8M', high: 472.00, low: 465.00, open: 467.00, prevClose: 467.40, vwap: 467.80, rsi: 55.2, signal: 'HOLD', alerts: [{ type: 'Dividend', value: 0, enabled: true }], addedAt: '2024-01-15', tags: ['FMCG', 'Dividend', 'Cigarette'], notes: 'Dividend yield 3.2%. Rural recovery.' },
  { id: '12', symbol: 'INFY', name: 'Infosys Ltd', ltp: 1845.00, change: -0.75, changePct: -0.75, volume: '3.2M', high: 1860.00, low: 1835.00, open: 1855.00, prevClose: 1859.00, vwap: 1852.10, rsi: 42.1, signal: 'SELL', alerts: [{ type: 'Guidance Cut', value: 0, enabled: true }], addedAt: '2024-11-20', tags: ['IT', 'Earnings', 'Avoid'], notes: 'Guidance cut. Avoid near term.' },
  { id: '13', symbol: 'SUNPHARMA', name: 'Sun Pharmaceutical', ltp: 1580.00, change: 1.20, changePct: 1.20, volume: '1.5M', high: 1590.00, low: 1560.00, open: 1570.00, prevClose: 1561.00, vwap: 1575.00, rsi: 62.4, signal: 'BUY', alerts: [], addedAt: '2024-11-10', tags: ['Pharma', 'FDA', 'Specialty'], notes: 'US specialty pipeline strong.' },
  { id: '14', symbol: 'POWERGRID', name: 'Power Grid Corp', ltp: 325.50, change: 0.45, changePct: 0.45, volume: '2.5M', high: 328.00, low: 322.00, open: 324.00, prevClose: 324.00, vwap: 324.80, rsi: 58.7, signal: 'BUY', alerts: [{ type: 'Dividend', value: 0, enabled: true }], addedAt: '2023-12-01', tags: ['Dividend', 'PSU', 'Monopoly'], notes: 'Dividend aristocrat. Regulated returns.' },
  { id: '15', symbol: 'COALINDIA', name: 'Coal India Ltd', ltp: 485.00, change: -0.15, changePct: -0.15, volume: '3.2M', high: 490.00, low: 480.00, open: 488.00, prevClose: 486.00, vwap: 484.50, rsi: 54.3, signal: 'HOLD', alerts: [], addedAt: '2023-12-01', tags: ['Dividend', 'PSU', 'Commodity'], notes: 'High dividend yield. Volume growth.' },
  { id: '16', symbol: 'NTPC', name: 'NTPC Ltd', ltp: 385.00, change: 0.25, changePct: 0.25, volume: '4.1M', high: 388.00, low: 382.00, open: 384.00, prevClose: 384.00, vwap: 383.50, rsi: 60.2, signal: 'BUY', alerts: [], addedAt: '2023-12-01', tags: ['Dividend', 'PSU', 'Power'], notes: 'Capacity addition. Green energy pivot.' },
  { id: '17', symbol: 'MARUTI', name: 'Maruti Suzuki', ltp: 12445.80, change: 1.10, changePct: 1.10, volume: '480K', high: 12500.00, low: 12350.00, open: 12400.00, prevClose: 12310.00, vwap: 12420.00, rsi: 65.8, signal: 'BUY', alerts: [], addedAt: '2024-09-15', tags: ['Auto', 'Market Leader', 'SUV'], notes: 'SUV mix improving. EV launch FY25.' },
  { id: '18', symbol: 'TATASTEEL', name: 'Tata Steel Ltd', ltp: 158.50, change: 2.10, changePct: 2.10, volume: '8.5M', high: 160.00, low: 155.00, open: 156.00, prevClose: 155.00, vwap: 157.20, rsi: 70.2, signal: 'STRONG BUY', alerts: [{ type: 'China Stimulus', value: 0, enabled: true }], addedAt: '2024-11-01', tags: ['Metal', 'China', 'Commodity'], notes: 'China stimulus beneficiary. Export duty removal.' },
];

const SIGNAL_COLORS: Record<WatchlistItem['signal'], { bg: string; text: string; icon: typeof TrendingUp | typeof TrendingDown }> = {
  'STRONG BUY': { bg: 'bg-bullish/10', text: 'text-bullish', icon: TrendingUp },
  'BUY': { bg: 'bg-bullish/10', text: 'text-bullish', icon: TrendingUp },
  'HOLD': { bg: 'bg-warning/10', text: 'text-warning', icon: AlertTriangle },
  'SELL': { bg: 'bg-bearish/10', text: 'text-bearish', icon: TrendingDown },
  'STRONG SELL': { bg: 'bg-bearish/10', text: 'text-bearish', icon: TrendingDown },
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

export function Watchlist() {
  const [isLoading, setIsLoading] = useState(true);
  const [activeWatchlist, setActiveWatchlist] = useState<string>('wl-1');
  const [searchQuery, setSearchQuery] = useState('');
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newWatchlistName, setNewWatchlistName] = useState('');
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setLastUpdated(new Date());
    } catch {
      // Error handling
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const currentWatchlist = MOCK_WATCHLISTS.find(w => w.id === activeWatchlist) || MOCK_WATCHLISTS[0];
  const watchlistItems = MOCK_ITEMS.filter(item => currentWatchlist.items.includes(item.id));

  const filteredItems = useMemo(() => {
    if (!searchQuery) return watchlistItems;
    const query = searchQuery.toLowerCase();
    return watchlistItems.filter(item =>
      item.symbol.toLowerCase().includes(query) ||
      item.name.toLowerCase().includes(query) ||
      item.tags.some(t => t.toLowerCase().includes(query))
    );
  }, [watchlistItems, searchQuery]);

  const handleCreateWatchlist = () => {
    if (newWatchlistName.trim()) {
      const newId = `wl-${Date.now()}`;
      // In real app, would add to store/backend
      setActiveWatchlist(newId);
      setShowCreateModal(false);
      setNewWatchlistName('');
    }
  };

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Bookmark className="h-6 w-6 text-primary" aria-hidden="true" />
            Personal Watchlists
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Multiple customizable watchlists with real-time quotes, alerts, and quick-chart access
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <Button variant="primary" size="sm" onClick={() => setShowCreateModal(true)}>
            <Plus className="h-4 w-4 mr-1" />
            New Watchlist
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
          </span>
        </div>
      </div>

      {/* Watchlist Tabs */}
      <Tabs value={activeWatchlist} onValueChange={setActiveWatchlist} className="space-y-md">
        <TabList className="flex flex-wrap gap-1 overflow-x-auto p-1 rounded-lg bg-card border border-border" role="tablist">
          {MOCK_WATCHLISTS.map((wl) => (
            <TabTrigger
              key={wl.id}
              value={wl.id}
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-md text-sm font-medium transition-colors whitespace-nowrap',
                wl.isDefault && 'bg-primary/10 text-primary'
              )}
              role="tab"
            >
              <Bookmark className={cn('h-3.5 w-3.5', wl.isDefault && 'text-primary')} />
              <span>{wl.name}</span>
              <Badge variant="default" size="sm" className="text-[10px]">{wl.items.length}</Badge>
              {wl.isDefault && <Star className="h-3 w-3 fill-current text-warning" />}
            </TabTrigger>
          ))}
          <TabTrigger
            value="create-new"
            onClick={() => setShowCreateModal(true)}
            className="flex items-center gap-1.5 px-3 py-2 rounded-md text-sm font-medium text-muted-foreground hover:text-foreground transition-colors whitespace-nowrap"
            role="tab"
            disabled
          >
            <Plus className="h-3.5 w-3.5" />
          </TabTrigger>
        </TabList>

        {/* Watchlist Content */}
        {MOCK_WATCHLISTS.map((wl) => (
          <TabContent key={wl.id} value={wl.id} className="space-y-md" role="tabpanel">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md mb-md">
              <div>
                <CardTitle className="text-base font-semibold flex items-center gap-sm">
                  <Bookmark className="h-4 w-4 text-primary" />
                  {wl.name}
                  {wl.isDefault && <Badge variant="default" size="sm" className="text-[10px] text-primary">Default</Badge>}
                </CardTitle>
                <p className="text-sm text-muted-foreground mt-xs">{wl.description} • {wl.items.length} symbols</p>
              </div>
              <div className="flex items-center gap-sm">
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
                  <Input
                    type="text"
                    placeholder="Filter symbols..."
                    value={searchQuery}
                    onChange={e => setSearchQuery(e.target.value)}
                    className="pl-9 h-9 w-64"
                  />
                </div>
              </div>
            </div>

            {isLoading ? (
              <div className="h-[400px] flex items-center justify-center">
                <Loader2 className="h-8 w-8 animate-spin text-primary" />
              </div>
            ) : filteredItems.length === 0 ? (
              <Card className="card-dashboard">
                <CardBody className="p-lg text-center">
                  <Bookmark className="h-12 w-12 text-muted-foreground/50 mx-auto mb-md" />
                  <p className="text-muted-foreground">No symbols in this watchlist</p>
                  <p className="text-xs text-muted-foreground/70 mt-xs">Add symbols from the screener or search</p>
                </CardBody>
              </Card>
            ) : (
              <Card className="card-dashboard">
                <CardBody className="p-0">
                  <div className="overflow-x-auto">
                    <table className="w-full" role="table">
                      <thead>
                        <tr className="border-b border-border bg-muted/30">
                          <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                          <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Name</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">LTP</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Change</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">% Chg</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Volume</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">High / Low</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">VWAP</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">RSI</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Signal</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Alerts</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Tags</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/50">
                        {filteredItems.map((item, index) => {
                          const signalConfig = SIGNAL_COLORS[item.signal];
                          const SignalIcon = signalConfig.icon;
                          const activeAlerts = item.alerts.filter(a => a.enabled).length;
                          return (
                            <tr key={item.id} className={cn(index % 2 === 0 ? 'bg-muted/20' : '', item.signal === 'STRONG BUY' && 'bg-bullish/5')}>
                              <td className="px-4 py-3 font-semibold text-foreground font-mono">{item.symbol}</td>
                              <td className="px-4 py-3">
                                <p className="text-sm font-medium text-foreground truncate max-w-[160px]">{item.name}</p>
                              </td>
                              <td className="px-4 py-3 text-center font-mono text-sm font-semibold text-foreground">{formatCurrency(item.ltp)}</td>
                              <td className="px-4 py-3 text-center font-mono text-sm" style={{ color: item.change >= 0 ? 'hsl(var(--bullish))' : 'hsl(var(--bearish))' }}>
                                {item.change >= 0 ? '+' : ''}{formatCurrency(item.change)}
                              </td>
                              <td className="px-4 py-3 text-center font-mono text-sm font-bold" style={{ color: item.changePct >= 0 ? 'hsl(var(--bullish))' : 'hsl(var(--bearish))' }}>
                                {formatPercent(item.changePct)}
                              </td>
                              <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">{item.volume}</td>
                              <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">
                                {formatCurrency(item.high)} / {formatCurrency(item.low)}
                              </td>
                              <td className="px-4 py-3 text-center font-mono text-sm text-primary">{formatCurrency(item.vwap)}</td>
                              <td className="px-4 py-3 text-center font-mono text-sm" style={{ color: item.rsi >= 70 ? 'hsl(var(--bearish))' : item.rsi <= 30 ? 'hsl(var(--bullish))' : 'hsl(var(--foreground))' }}>
                                {item.rsi.toFixed(1)}
                              </td>
                              <td className="px-4 py-3 text-center">
                                <Badge variant="default" size="sm" className={cn(signalConfig.bg, signalConfig.text, 'text-[10px]')} dot>
                                  <SignalIcon className="h-2.5 w-2.5 mr-1" />
                                  {item.signal}
                                </Badge>
                              </td>
                              <td className="px-4 py-3 text-center">
                                {activeAlerts > 0 ? (
                                  <Badge variant="info" size="sm" dot className="text-[10px]">
                                    <Bell className="h-2.5 w-2.5 mr-1" />
                                    {activeAlerts}
                                  </Badge>
                                ) : (
                                  <span className="text-xs text-muted-foreground">—</span>
                                )}
                              </td>
                              <td className="px-4 py-3 text-center">
                                <div className="flex flex-wrap justify-center gap-1">
                                  {item.tags.slice(0, 3).map((tag, i) => (
                                    <Badge key={i} variant="default" size="sm" className="text-[10px]">{tag}</Badge>
                                  ))}
                                  {item.tags.length > 3 && (
                                    <Badge variant="default" size="sm" className="text-[10px] text-muted-foreground">+{item.tags.length - 3}</Badge>
                                  )}
                                </div>
                              </td>
                              <td className="px-4 py-3 text-center">
                                <div className="flex items-center justify-center gap-1">
                                  <Button variant="ghost" size="icon" className="h-7 w-7" aria-label="Chart">
                                    <BarChart2 className="h-3.5 w-3.5" />
                                  </Button>
                                  <Button variant="ghost" size="icon" className="h-7 w-7" aria-label="Set Alert">
                                    <Bell className="h-3.5 w-3.5" />
                                  </Button>
                                  <Button variant="ghost" size="icon" className="h-7 w-7" aria-label="Notes">
                                    <Tag className="h-3.5 w-3.5" />
                                  </Button>
                                  <Button variant="ghost" size="icon" className="h-7 w-7" aria-label="Remove">
                                    <X className="h-3.5 w-3.5 text-destructive" />
                                  </Button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </CardBody>
              </Card>
            )}
          </TabContent>
        ))}

        {/* Create New Watchlist Modal */}
        {showCreateModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 animate-in fade-in">
            <Card className="w-full max-w-md animate-in slide-in-from-top-4">
              <CardHeader>
                <CardTitle className="text-lg">Create New Watchlist</CardTitle>
              </CardHeader>
              <CardBody className="space-y-md">
                <Input
                  type="text"
                  placeholder="Watchlist name (e.g., 'Swing Trades')"
                  value={newWatchlistName}
                  onChange={e => setNewWatchlistName(e.target.value)}
                  autoFocus
                />
                <div className="flex justify-end gap-sm pt-md">
                  <Button variant="outline" onClick={() => setShowCreateModal(false)}>Cancel</Button>
                  <Button variant="primary" onClick={handleCreateWatchlist} disabled={!newWatchlistName.trim()}>
                    Create
                  </Button>
                </div>
              </CardBody>
            </Card>
          </div>
        )}
      </Tabs>
    </div>
  );
}

export default Watchlist;