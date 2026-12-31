import { formatStockSymbol } from '@/lib/stockSymbol';
import { formatResearchPriceChange } from '@/features/research/format';
import '@/features/trading/trading.css';
import { TradeModeBadge } from '@/features/trading/tradeLabels';
import { useLivePortfolio } from '@/api/livePortfolio';
import { api, ApiError } from '@/api/client';
import { AlertApiAccess } from '@/features/chart/AlertApiAccess';

import { useState, useCallback, useMemo } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Briefcase, TrendingUp, TrendingDown, DollarSign, PieChart, BarChart2, RefreshCw, Loader2, AlertTriangle, Search, Plus, Trash2 } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn, formatCompactCurrency, formatPercent } from '@/components/ui/cn';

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
  unrealizedPnL: number;
};

const SECTOR_COLORS: Record<string, string> = {
  'Energy': 'var(--color-warning)',
  'IT': 'var(--color-info)',
  'Banking': 'var(--color-primary)',
  'Telecom': 'var(--color-chart-text-muted)',
  'FMCG': 'var(--color-info)',
  'Capital Goods': 'var(--color-warning)',
};

const formatNumber = (value: number): string => {
  return value.toLocaleString('en-IN');
};

export function Portfolio() {
  const queryClient = useQueryClient();
  const [searchQuery, setSearchQuery] = useState('');
  const [sortConfig, setSortConfig] = useState<{ key: keyof Holding; direction: 'asc' | 'desc' }>({ key: 'weight', direction: 'desc' });
  const [addOpen, setAddOpen] = useState(false);
  const [addSymbol, setAddSymbol] = useState('');
  const [addQty, setAddQty] = useState('');
  const [addPrice, setAddPrice] = useState('');
  const [addError, setAddError] = useState('');
  const [sellTarget, setSellTarget] = useState<Holding | null>(null);
  const [sellQty, setSellQty] = useState('');
  const [sellPrice, setSellPrice] = useState('');
  const [sellError, setSellError] = useState('');
  const [confirmRemove, setConfirmRemove] = useState<string | null>(null);
  const [actionError, setActionError] = useState('');
  const portfolio = useLivePortfolio();
  const isLoading = portfolio.isPending;
  const lastUpdated = portfolio.dataUpdatedAt ? new Date(portfolio.dataUpdatedAt) : null;
  const fetchData = () => { void portfolio.refetch(); };

  const addHoldingMutation = useMutation({
    mutationFn: (payload: { symbol: string; quantity: number; buy_price: number }) =>
      api.post('/portfolio', payload),
    onSuccess: () => {
      setAddSymbol('');
      setAddQty('');
      setAddPrice('');
      setAddError('');
      setAddOpen(false);
      void queryClient.invalidateQueries({ queryKey: ['live-portfolio'] });
    },
    onError: (err) => {
      setAddError(err instanceof ApiError ? err.message : 'Failed to add holding.');
    },
  });

  const sellHoldingMutation = useMutation({
    mutationFn: ({ symbol, quantity, price }: { symbol: string; quantity: number; price: number | null }) =>
      api.post(`/portfolio/${encodeURIComponent(symbol)}/sell`, { quantity, price }),
    onSuccess: () => {
      setSellTarget(null);
      setSellQty('');
      setSellPrice('');
      setSellError('');
      void queryClient.invalidateQueries({ queryKey: ['live-portfolio'] });
    },
    onError: (err) => {
      setSellError(err instanceof ApiError ? err.message : 'Failed to sell holding.');
    },
  });

  const removeHoldingMutation = useMutation({
    mutationFn: (symbol: string) => api.delete(`/portfolio/${encodeURIComponent(symbol)}`),
    onSuccess: () => {
      setConfirmRemove(null);
      setActionError('');
      void queryClient.invalidateQueries({ queryKey: ['live-portfolio'] });
    },
    onError: (err) => {
      setActionError(err instanceof ApiError ? err.message : 'Failed to remove holding.');
    },
  });

  function handleAddSubmit(e: React.FormEvent) {
    e.preventDefault();
    const raw = addSymbol.trim().toUpperCase();
    const symbol = raw.includes('.') ? raw : `${raw}.NS`;
    const quantity = Number(addQty);
    const buy_price = Number(addPrice);
    if (!raw || !Number.isFinite(quantity) || quantity <= 0 || !Number.isFinite(buy_price) || buy_price <= 0) {
      setAddError('Enter a valid symbol, quantity (> 0), and buy price (> 0).');
      return;
    }
    setAddError('');
    addHoldingMutation.mutate({ symbol, quantity, buy_price });
  }

  function handleSellSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!sellTarget) return;
    const quantity = Number(sellQty);
    const parsedPrice = sellPrice.trim() ? Number(sellPrice) : null;
    if (!Number.isFinite(quantity) || quantity <= 0 || quantity > sellTarget.quantity) {
      setSellError(`Quantity must be between 0 and ${sellTarget.quantity}.`);
      return;
    }
    if (parsedPrice !== null && (!Number.isFinite(parsedPrice) || parsedPrice <= 0)) {
      setSellError('Sell price must be greater than 0, or leave blank for live price.');
      return;
    }
    setSellError('');
    sellHoldingMutation.mutate({ symbol: sellTarget.symbol, quantity, price: parsedPrice });
  }
  const holdings = useMemo((): Holding[] => {
    const total = portfolio.data?.summary.totalValue || 0;
    return (portfolio.data?.holdings ?? []).flatMap(row => {
      if (row.currentValue === null || row.currentPrice === null) return [];
      return [{
        ...row, id: row.symbol, avgPrice: row.buyPrice, currentPrice: row.currentPrice,
        currentValue: row.currentValue, pnl: row.pnl ?? 0, pnlPercent: row.pnlPercent ?? 0,
        dayChange: row.dayChange ?? 0, dayChangePercent: row.dayChangePercent ?? 0,
        marketCap: '—', weight: total > 0 ? row.currentValue / total * 100 : 0,
      }];
    });
  }, [portfolio.data]);

  const summary = useMemo((): PortfolioSummary => {
    const totalInvested = holdings.reduce((sum, h) => sum + h.invested, 0);
    const currentValue = holdings.reduce((sum, h) => sum + h.currentValue, 0);
    const totalPnL = currentValue - totalInvested;
    const totalPnLPercent = totalInvested ? totalPnL / totalInvested * 100 : 0;
    const dayPnL = holdings.reduce((sum, h) => sum + h.dayChange, 0);
    const dayPnLPercent = currentValue === dayPnL ? 0 : dayPnL / (currentValue - dayPnL) * 100;
    return {
      totalInvested,
      currentValue,
      totalPnL,
      totalPnLPercent,
      dayPnL,
      dayPnLPercent,
      unrealizedPnL: totalPnL,
    };
  }, [holdings]);

  const sectorExposure = useMemo((): SectorExposure[] => {
    const sectorMap = new Map<string, { value: number; holdings: number }>();
    holdings.forEach(h => {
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
        percentage: totalValue > 0 ? (data.value / totalValue) * 100 : 0,
        color: SECTOR_COLORS[sector] || 'var(--color-chart-text-muted)',
        holdings: data.holdings,
      }))
      .sort((a, b) => b.value - a.value);
  }, [holdings]);

  const filteredHoldings = useMemo(() => {
    let result = [...holdings];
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
  }, [holdings, searchQuery, sortConfig]);

  const handleSort = useCallback((key: keyof Holding) => {
    setSortConfig(prev => ({
      key,
      direction: prev.key === key && prev.direction === 'desc' ? 'asc' : 'desc',
    }));
  }, []);

  const unmarked = Math.max(0, (portfolio.data?.holdings.length ?? 0) - holdings.length);
  const largest = holdings.reduce<Holding | undefined>((current, holding) =>
    !current || holding.weight > current.weight ? holding : current, undefined);

  return (
    <div className="trading-workspace space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Briefcase className="h-6 w-6 text-primary" aria-hidden="true" />
            Portfolio & Holdings
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Tracked holdings valued using market quotes.
          </p>
        </div>
        <div className="flex items-center gap-sm flex-wrap">
          <TradeModeBadge mode="marked" />
          <Button size="sm" className="min-h-[44px] sm:min-h-0" onClick={() => {
            setAddOpen(v => {
              const next = !v;
              if (next) {
                requestAnimationFrame(() => {
                  document.getElementById('portfolio-add-holding')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                });
              }
              return next;
            });
            setAddError('');
          }}>
            <Plus className="h-4 w-4" />
            Add holding
          </Button>
          <Button variant="outline" size="sm" className="min-h-[44px] sm:min-h-0" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated ? lastUpdated.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' }) + ' IST' : '—'}
          </span>
        </div>
      </div>

      {portfolio.isError && <div className="space-y-3 rounded-md border border-border bg-card p-3">
        <div className="flex flex-wrap items-center gap-2">
          <p role="status" className="text-sm text-warning">
            {portfolio.data
              ? 'Latest refresh failed. Showing the last available portfolio snapshot.'
              : portfolio.error instanceof ApiError && portfolio.error.status === 401
                ? 'Portfolio requires your StockPulse API key (APP_API_KEY).'
                : 'Portfolio unavailable. Check your connection or API key.'}
          </p>
          <Button variant="outline" size="sm" onClick={fetchData}>Retry portfolio</Button>
        </div>
        {portfolio.error instanceof ApiError && portfolio.error.status === 401 && (
          <AlertApiAccess
            endpoint="/portfolio/live-pnl"
            submitLabel="Connect portfolio"
            ariaLabel="Connect portfolio API"
            onConnect={() => { void portfolio.refetch(); }}
          />
        )}
      </div>}
      {addOpen && (
        <Card id="portfolio-add-holding" className="card-dashboard">
          <CardHeader className="p-0 pb-md px-lg">
            <CardTitle className="text-base font-semibold">Add Holding</CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0">
            <form onSubmit={handleAddSubmit} className="grid grid-cols-1 sm:flex sm:flex-wrap sm:items-end gap-3">
              <div className="w-full sm:w-40">
                <Input
                  label="Symbol (e.g. RELIANCE)"
                  placeholder="RELIANCE"
                  value={addSymbol}
                  onChange={e => { setAddSymbol(e.target.value); setAddError(''); }}
                  required
                />
              </div>
              <div className="w-full sm:w-28">
                <Input
                  label="Quantity"
                  type="number"
                  step="any"
                  min="0.0001"
                  placeholder="10"
                  value={addQty}
                  onChange={e => { setAddQty(e.target.value); setAddError(''); }}
                  required
                />
              </div>
              <div className="w-full sm:w-36">
                <Input
                  label="Buy Price (₹)"
                  type="number"
                  step="any"
                  min="0.01"
                  placeholder="2500"
                  value={addPrice}
                  onChange={e => { setAddPrice(e.target.value); setAddError(''); }}
                  required
                />
              </div>
              <div className="flex items-center gap-2">
                <Button type="submit" size="sm" className="min-h-[44px] sm:min-h-0" disabled={addHoldingMutation.isPending}>
                  {addHoldingMutation.isPending ? 'Adding…' : 'Save holding'}
                </Button>
                <Button type="button" variant="ghost" size="sm" className="min-h-[44px] sm:min-h-0" onClick={() => setAddOpen(false)}>
                  Cancel
                </Button>
              </div>
              {addError && <p role="alert" className="w-full text-sm text-destructive">{addError}</p>}
            </form>
          </CardBody>
        </Card>
      )}

      {sellTarget && (
        <Card className="card-dashboard border-warning/40">
          <CardHeader className="p-0 pb-md px-lg">
            <CardTitle className="text-base font-semibold">
              Sell {formatStockSymbol(sellTarget.symbol)} (Available: {formatNumber(sellTarget.quantity)})
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0">
            <form onSubmit={handleSellSubmit} className="flex flex-wrap items-end gap-3">
              <div className="w-32">
                <Input
                  label="Sell Quantity"
                  type="number"
                  step="any"
                  min="0.0001"
                  max={sellTarget.quantity}
                  value={sellQty}
                  onChange={e => { setSellQty(e.target.value); setSellError(''); }}
                  required
                />
              </div>
              <div className="w-44">
                <Input
                  label="Sell Price (₹, optional)"
                  type="number"
                  step="any"
                  min="0.01"
                  placeholder="Live price"
                  value={sellPrice}
                  onChange={e => { setSellPrice(e.target.value); setSellError(''); }}
                />
              </div>
              <div className="flex items-center gap-2">
                <Button type="submit" size="sm" disabled={sellHoldingMutation.isPending}>
                  {sellHoldingMutation.isPending ? 'Recording sale…' : 'Confirm sell'}
                </Button>
                <Button type="button" variant="ghost" size="sm" onClick={() => setSellTarget(null)}>
                  Cancel
                </Button>
              </div>
              {sellError && <p role="alert" className="w-full text-sm text-destructive">{sellError}</p>}
            </form>
          </CardBody>
        </Card>
      )}

      {actionError && <p role="alert" className="text-sm text-destructive">{actionError}</p>}

      {unmarked > 0 && <p role="status" className="text-sm text-warning">{unmarked} {unmarked === 1 ? 'holding has' : 'holdings have'} no quote. The values and exposure below cover priced holdings.</p>}
      {(portfolio.data || !portfolio.isError) && <>
      {/* Summary KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-md">
        <KPICard
          title="Total Invested"
          value={isLoading ? '—' : formatCompactCurrency(summary.totalInvested)}
          icon={DollarSign}
          color="text-muted-foreground"
        />
        <KPICard
          title="Current Value"
          value={isLoading ? '—' : formatCompactCurrency(summary.currentValue)}
          icon={TrendingUp}
          color="text-foreground"
        />
        <KPICard
          title="Unrealized P&L"
          value={isLoading ? '—' : formatResearchPriceChange(summary.totalPnL)}
          subtitle={isLoading ? undefined : formatPercent(summary.totalPnLPercent)}
          icon={summary.totalPnL >= 0 ? TrendingUp : TrendingDown}
          color={summary.totalPnL >= 0 ? 'text-bullish' : 'text-destructive'}
        />
        <KPICard
          title="Day P&L"
          value={isLoading ? '—' : formatResearchPriceChange(summary.dayPnL)}
          subtitle={isLoading ? undefined : formatPercent(summary.dayPnLPercent)}
          icon={summary.dayPnL >= 0 ? TrendingUp : TrendingDown}
          color={summary.dayPnL >= 0 ? 'text-bullish' : 'text-destructive'}
        />
      </div>

      {/* Holdings Table */}
      <Card className="card-dashboard">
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
                  aria-label="Search holdings"
                  placeholder="Search holdings…"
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
              <div className="trading-table" role="region" aria-label="Holdings, scroll for more columns" tabIndex={0}>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">
                        <button onClick={() => handleSort('symbol')} className="flex items-center gap-1 hover:text-foreground transition-colors">
                          Symbol {sortConfig.key === 'symbol' && (sortConfig.direction === 'asc' ? '▲' : '▼')}
                        </button>
                      </th>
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
                      <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {filteredHoldings.map((holding, index) => (
                      <tr key={holding.id} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                        <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(holding.symbol)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatNumber(holding.quantity)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatCompactCurrency(holding.avgPrice)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatCompactCurrency(holding.currentPrice)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatCompactCurrency(holding.invested)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatCompactCurrency(holding.currentValue)}</td>
                        <td className="px-4 py-3 text-center">
                          <span className={cn('font-bold font-mono text-sm', holding.pnl >= 0 ? 'text-bullish' : 'text-destructive')}>
                            {formatResearchPriceChange(holding.pnl)} ({formatPercent(holding.pnlPercent)})
                          </span>
                        </td>
                        <td className="px-4 py-3 text-center">
                          <span className={cn('font-bold font-mono text-sm', holding.dayChange >= 0 ? 'text-bullish' : 'text-destructive')}>
                            {formatPercent(holding.dayChangePercent)}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-muted-foreground">{holding.weight.toFixed(1)}%</td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant="default" size="sm" className="text-[10px]">
                            {holding.sector}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => {
                                setSellTarget(holding);
                                setSellQty(String(holding.quantity));
                                setSellPrice(String(holding.currentPrice));
                                setSellError('');
                              }}
                            >
                              Sell
                            </Button>
                            {confirmRemove === holding.symbol ? (
                              <>
                                <Button
                                  variant="destructive"
                                  size="sm"
                                  disabled={removeHoldingMutation.isPending}
                                  onClick={() => removeHoldingMutation.mutate(holding.symbol)}
                                >
                                  Confirm
                                </Button>
                                <Button variant="ghost" size="sm" onClick={() => setConfirmRemove(null)}>
                                  Cancel
                                </Button>
                              </>
                            ) : (
                              <Button
                                variant="ghost"
                                size="icon"
                                aria-label={`Remove ${formatStockSymbol(holding.symbol)}`}
                                onClick={() => setConfirmRemove(holding.symbol)}
                              >
                                <Trash2 className="h-4 w-4 text-muted-foreground hover:text-destructive" />
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardBody>
        </Card>

      {/* Sector Exposure */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <PieChart className="h-4 w-4 text-primary" />
            Sector Exposure
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg pt-0">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-md">
            {sectorExposure.map((sector) => (
              <SectorRow key={sector.sector} sector={sector} />
            ))}
          </div>
          <div className="pt-md mt-md border-t border-border/50 text-sm text-muted-foreground">
            <p>Total: {formatCompactCurrency(sectorExposure.reduce((sum, s) => sum + s.value, 0))}</p>
          </div>
        </CardBody>
      </Card>

      {/* Summary Details */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">P&L Breakdown</CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg pt-0 space-y-md">
            <PnLRow label="Unrealized P&L" value={summary.unrealizedPnL} positive={summary.unrealizedPnL >= 0} />
            <PnLRow label="Day P&L" value={summary.dayPnL} positive={summary.dayPnL >= 0} />
            <p className="text-xs text-muted-foreground">Cash balance, realized P&L, and fees are unavailable in this holdings feed.</p>
            <div className="pt-md border-t border-border/50">
              <PnLRow label="Marked holdings value" value={summary.currentValue} positive={summary.totalPnL >= 0} isTotal />
            </div>
          </CardBody>
        </Card>

        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Concentration</CardTitle>
          </CardHeader>
          <CardBody className="space-y-2 p-4 pt-0 text-sm">
            <div className="flex flex-wrap justify-between gap-2"><span className="text-muted-foreground">Largest holding</span>
              <span>{largest ? `${formatStockSymbol(largest.symbol)} · ${largest.weight.toFixed(1)}%` : '—'}</span></div>
            <div className="flex flex-wrap justify-between gap-2"><span className="text-muted-foreground">Largest sector</span>
              <span>{sectorExposure[0] ? `${sectorExposure[0].sector} · ${sectorExposure[0].percentage.toFixed(1)}%` : '—'}</span></div>
          </CardBody>
        </Card>
      </div>
      </>}
    </div>
  );
}

function KPICard({ title, value, subtitle, icon: Icon, color }: { title: string; value: string; subtitle?: string; icon: typeof TrendingUp; color: string }) {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-3 sm:p-lg">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-xs text-muted-foreground uppercase tracking-wide mb-xs">{title}</p>
            <p className="font-bold font-mono text-base text-foreground whitespace-nowrap sm:text-xl">{value}</p>
            {subtitle && <p className={cn('text-sm mt-xs', color)}>{subtitle}</p>}
          </div>
          <Icon className={cn('hidden h-6 w-6 shrink-0 sm:block', color)} aria-hidden="true" />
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
        <span className="text-sm font-mono text-foreground">{formatCompactCurrency(sector.value)}</span>
      </div>
      <div className="flex items-center gap-sm">
        <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
          <div className="h-full rounded-full transition-[width]" style={{ width: `${sector.percentage}%`, backgroundColor: sector.color }} />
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
        {isTotal ? formatCompactCurrency(value) : formatResearchPriceChange(value)}
      </span>
    </div>
  );
}

export default Portfolio;
