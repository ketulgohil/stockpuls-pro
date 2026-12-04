import { formatStockSymbol } from '@/lib/stockSymbol';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useState, useMemo } from 'react';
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
  { id: '1', symbol: 'TATAMOTORS', name: 'Tata Motors Ltd', rsi: 68.5, signal: 'STRONG BUY', alerts: [{ type: 'Price Above', value: 980, enabled: true }, { type: 'RSI > 70', value: 70, enabled: true }], addedAt: '2024-11-01', tags: ['ORB', 'Auto', 'Momentum'], notes: 'ORB 15m breakout confirmed. Target 1015. SL 955.' },
  { id: '2', symbol: 'RELIANCE', name: 'Reliance Industries Ltd', rsi: 64.2, signal: 'BUY', alerts: [{ type: 'Price Above', value: 3000, enabled: false }, { type: 'VWAP Reclaim', value: 2965, enabled: true }], addedAt: '2024-01-20', tags: ['Core', 'Energy', 'Dividend'], notes: 'Q3 beat. O2C margins improving. Target 3200.' },
  { id: '3', symbol: 'TCS', name: 'Tata Consultancy Services', rsi: 58.3, signal: 'BUY', alerts: [{ type: 'Earnings', value: 0, enabled: true }], addedAt: '2024-02-15', tags: ['Core', 'IT', 'Quality'], notes: 'Steady compounder. FY25 guidance 8-10%.' },
  { id: '4', symbol: 'HDFCBANK', name: 'HDFC Bank Ltd', rsi: 55.8, signal: 'BUY', alerts: [{ type: 'Price Above', value: 1750, enabled: true }], addedAt: '2024-03-10', tags: ['Core', 'Banking', 'Merger'], notes: 'Merger integration ahead. Target 1950.' },
  { id: '5', symbol: 'ICICIBANK', name: 'ICICI Bank Ltd', rsi: 61.8, signal: 'BUY', alerts: [{ type: 'RSI > 60', value: 60, enabled: true }], addedAt: '2024-04-05', tags: ['Core', 'Banking', 'Growth'], notes: 'Consistent performer. Credit growth 18%.' },
  { id: '6', symbol: 'SBIN', name: 'State Bank of India', rsi: 71.3, signal: 'STRONG BUY', alerts: [{ type: 'ORB Breakout', value: 822, enabled: true }], addedAt: '2024-07-20', tags: ['Banking', 'Value', 'PSU'], notes: 'ORB 15m+30m breakout. Asset quality improving.' },
  { id: '7', symbol: 'BAJFINANCE', name: 'Bajaj Finance Ltd', rsi: 69.1, signal: 'BUY', alerts: [{ type: 'Cup & Handle', value: 7250, enabled: true }], addedAt: '2024-08-10', tags: ['NBFC', 'Growth', 'Pattern'], notes: 'Cup & handle breakout. Target 7800.' },
  { id: '8', symbol: 'LT', name: 'Larsen & Toubro Ltd', rsi: 66.8, signal: 'BUY', alerts: [{ type: 'Order Inflow', value: 0, enabled: true }], addedAt: '2024-09-01', tags: ['Capital Goods', 'Infra', 'Order Book'], notes: 'Strong order book. Margin expansion.' },
  { id: '9', symbol: 'AXISBANK', name: 'Axis Bank Ltd', rsi: 48.5, signal: 'HOLD', alerts: [], addedAt: '2024-10-10', tags: ['Banking', 'Turnaround'], notes: 'Waiting for ORB 30m confirmation.' },
  { id: '10', symbol: 'BHARTIARTL', name: 'Bharti Airtel Ltd', rsi: 52.1, signal: 'HOLD', alerts: [], addedAt: '2024-10-15', tags: ['Telecom', '5G', 'ARPU'], notes: 'ARPU improvement story. 5G rollout.' },
  { id: '11', symbol: 'ITC', name: 'ITC Ltd', rsi: 55.2, signal: 'HOLD', alerts: [{ type: 'Dividend', value: 0, enabled: true }], addedAt: '2024-01-15', tags: ['FMCG', 'Dividend', 'Cigarette'], notes: 'Dividend yield 3.2%. Rural recovery.' },
  { id: '12', symbol: 'INFY', name: 'Infosys Ltd', rsi: 42.1, signal: 'SELL', alerts: [{ type: 'Guidance Cut', value: 0, enabled: true }], addedAt: '2024-11-20', tags: ['IT', 'Earnings', 'Avoid'], notes: 'Guidance cut. Avoid near term.' },
  { id: '13', symbol: 'SUNPHARMA', name: 'Sun Pharmaceutical', rsi: 62.4, signal: 'BUY', alerts: [], addedAt: '2024-11-10', tags: ['Pharma', 'FDA', 'Specialty'], notes: 'US specialty pipeline strong.' },
  { id: '14', symbol: 'POWERGRID', name: 'Power Grid Corp', rsi: 58.7, signal: 'BUY', alerts: [{ type: 'Dividend', value: 0, enabled: true }], addedAt: '2023-12-01', tags: ['Dividend', 'PSU', 'Monopoly'], notes: 'Dividend aristocrat. Regulated returns.' },
  { id: '15', symbol: 'COALINDIA', name: 'Coal India Ltd', rsi: 54.3, signal: 'HOLD', alerts: [], addedAt: '2023-12-01', tags: ['Dividend', 'PSU', 'Commodity'], notes: 'High dividend yield. Volume growth.' },
  { id: '16', symbol: 'NTPC', name: 'NTPC Ltd', rsi: 60.2, signal: 'BUY', alerts: [], addedAt: '2023-12-01', tags: ['Dividend', 'PSU', 'Power'], notes: 'Capacity addition. Green energy pivot.' },
  { id: '17', symbol: 'MARUTI', name: 'Maruti Suzuki', rsi: 65.8, signal: 'BUY', alerts: [], addedAt: '2024-09-15', tags: ['Auto', 'Market Leader', 'SUV'], notes: 'SUV mix improving. EV launch FY25.' },
  { id: '18', symbol: 'TATASTEEL', name: 'Tata Steel Ltd', rsi: 70.2, signal: 'STRONG BUY', alerts: [{ type: 'China Stimulus', value: 0, enabled: true }], addedAt: '2024-11-01', tags: ['Metal', 'China', 'Commodity'], notes: 'China stimulus beneficiary. Export duty removal.' },
];

const SIGNAL_COLORS: Record<WatchlistItem['signal'], { bg: string; text: string; icon: typeof TrendingUp | typeof TrendingDown }> = {
  'STRONG BUY': { bg: 'bg-bullish/10', text: 'text-bullish', icon: TrendingUp },
  'BUY': { bg: 'bg-bullish/10', text: 'text-bullish', icon: TrendingUp },
  'HOLD': { bg: 'bg-warning/10', text: 'text-warning', icon: AlertTriangle },
  'SELL': { bg: 'bg-bearish/10', text: 'text-bearish', icon: TrendingDown },
  'STRONG SELL': { bg: 'bg-bearish/10', text: 'text-bearish', icon: TrendingDown },
};

export function Watchlist() {
  const [activeWatchlist, setActiveWatchlist] = useState<string>('wl-1');
  const [searchQuery, setSearchQuery] = useState('');
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newWatchlistName, setNewWatchlistName] = useState('');
  const currentWatchlist = MOCK_WATCHLISTS.find(w => w.id === activeWatchlist) || MOCK_WATCHLISTS[0];
  const watchlistItems = MOCK_ITEMS.filter(item => currentWatchlist.items.includes(item.id));

  const quotes = useLiveQuotes(watchlistItems.map(item => item.symbol));
  const isLoading = quotes.isPending;
  const lastUpdated = quotes.dataUpdatedAt ? new Date(quotes.dataUpdatedAt) : null;
  const fetchData = () => { void quotes.refetch(); };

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
            Example watchlists with market quotes. Signals, alerts, and notes are sample data.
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
            Quotes received: {lastUpdated?.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', second: '2-digit' }) ?? '—'} IST
          </span>
        </div>
      </div>

      {quotes.isError && <p className="text-sm text-warning" role="status">Quotes unavailable. Use Refresh to retry.</p>}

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
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Last price</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Change</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Change %</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Volume</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">High / Low</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">VWAP</th>
                          <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">RSI</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Signal</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Alerts</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Tags</th>
                          <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/50">
                        {filteredItems.map((item, index) => {
                          const quote = quotes.data?.[item.symbol];
                          const signalConfig = SIGNAL_COLORS[item.signal];
                          const SignalIcon = signalConfig.icon;
                          const activeAlerts = item.alerts.filter(a => a.enabled).length;
                          return (
                            <tr key={item.id} className={cn(index % 2 === 0 ? 'bg-muted/20' : '', item.signal === 'STRONG BUY' && 'bg-bullish/5')}>
                              <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(item.symbol)}</td>
                              <td className="px-4 py-3">
                                <p className="text-sm font-medium text-foreground truncate max-w-[160px]">{formatStockSymbol(item.name)}</p>
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatQuotePrice(quote?.price)}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm" style={{ color: (quote?.change ?? 0) >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>
                                {quote && quote.change > 0 ? '+' : ''}{formatQuotePrice(quote?.change)}
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm font-bold" style={{ color: (quote?.changePercent ?? 0) >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>
                                {formatQuoteChange(quote?.changePercent)}
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{quote?.volume?.toLocaleString() ?? '—'}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">
                                {formatQuotePrice(quote?.dayHigh)} / {formatQuotePrice(quote?.dayLow)}
                              </td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm text-primary">{formatQuotePrice(quote?.vwap)}</td>
                              <td className="px-4 py-3 text-right tabular-nums text-sm" style={{ color: item.rsi >= 70 ? 'var(--color-bearish)' : item.rsi <= 30 ? 'var(--color-bullish)' : 'var(--color-foreground)' }}>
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