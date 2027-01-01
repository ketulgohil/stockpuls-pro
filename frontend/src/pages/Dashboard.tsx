import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ArrowUpRight, BarChart3, Bell, BellRing, Bookmark, Check, Layers3, LayoutGrid, Pause, Plus, RotateCcw, Search, Wallet, Zap } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { api, ApiError } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { LivePrice } from '@/components/ui/LivePrice';
import { useLivePortfolio } from '@/api/livePortfolio';
import { sentinelQueries } from '@/api/sentinel';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { Input } from '@/components/ui/input';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import { SentinelTime } from '@/features/feeds/SentinelTime';
import { formatResearchPriceChange } from '@/features/research/format';
import { summarizeWealth } from '@/features/research/wealth';
import {
  formatTrialTime,
  isPaperExecutionSuspendedMessage,
  PAPER_TRIAL_STATUS,
  paperAutoTrialOptions,
  reconcileAndResumeAutoTrial,
  sellAutoTrialPosition,
  TRIAL_KEY,
} from '@/features/trading/paperAutoTrial';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { usePositionsStore } from '@/stores/paper-trading/usePositionsStore';
import { useTradesStore } from '@/stores/paper-trading/useTradesStore';
import { cn } from '@/components/ui/cn';
import '@/features/dashboard/dashboard.css';

const AUTO_URL = '/paper-trading/auto-trade';
const isUnauthorized = (error: unknown) => error instanceof ApiError && error.status === 401;
const pnlColor = (value?: number | null) => value == null || value === 0 ? undefined : value > 0 ? 'text-bullish' : 'text-bearish';
const pnl = (value?: number | null) => formatResearchPriceChange(value ?? undefined);

function SectionLink({ to, children }: { to: string; children: React.ReactNode }) {
  return <Link to={to} className="dash-link">{children}<ArrowUpRight size={14} aria-hidden="true" /></Link>;
}

function PaperAutoSection() {
  const queryClient = useQueryClient();
  const trial = useQuery({
    ...paperAutoTrialOptions,
    refetchInterval: query => isUnauthorized(query.state.error) ? false : 15000,
  });
  const needsKey = isUnauthorized(trial.error);
  const data = needsKey ? undefined : trial.data;
  const positions = data?.positions.filter(position => position.status === 'OPEN') ?? [];
  const quotes = useLiveQuotes(positions.map(position => position.symbol), true);
  const livePositions = positions.map(position => {
    const mark = quotes.data?.[position.symbol.toUpperCase()]?.price ?? position.current_price;
    const unrealizedPnl = Number.isFinite(mark) ? (mark - position.entry_price) * position.quantity : position.unrealized_pnl;
    return { ...position, mark, unrealizedPnl };
  });
  const [pendingSell, setPendingSell] = useState<(typeof livePositions)[number] | null>(null);
  const [sellFeedback, setSellFeedback] = useState<{ error: boolean; message: string } | null>(null);

  const isSuspended =
    data?.status === 'persistence_suspended'
    || data?.execution_suspended === true
    || isPaperExecutionSuspendedMessage(sellFeedback?.message);

  const resumeMutation = useMutation({
    mutationFn: () => reconcileAndResumeAutoTrial(),
    onSuccess: (account) => {
      if (account) {
        queryClient.setQueryData(TRIAL_KEY, account);
      }
      void queryClient.invalidateQueries({ queryKey: TRIAL_KEY });
      setSellFeedback({
        error: false,
        message: 'Paper execution reconciled and resumed. You can now sell positions.',
      });
    },
    onError: (error) => {
      const detail = error instanceof ApiError && error.details && typeof error.details === 'object' && 'detail' in error.details && typeof error.details.detail === 'string'
        ? error.details.detail
        : 'Could not reconcile and resume paper execution. Check operator API key.';
      setSellFeedback({ error: true, message: detail });
    },
  });

  const sellMutation = useMutation({
    mutationFn: (position: (typeof livePositions)[number]) => sellAutoTrialPosition({
      symbol: position.symbol,
      quantity: position.quantity,
      price: position.mark,
      tag: 'Manual dashboard exit',
    }),
    onSuccess: (result, position) => {
      if (result.account) {
        queryClient.setQueryData(TRIAL_KEY, result.account);
      }
      void queryClient.invalidateQueries({ queryKey: TRIAL_KEY });
      setSellFeedback({
        error: false,
        message: `Sold ${position.quantity} ${formatStockSymbol(position.symbol)} at ${formatQuotePrice(position.mark)}.`,
      });
    },
    onError: (error) => {
      const detail = error instanceof ApiError && error.details && typeof error.details === 'object' && 'detail' in error.details && typeof error.details.detail === 'string'
        ? error.details.detail
        : 'Could not sell paper position. Please retry.';
      setSellFeedback({ error: true, message: detail });
    },
  });

  const confirmSell = () => {
    if (!pendingSell) return;
    const target = pendingSell;
    setPendingSell(null);
    if (!Number.isFinite(target.mark) || target.mark <= 0) {
      setSellFeedback({ error: true, message: `Live price unavailable for ${formatStockSymbol(target.symbol)}. Retry before selling.` });
      return;
    }
    setSellFeedback(null);
    sellMutation.mutate(target);
  };

  const openPnl = livePositions.length > 0
    ? livePositions.reduce((sum, position) => sum + (Number.isFinite(position.unrealizedPnl) ? position.unrealizedPnl : 0), 0)
    : data?.unrealized_pnl;
  const equity = data && openPnl !== undefined && data.unrealized_pnl !== undefined
    ? data.total_portfolio_value + (openPnl - data.unrealized_pnl)
    : data?.total_portfolio_value;
  const closed = data?.positions.filter(position => position.status === 'CLOSED').length ?? 0;
  const paperModes = data?.strategies?.filter(strategy => strategy.mode === 'live').length;
  const mode = !data?.enabled ? 'Entries paused' : paperModes === 0 ? 'Shadow scanning' : 'Entries enabled';
  const lastScan = data?.last_scan && Number.isFinite(Date.parse(data.last_scan)) ? data.last_scan : null;

  return <section className="dash-panel dash-paper" aria-labelledby="dash-paper-title">
    <header className="dash-panel-header">
      <div className="dash-heading">
        <span className="dash-icon"><Zap size={18} aria-hidden="true" /></span>
        <div>
          <h2 id="dash-paper-title">Paper Auto Trade</h2>
          <p>{data ? PAPER_TRIAL_STATUS[data.status] ?? data.status.replaceAll('_', ' ') : 'Server-side paper account'}</p>
        </div>
      </div>
      <div className="dash-header-actions">
        {data && <Badge variant={data.enabled && paperModes !== 0 ? 'success' : 'default'} dot size="sm">{mode}</Badge>}
        <Button variant="outline" size="sm" asChild><Link to={AUTO_URL}>Open Auto Trade <ArrowRight size={14} aria-hidden="true" /></Link></Button>
      </div>
    </header>
    {trial.isPending && <p className="dash-message" role="status">Loading paper account…</p>}
    {needsKey ? <p className="dash-message" role="status">Connect your StockPulse API key in Auto Trade to see the paper account.</p>
      : trial.isError && <p className="dash-message text-warning" role="status">
        {data ? 'Refresh failed. Showing the last loaded paper account.' : 'Paper account unavailable.'}
      </p>}
    {isSuspended && (
      <div className="dash-message flex flex-wrap items-center justify-between gap-2 border-t border-border bg-warning/10" role="alert">
        <span className="text-warning">
          Paper execution is suspended. Reconcile &amp; resume to enable manual sells.
        </span>
        <Button
          variant="outline"
          size="sm"
          disabled={resumeMutation.isPending}
          onClick={() => resumeMutation.mutate()}
        >
          {resumeMutation.isPending ? 'Resuming…' : 'Reconcile & Resume'}
        </Button>
      </div>
    )}
    {sellFeedback && <p className={cn('dash-message', sellFeedback.error ? 'text-destructive' : 'text-bullish')} role={sellFeedback.error ? 'alert' : 'status'}>
      {sellFeedback.message}
    </p>}
    {data && <>
      <dl className="dash-paper-metrics">
        <div><dt>Paper equity</dt><dd><LivePrice value={equity} /></dd><span>{formatQuotePrice(data.cash)} available cash</span></div>
        <div><dt>Realized gross P&amp;L</dt><dd className={pnlColor(data.realized_pnl)}>{pnl(data.realized_pnl)}</dd><span>{closed} closed {closed === 1 ? 'trade' : 'trades'}</span></div>
        <div><dt>Open gross P&amp;L</dt><dd className={pnlColor(openPnl)}><LivePrice value={openPnl} format={v => pnl(v ?? 0)} /></dd><span>{positions.length} open {positions.length === 1 ? 'position' : 'positions'}</span></div>
        <div><dt>Last scan</dt><dd className="dash-scan-time">{lastScan ? <time dateTime={lastScan}>{formatTrialTime(lastScan)} IST</time> : '—'}</dd><span>{paperModes === undefined ? 'Strategy modes unavailable' : `${paperModes} of ${data.strategies?.length} in paper execution`}</span></div>
      </dl>
      <div className="dash-paper-detail">
        <section aria-labelledby="dash-open-positions">
          <div className="dash-section-heading"><h3 id="dash-open-positions">Open positions</h3></div>
          {positions.length ? <>
            <div className="dash-table-region dash-positions-desktop" tabIndex={0} role="region" aria-label="Open paper positions">
              <table className="dash-table">
                <thead><tr>{['Symbol', 'Qty', 'Entry', 'Last mark', 'Gross P&L', 'Action'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
                <tbody>{livePositions.map(position => <tr key={position.id}>
                  <th scope="row"><Link to={`/chart?symbol=${encodeURIComponent(position.symbol)}`}>{formatStockSymbol(position.symbol)}</Link></th>
                  <td>{position.quantity}</td><td>{formatQuotePrice(position.entry_price)}</td>
                  <td><LivePrice value={position.mark} /></td><td className={pnlColor(position.unrealizedPnl)}><LivePrice value={position.unrealizedPnl} format={v => pnl(v ?? 0)} /></td>
                  <td>
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-7 px-2.5 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
                      disabled={sellMutation.isPending || !Number.isFinite(position.mark) || position.mark <= 0}
                      onClick={() => { setSellFeedback(null); setPendingSell(position); }}
                      aria-label={`Sell ${formatStockSymbol(position.symbol)} paper position`}
                    >
                      Sell
                    </Button>
                  </td>
                </tr>)}</tbody>
              </table>
            </div>
            <ul className="dash-events dash-positions-mobile" aria-label="Open paper positions">
              {livePositions.map(position => <li key={position.id}>
                <div>
                  <Link to={`/chart?symbol=${encodeURIComponent(position.symbol)}`}>{formatStockSymbol(position.symbol)}</Link>
                  <p>{position.quantity} qty · {formatQuotePrice(position.entry_price)} → <LivePrice value={position.mark} /></p>
                </div>
                <div className="dash-mobile-actions">
                  <div className="dash-event-value">
                    <strong className={pnlColor(position.unrealizedPnl)}>
                      <LivePrice value={position.unrealizedPnl} format={v => pnl(v ?? 0)} />
                    </strong>
                    <span>Gross P&amp;L</span>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 px-2.5 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
                    disabled={sellMutation.isPending || !Number.isFinite(position.mark) || position.mark <= 0}
                    onClick={() => { setSellFeedback(null); setPendingSell(position); }}
                    aria-label={`Sell ${formatStockSymbol(position.symbol)} paper position`}
                  >
                    Sell
                  </Button>
                </div>
              </li>)}
            </ul>
          </> : <p className="dash-empty">No open paper positions.</p>}
        </section>
      </div>
    </>}
    <ConfirmDialog
      open={pendingSell !== null}
      title={pendingSell ? `Sell ${formatStockSymbol(pendingSell.symbol)} paper position?` : 'Sell paper position?'}
      description={
        pendingSell
          ? `This will manually close ${pendingSell.quantity} shares at ${formatQuotePrice(pendingSell.mark)} (est. gross P&L ${pnl(pendingSell.unrealizedPnl)}).`
          : undefined
      }
      confirmLabel="Sell paper position"
      destructive
      onConfirm={confirmSell}
      onCancel={() => setPendingSell(null)}
    />
  </section>;
}

function MarketMoversSection() {
  interface Mover { symbol: string; price: number; changePercent: number }
  const movers = useQuery({
    queryKey: ['dashboard-market-movers'],
    queryFn: ({ signal }) => api.get<{ gainers: Mover[]; losers: Mover[] }>(
      '/market/top-movers', { params: { limit: 4 }, signal }
    ),
    refetchInterval: 60000,
    retry: false,
  });
  const groups = [
    { label: 'Gainers', rows: movers.data?.gainers ?? [] },
    { label: 'Losers', rows: movers.data?.losers ?? [] },
  ];
  return <section className="dash-panel" aria-labelledby="dash-movers-title">
    <header className="dash-panel-header">
      <div className="dash-heading"><span className="dash-icon"><BarChart3 size={17} aria-hidden="true" /></span>
        <div><h2 id="dash-movers-title">Market movers</h2><p>Tracked stocks · Upstox snapshot</p></div>
      </div>
      <SectionLink to="/market">Market Pulse</SectionLink>
    </header>
    {movers.isPending && <p className="dash-message" role="status">Loading market movers…</p>}
    {movers.isError && <p className="dash-message text-warning" role="status">
      {movers.data ? 'Refresh failed. Showing the last loaded movers.' : 'Market movers unavailable.'}
    </p>}
    {movers.data && <div className="dash-movers">{groups.map(group => <section key={group.label} aria-label={group.label}>
      <div className="dash-section-heading"><h3>{group.label}</h3></div>
      {group.rows.length ? <ul className="dash-events">{group.rows.map(row => <li key={row.symbol}>
        <div><Link to={`/chart?symbol=${encodeURIComponent(row.symbol)}`}>{formatStockSymbol(row.symbol)}</Link><p>{formatQuotePrice(row.price)}</p></div>
        <strong className={pnlColor(row.changePercent)}>{formatQuoteChange(row.changePercent)}</strong>
      </li>)}</ul> : <p className="dash-empty">No {group.label.toLowerCase()} reported.</p>}
    </section>)}</div>}
  </section>;
}

function InvestmentSnapshot() {
  const portfolio = useLivePortfolio();
  const needsKey = isUnauthorized(portfolio.error);
  const holdings = needsKey ? undefined : portfolio.data?.holdings;
  const summary = holdings ? summarizeWealth(holdings) : null;
  const totalDayPnl = useMemo(() => {
    if (!holdings?.length) return null;
    if (portfolio.data?.summary?.totalDayPnl != null && Number.isFinite(portfolio.data.summary.totalDayPnl)) {
      return portfolio.data.summary.totalDayPnl;
    }
    let sum = 0;
    let hasAny = false;
    for (const h of holdings) {
      if (h.dayChange != null && Number.isFinite(h.dayChange)) {
        sum += h.dayChange;
        hasAny = true;
      }
    }
    return hasAny ? sum : null;
  }, [holdings, portfolio.data?.summary?.totalDayPnl]);
  const dayPnlPct = summary && totalDayPnl != null && summary.value - totalDayPnl > 0
    ? (totalDayPnl / (summary.value - totalDayPnl)) * 100
    : null;

  return <section className="dash-panel" aria-labelledby="dash-portfolio-title">
    <header className="dash-panel-header">
      <div className="dash-heading"><span className="dash-icon"><Wallet size={17} aria-hidden="true" /></span>
        <div><h2 id="dash-portfolio-title">Investment portfolio</h2><p>Saved holdings · live changes</p></div>
      </div>
      <SectionLink to="/portfolio">{needsKey ? 'Connect portfolio' : 'Portfolio'}</SectionLink>
    </header>
    {portfolio.isPending && <p className="dash-message" role="status">Loading holdings…</p>}
    {portfolio.isError && <p className="dash-message" role="status">{needsKey ? 'Connect your portfolio to see its balances.'
      : holdings ? 'Refresh failed. Showing the last loaded holdings.' : 'Portfolio data unavailable.'}</p>}
    {holdings && summary && (holdings.length ? <>
      <dl className="dash-paper-metrics">
        <div>
          <dt>Holdings value</dt>
          <dd>{summary.pricedCount ? <LivePrice value={summary.value} /> : '—'}</dd>
          <span>{formatQuotePrice(summary.invested)} invested</span>
        </div>
        <div>
          <dt>Day change</dt>
          <dd className={pnlColor(totalDayPnl)}>
            {totalDayPnl != null ? <LivePrice value={totalDayPnl} format={v => pnl(v ?? 0)} /> : '—'}
          </dd>
          <span>{dayPnlPct != null ? formatQuoteChange(dayPnlPct) : 'Today'}</span>
        </div>
        <div>
          <dt>Unrealized P&amp;L</dt>
          <dd className={pnlColor(summary.pricedCount ? summary.pnl : null)}>
            {summary.pricedCount ? <LivePrice value={summary.pnl} format={v => pnl(v ?? 0)} /> : '—'}
          </dd>
          <span>{summary.returnPct != null ? formatQuoteChange(summary.returnPct) : 'Overall return'}</span>
        </div>
        <div>
          <dt>Quote coverage</dt>
          <dd>{summary.pricedCount} / {holdings.length}</dd>
          <span>{holdings.length} {holdings.length === 1 ? 'holding' : 'holdings'}</span>
        </div>
      </dl>
      <div className="dash-paper-detail">
        <section aria-labelledby="dash-portfolio-holdings">
          <div className="dash-section-heading"><h3 id="dash-portfolio-holdings">Portfolio holdings</h3></div>
          <div className="dash-table-region dash-positions-desktop" tabIndex={0} role="region" aria-label="Portfolio holdings">
            <table className="dash-table">
              <thead><tr>{['Symbol', 'Qty', 'Avg buy', 'Last price', 'Day chg', 'P&L'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
              <tbody>{holdings.map(holding => <tr key={holding.symbol}>
                <th scope="row"><Link to={`/chart?symbol=${encodeURIComponent(holding.symbol)}`}>{formatStockSymbol(holding.symbol)}</Link></th>
                <td>{holding.quantity}</td>
                <td>{formatQuotePrice(holding.buyPrice)}</td>
                <td>{holding.currentPrice != null ? <LivePrice value={holding.currentPrice} /> : '—'}</td>
                <td className={pnlColor(holding.dayChange)}>
                  {holding.dayChange != null ? <>
                    <LivePrice value={holding.dayChange} format={v => pnl(v ?? 0)} />
                    {holding.dayChangePercent != null && <span className="dash-subvalue">{formatQuoteChange(holding.dayChangePercent)}</span>}
                  </> : '—'}
                </td>
                <td className={pnlColor(holding.pnl)}>
                  {holding.pnl != null ? <>
                    <LivePrice value={holding.pnl} format={v => pnl(v ?? 0)} />
                    {holding.pnlPercent != null && <span className="dash-subvalue">{formatQuoteChange(holding.pnlPercent)}</span>}
                  </> : '—'}
                </td>
              </tr>)}</tbody>
            </table>
          </div>
          <ul className="dash-events dash-positions-mobile" aria-label="Portfolio holdings">
            {holdings.map(holding => <li key={holding.symbol}>
              <div>
                <Link to={`/chart?symbol=${encodeURIComponent(holding.symbol)}`}>{formatStockSymbol(holding.symbol)}</Link>
                <p>{holding.quantity} qty · {formatQuotePrice(holding.buyPrice)} → {holding.currentPrice != null ? <LivePrice value={holding.currentPrice} /> : '—'}</p>
              </div>
              <div className="dash-event-value">
                <strong className={pnlColor(holding.pnl)}>
                  {holding.pnl != null ? <LivePrice value={holding.pnl} format={v => pnl(v ?? 0)} /> : '—'}
                </strong>
                <span className={pnlColor(holding.dayChange)}>
                  Day {holding.dayChange != null ? `${pnl(holding.dayChange)}${holding.dayChangePercent != null ? ` (${formatQuoteChange(holding.dayChangePercent)})` : ''}` : '—'}
                </span>
              </div>
            </li>)}
          </ul>
        </section>
      </div>
    </> : <p className="dash-message">No holdings saved yet.</p>)}
  </section>;
}

function BrowserPaperSnapshot() {
  const openCount = usePositionsStore(state => state.positions.length);
  const trades = useTradesStore(state => state.trades);
  const realized = trades.reduce((sum, trade) => sum + trade.pnl, 0);
  return <section className="dash-panel" aria-labelledby="dash-simulator-title">
    <header className="dash-panel-header">
      <div className="dash-heading"><span className="dash-icon"><Layers3 size={17} aria-hidden="true" /></span>
        <div><h2 id="dash-simulator-title">Paper simulator</h2><p>Trades saved in this browser</p></div>
      </div>
      <SectionLink to="/paper-trading/positions">Open simulator</SectionLink>
    </header>
    <dl className="dash-small-metrics">
      <div><dt>Open positions</dt><dd>{openCount}</dd></div>
      <div><dt>Closed trades</dt><dd>{trades.length}</dd></div>
      <div><dt>Realized gross P&amp;L</dt><dd className={pnlColor(realized)}>{pnl(realized)}</dd></div>
    </dl>
  </section>;
}

function SentinelFeedSection() {
  const feed = useQuery(sentinelQueries.feed());
  const alerts = feed.data?.alerts.slice(0, 3) ?? [];
  return <section className="dash-panel" aria-labelledby="dash-sentinel-title">
    <header className="dash-panel-header">
      <div className="dash-heading"><span className="dash-icon"><Bell size={17} aria-hidden="true" /></span>
        <div><h2 id="dash-sentinel-title">Sentinel alerts</h2><p>Latest recorded alerts</p></div>
      </div>
      <SectionLink to="/sentinel">Sentinel Desk</SectionLink>
    </header>
    {feed.isError && <p className="dash-message text-warning" role="status">
      {alerts.length ? 'Refresh failed. Showing previously retrieved alerts.' : 'Sentinel alerts unavailable.'}
    </p>}
    {feed.isPending && <p className="dash-message" role="status">Loading Sentinel alerts…</p>}
    {feed.data && !alerts.length && <p className="dash-message">No Sentinel alerts recorded.</p>}
    {alerts.length > 0 && <ul className="dash-alerts">{alerts.map(alert => <li key={alert.id}>
      <Link to={`/sentinel?investigation=${encodeURIComponent(alert.id)}`}>
        <div><Badge variant={alert.severity === 'INFO' ? 'info' : 'warning'} size="sm">{alert.severity}</Badge>
          <span><SentinelTime value={alert.created_at} /></span></div>
        <strong>{alert.title}</strong>
      </Link>
    </li>)}</ul>}
  </section>;
}

interface DashboardAlertRule {
  id: string;
  symbol: string;
  type: string;
  price?: number | null;
  paused?: boolean;
  rung?: boolean;
  label?: string;
}

interface ChartWatchlistGroup {
  id: string;
  name: string;
  symbols: string[];
}

interface MarketBreadthData {
  session_date: string | null;
  as_of: string | null;
  covered: number;
  total: number;
  advances: number | null;
  declines: number | null;
  unchanged: number | null;
}

interface MarketPulseData {
  mood?: string;
  label?: string;
  color?: string;
  avgChange?: number;
}

function QuickLauncherSection() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [symbol, setSymbol] = useState('');
  const [showAlertForm, setShowAlertForm] = useState(false);
  const [alertType, setAlertType] = useState<'above' | 'below'>('above');
  const [alertPrice, setAlertPrice] = useState('');
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const clean = symbol.trim().toUpperCase();

  const createAlert = useMutation({
    mutationFn: (payload: { symbol: string; type: 'above' | 'below'; price: number }) =>
      api.post('/alerts/rules', { ...payload, session_only: true, telegram_delivery: true }),
    onSuccess: (_d, vars) => {
      void queryClient.invalidateQueries({ queryKey: ['dashboard-alert-rules'] });
      void queryClient.invalidateQueries({ queryKey: ['chart-alert-rules'] });
      setFeedback({ ok: true, text: `Alert set: ${formatStockSymbol(vars.symbol)} ${vars.type} ₹${vars.price}` });
      setAlertPrice('');
      setShowAlertForm(false);
    },
    onError: () => {
      setFeedback({ ok: false, text: 'Could not create alert. Check API key or price.' });
    },
  });

  const handleAlertSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const price = Number(alertPrice);
    if (!clean || !Number.isFinite(price) || price <= 0) {
      setFeedback({ ok: false, text: 'Enter a symbol and valid positive price.' });
      return;
    }
    setFeedback(null);
    createAlert.mutate({ symbol: clean, type: alertType, price });
  };

  return (
    <section className="dash-panel dash-launcher" aria-label="Quick launcher">
      <div className="dash-launcher-row">
        <div className="relative flex-1 min-w-[160px]">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
          <Input
            value={symbol}
            onChange={e => { setSymbol(e.target.value.toUpperCase()); setFeedback(null); }}
            placeholder="Quick symbol (e.g., KRISHANA, TITAN)…"
            className="h-9 pl-8 text-sm font-mono uppercase"
            aria-label="Quick symbol launcher"
          />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="sm"
            variant="primary"
            disabled={!clean}
            onClick={() => navigate(`/chart?symbol=${encodeURIComponent(clean)}`)}
          >
            <ArrowUpRight className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
            Chart
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!clean}
            onClick={() => navigate(`/paper-trading/orders?symbol=${encodeURIComponent(clean)}`)}
          >
            <Zap className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
            Paper Order
          </Button>
          <Button
            size="sm"
            variant={showAlertForm ? 'primary' : 'outline'}
            disabled={!clean}
            onClick={() => { setShowAlertForm(v => !v); setFeedback(null); }}
          >
            <Plus className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
            Alert
          </Button>
        </div>
      </div>
      {showAlertForm && clean && (
        <form onSubmit={handleAlertSubmit} noValidate className="dash-launcher-alert">
          <span className="font-mono text-xs font-semibold text-foreground">{formatStockSymbol(clean)}</span>
          <select
            value={alertType}
            onChange={e => setAlertType(e.target.value === 'below' ? 'below' : 'above')}
            className="h-8 rounded-md border border-border bg-background px-2 text-xs text-foreground"
            aria-label="Alert condition"
          >
            <option value="above">Above</option>
            <option value="below">Below</option>
          </select>
          <Input
            type="number"
            step="any"
            min="0.01"
            inputMode="decimal"
            value={alertPrice}
            onChange={e => setAlertPrice(e.target.value)}
            placeholder="Price ₹"
            className="h-8 w-28 text-xs font-mono"
            autoFocus
            required
          />
          <Button type="submit" size="sm" className="h-8 text-xs" disabled={createAlert.isPending}>
            {createAlert.isPending ? 'Saving…' : 'Set Alert'}
          </Button>
          <Button type="button" size="sm" variant="ghost" className="h-8 text-xs" onClick={() => setShowAlertForm(false)}>
            Cancel
          </Button>
        </form>
      )}
      {feedback && (
        <p role={feedback.ok ? 'status' : 'alert'} className={cn('px-4 pb-2.5 text-xs', feedback.ok ? 'text-bullish' : 'text-destructive')}>
          {feedback.text}
        </p>
      )}
    </section>
  );
}

function ActiveAlertsSection() {
  const queryClient = useQueryClient();
  const rulesQuery = useQuery({
    queryKey: ['dashboard-alert-rules'],
    queryFn: ({ signal }) => api.get<{ rules: DashboardAlertRule[] }>('/alerts/rules', { signal }),
    refetchInterval: 30000,
    retry: false,
  });
  const needsKey = isUnauthorized(rulesQuery.error);
  const armed = useMemo(
    () => (rulesQuery.data?.rules ?? []).filter(
      r => !r.paused && !r.rung && (r.type === 'above' || r.type === 'below' || r.type === 'target' || r.type === 'stop') && r.price != null && r.price > 0,
    ),
    [rulesQuery.data],
  );
  const symbols = useMemo(() => Array.from(new Set(armed.map(r => r.symbol))), [armed]);
  const quotes = useLiveQuotes(symbols);

  const pauseAlert = useMutation({
    mutationFn: (id: string) => api.patch(`/alerts/rules/${encodeURIComponent(id)}`, { paused: true }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['dashboard-alert-rules'] });
      void queryClient.invalidateQueries({ queryKey: ['chart-alert-rules'] });
    },
  });

  const ranked = useMemo(() => {
    return armed
      .map(rule => {
        const quote = quotes.data?.[rule.symbol.toUpperCase()];
        const price = quote?.price;
        const threshold = rule.price as number;
        const distancePct = price && price > 0 ? Math.abs((threshold - price) / price) * 100 : null;
        return { rule, price, threshold, distancePct };
      })
      .sort((a, b) => (a.distancePct ?? Infinity) - (b.distancePct ?? Infinity))
      .slice(0, 6);
  }, [armed, quotes.data]);

  return (
    <section className="dash-panel" aria-labelledby="dash-alerts-title">
      <header className="dash-panel-header">
        <div className="dash-heading">
          <span className="dash-icon"><BellRing size={17} aria-hidden="true" /></span>
          <div>
            <h2 id="dash-alerts-title">Active alerts</h2>
            <p>{armed.length} armed · sorted nearest to trigger</p>
          </div>
        </div>
        <SectionLink to="/chart">Manage in Chart</SectionLink>
      </header>
      {needsKey ? (
        <p className="dash-message">Connect your StockPulse API key to see active alerts.</p>
      ) : rulesQuery.isPending ? (
        <p className="dash-message" role="status">Loading active alerts…</p>
      ) : rulesQuery.isError ? (
        <p className="dash-message text-warning" role="status">Alerts unavailable.</p>
      ) : !ranked.length ? (
        <p className="dash-empty">No armed price alerts right now.</p>
      ) : (
        <ul className="dash-events border-t border-border">
          {ranked.map(({ rule, price, threshold, distancePct }) => {
            const isClose = distancePct !== null && distancePct <= 1.0;
            const isAbove = rule.type === 'above' || rule.type === 'target';
            return (
              <li key={rule.id} className="items-center">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <Link to={`/chart?symbol=${encodeURIComponent(rule.symbol)}`}>{formatStockSymbol(rule.symbol)}</Link>
                    <Badge variant={isClose ? 'warning' : 'default'} size="sm">
                      {isAbove ? '>' : '<'} {formatQuotePrice(threshold)}
                    </Badge>
                  </div>
                  <p className="font-mono tabular-nums">
                    Now {price != null ? formatQuotePrice(price) : '—'}
                    {distancePct !== null && ` · ${distancePct.toFixed(2)}% away`}
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 shrink-0 text-muted-foreground hover:text-foreground"
                  disabled={pauseAlert.isPending}
                  onClick={() => pauseAlert.mutate(rule.id)}
                  title="Pause alert"
                  aria-label={`Pause alert for ${formatStockSymbol(rule.symbol)}`}
                >
                  <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function WatchlistGroupMoversSection() {
  const [selectedGroup, setSelectedGroup] = useState<string>('all');
  const wsQuery = useQuery({
    queryKey: ['chart-workspace-watchlists'],
    queryFn: ({ signal }) => api.get<{ workspace: { groups?: ChartWatchlistGroup[] } | null }>('/chart/workspace', { signal }),
    staleTime: 30_000,
    retry: false,
  });
  const needsKey = isUnauthorized(wsQuery.error);
  const groups = useMemo<ChartWatchlistGroup[]>(
    () => (Array.isArray(wsQuery.data?.workspace?.groups) ? wsQuery.data!.workspace!.groups! : []),
    [wsQuery.data],
  );
  const symbols = useMemo(() => {
    const active = selectedGroup === 'all' ? groups : groups.filter(g => g.id === selectedGroup);
    return Array.from(new Set(active.flatMap(g => g.symbols ?? [])));
  }, [groups, selectedGroup]);
  const quotes = useLiveQuotes(symbols);

  const ranked = useMemo(() => {
    return symbols
      .map(sym => {
        const q = quotes.data?.[sym.toUpperCase()];
        return q ? { symbol: sym, price: q.price, changePercent: q.changePercent } : null;
      })
      .filter((x): x is { symbol: string; price: number; changePercent: number } => x !== null && Number.isFinite(x.changePercent))
      .sort((a, b) => b.changePercent - a.changePercent);
  }, [symbols, quotes.data]);

  const gainers = ranked.filter(r => r.changePercent > 0).slice(0, 4);
  const losers = ranked.filter(r => r.changePercent < 0).slice(-4).reverse();

  return (
    <section className="dash-panel" aria-labelledby="dash-group-movers-title">
      <header className="dash-panel-header">
        <div className="dash-heading">
          <span className="dash-icon"><Bookmark size={17} aria-hidden="true" /></span>
          <div>
            <h2 id="dash-group-movers-title">Watchlist movers</h2>
            <p>Top moves from your Live Chart groups</p>
          </div>
        </div>
        <SectionLink to="/watchlist">Watchlists</SectionLink>
      </header>
      {needsKey ? (
        <p className="dash-message">Connect your StockPulse API key to see watchlist movers.</p>
      ) : wsQuery.isPending ? (
        <p className="dash-message" role="status">Loading watchlist groups…</p>
      ) : groups.length === 0 ? (
        <p className="dash-empty">No Live Chart watchlist groups yet.</p>
      ) : (
        <>
          <div className="dash-pill-row" role="tablist" aria-label="Filter watchlist group">
            <button
              type="button"
              role="tab"
              aria-selected={selectedGroup === 'all'}
              className={cn('dash-pill', selectedGroup === 'all' && 'dash-pill-active')}
              onClick={() => setSelectedGroup('all')}
            >
              All groups
            </button>
            {groups.map(g => (
              <button
                key={g.id}
                type="button"
                role="tab"
                aria-selected={selectedGroup === g.id}
                className={cn('dash-pill', selectedGroup === g.id && 'dash-pill-active')}
                onClick={() => setSelectedGroup(g.id)}
              >
                {g.name}
              </button>
            ))}
          </div>
          <div className="dash-movers">
            <section aria-label="Watchlist gainers">
              <div className="dash-section-heading"><h3>Gainers</h3></div>
              {gainers.length ? (
                <ul className="dash-events">
                  {gainers.map(row => (
                    <li key={row.symbol}>
                      <div>
                        <Link to={`/chart?symbol=${encodeURIComponent(row.symbol)}`}>{formatStockSymbol(row.symbol)}</Link>
                        <p>{formatQuotePrice(row.price)}</p>
                      </div>
                      <strong className="text-bullish">{formatQuoteChange(row.changePercent)}</strong>
                    </li>
                  ))}
                </ul>
              ) : <p className="dash-empty">No gainers right now.</p>}
            </section>
            <section aria-label="Watchlist losers">
              <div className="dash-section-heading"><h3>Losers</h3></div>
              {losers.length ? (
                <ul className="dash-events">
                  {losers.map(row => (
                    <li key={row.symbol}>
                      <div>
                        <Link to={`/chart?symbol=${encodeURIComponent(row.symbol)}`}>{formatStockSymbol(row.symbol)}</Link>
                        <p>{formatQuotePrice(row.price)}</p>
                      </div>
                      <strong className="text-bearish">{formatQuoteChange(row.changePercent)}</strong>
                    </li>
                  ))}
                </ul>
              ) : <p className="dash-empty">No losers right now.</p>}
            </section>
          </div>
        </>
      )}
    </section>
  );
}

function MarketBreadthSection() {
  const breadth = useQuery({
    queryKey: ['dashboard-market-breadth'],
    queryFn: ({ signal }) => api.get<MarketBreadthData>('/market/breadth', { signal }),
    refetchInterval: 60000,
    retry: false,
  });
  const pulse = useQuery({
    queryKey: ['dashboard-market-pulse'],
    queryFn: ({ signal }) => api.get<MarketPulseData>('/market/pulse', { signal }),
    refetchInterval: 60000,
    retry: false,
  });

  const adv = breadth.data?.advances ?? 0;
  const dec = breadth.data?.declines ?? 0;
  const unc = breadth.data?.unchanged ?? 0;
  const total = adv + dec + unc;
  const advPct = total > 0 ? (adv / total) * 100 : 0;
  const decPct = total > 0 ? (dec / total) * 100 : 0;
  const ratio = dec > 0 ? (adv / dec).toFixed(2) : adv > 0 ? '∞' : '—';
  const moodLabel = pulse.data?.label ?? pulse.data?.mood ?? null;
  const avgChange = pulse.data?.avgChange;

  return (
    <section className="dash-panel" aria-labelledby="dash-breadth-title">
      <header className="dash-panel-header">
        <div className="dash-heading">
          <span className="dash-icon"><Activity size={17} aria-hidden="true" /></span>
          <div>
            <h2 id="dash-breadth-title">Market breadth &amp; regime</h2>
            <p>{breadth.data?.session_date ? `Session ${breadth.data.session_date} · ${breadth.data.covered} NSE stocks` : 'Advance / decline snapshot'}</p>
          </div>
        </div>
        {moodLabel && (
          <Badge variant={avgChange != null ? (avgChange > 0 ? 'success' : avgChange < 0 ? 'destructive' : 'default') : 'default'} size="sm" dot>
            {moodLabel}
          </Badge>
        )}
      </header>
      {breadth.isPending ? (
        <p className="dash-message" role="status">Loading market breadth…</p>
      ) : breadth.isError || !total ? (
        <p className="dash-message text-warning" role="status">Market breadth unavailable right now.</p>
      ) : (
        <div className="border-t border-border p-4 space-y-3">
          <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-muted" role="img" aria-label={`Advances ${adv}, Declines ${dec}, Unchanged ${unc}`}>
            <div className="bg-bullish transition-all" style={{ width: `${advPct}%` }} />
            <div className="bg-bearish transition-all" style={{ width: `${decPct}%` }} />
          </div>
          <dl className="grid grid-cols-4 gap-2 text-xs font-mono tabular-nums">
            <div>
              <dt className="font-sans text-[11px] text-muted-foreground">Advances</dt>
              <dd className="text-sm font-semibold text-bullish">{adv}</dd>
            </div>
            <div>
              <dt className="font-sans text-[11px] text-muted-foreground">Declines</dt>
              <dd className="text-sm font-semibold text-bearish">{dec}</dd>
            </div>
            <div>
              <dt className="font-sans text-[11px] text-muted-foreground">A/D Ratio</dt>
              <dd className="text-sm font-semibold text-foreground">{ratio}</dd>
            </div>
            <div className="text-right">
              <dt className="font-sans text-[11px] text-muted-foreground">Avg Move</dt>
              <dd className={cn('text-sm font-semibold', pnlColor(avgChange))}>
                {avgChange != null ? `${avgChange >= 0 ? '+' : ''}${avgChange.toFixed(2)}%` : '—'}
              </dd>
            </div>
          </dl>
        </div>
      )}
    </section>
  );
}

type TopWidgetId = 'paper-auto' | 'portfolio';
type ColumnWidgetId = 'watchlist-movers' | 'market-movers' | 'active-alerts' | 'market-breadth' | 'paper-simulator' | 'sentinel-alerts';

interface DashboardLayout {
  topPair: [TopWidgetId, TopWidgetId];
  left: ColumnWidgetId[];
  right: ColumnWidgetId[];
}

const LAYOUT_STORAGE_KEY = 'stockpulse.dashboard.layout.v1';

const DEFAULT_LAYOUT: DashboardLayout = {
  topPair: ['paper-auto', 'portfolio'],
  left: ['watchlist-movers', 'market-movers'],
  right: ['active-alerts', 'market-breadth', 'paper-simulator', 'sentinel-alerts'],
};

const WIDGET_LABELS: Record<TopWidgetId | ColumnWidgetId, string> = {
  'paper-auto': 'Paper Auto Trade',
  portfolio: 'Investment portfolio',
  'watchlist-movers': 'Watchlist movers',
  'market-movers': 'Market movers',
  'active-alerts': 'Active alerts',
  'market-breadth': 'Market breadth',
  'paper-simulator': 'Paper simulator',
  'sentinel-alerts': 'Sentinel alerts',
};

const ALL_COLUMN_WIDGETS: ColumnWidgetId[] = [
  'watchlist-movers',
  'market-movers',
  'active-alerts',
  'market-breadth',
  'paper-simulator',
  'sentinel-alerts',
];

function loadDashboardLayout(): DashboardLayout {
  try {
    const raw = window.localStorage.getItem(LAYOUT_STORAGE_KEY);
    if (!raw) return DEFAULT_LAYOUT;
    const parsed = JSON.parse(raw) as Partial<DashboardLayout>;
    const topPair: [TopWidgetId, TopWidgetId] =
      Array.isArray(parsed.topPair)
      && parsed.topPair.length === 2
      && parsed.topPair.includes('paper-auto')
      && parsed.topPair.includes('portfolio')
        ? [parsed.topPair[0] as TopWidgetId, parsed.topPair[1] as TopWidgetId]
        : DEFAULT_LAYOUT.topPair;

    const validSet = new Set<ColumnWidgetId>(ALL_COLUMN_WIDGETS);
    const seen = new Set<ColumnWidgetId>();
    const cleanList = (arr: unknown): ColumnWidgetId[] => {
      if (!Array.isArray(arr)) return [];
      const out: ColumnWidgetId[] = [];
      for (const item of arr) {
        if (typeof item === 'string' && validSet.has(item as ColumnWidgetId) && !seen.has(item as ColumnWidgetId)) {
          seen.add(item as ColumnWidgetId);
          out.push(item as ColumnWidgetId);
        }
      }
      return out;
    };

    const left = cleanList(parsed.left);
    const right = cleanList(parsed.right);
    for (const id of ALL_COLUMN_WIDGETS) {
      if (!seen.has(id)) {
        (DEFAULT_LAYOUT.left.includes(id) ? left : right).push(id);
      }
    }
    return { topPair, left, right };
  } catch {
    return DEFAULT_LAYOUT;
  }
}

function renderTopWidget(id: TopWidgetId) {
  if (id === 'paper-auto') {
    return <ErrorBoundary name="Paper Auto Trade" level="widget"><PaperAutoSection /></ErrorBoundary>;
  }
  return <ErrorBoundary name="Investment portfolio" level="widget"><InvestmentSnapshot /></ErrorBoundary>;
}

function renderColumnWidget(id: ColumnWidgetId) {
  switch (id) {
    case 'watchlist-movers':
      return <ErrorBoundary name="Watchlist movers" level="widget"><WatchlistGroupMoversSection /></ErrorBoundary>;
    case 'market-movers':
      return <ErrorBoundary name="Market movers" level="widget"><MarketMoversSection /></ErrorBoundary>;
    case 'active-alerts':
      return <ErrorBoundary name="Active alerts" level="widget"><ActiveAlertsSection /></ErrorBoundary>;
    case 'market-breadth':
      return <ErrorBoundary name="Market breadth" level="widget"><MarketBreadthSection /></ErrorBoundary>;
    case 'paper-simulator':
      return <ErrorBoundary name="Paper simulator" level="widget"><BrowserPaperSnapshot /></ErrorBoundary>;
    case 'sentinel-alerts':
      return <ErrorBoundary name="Sentinel alerts" level="widget"><SentinelFeedSection /></ErrorBoundary>;
  }
}

export function Dashboard() {
  const [layout, setLayout] = useState<DashboardLayout>(() => loadDashboardLayout());
  const [customizing, setCustomizing] = useState(false);

  const updateLayout = (next: DashboardLayout) => {
    setLayout(next);
    try {
      window.localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage quota or private-mode errors
    }
  };

  const swapTopPair = () => {
    updateLayout({ ...layout, topPair: [layout.topPair[1], layout.topPair[0]] });
  };

  const moveWidget = (col: 'left' | 'right', index: number, direction: 'up' | 'down' | 'other') => {
    const other: 'left' | 'right' = col === 'left' ? 'right' : 'left';
    const nextCol = [...layout[col]];
    const nextOther = [...layout[other]];
    if (direction === 'up' && index > 0) {
      [nextCol[index - 1], nextCol[index]] = [nextCol[index], nextCol[index - 1]];
    } else if (direction === 'down' && index < nextCol.length - 1) {
      [nextCol[index + 1], nextCol[index]] = [nextCol[index], nextCol[index + 1]];
    } else if (direction === 'other') {
      const [item] = nextCol.splice(index, 1);
      nextOther.unshift(item);
    } else {
      return;
    }
    updateLayout({ ...layout, [col]: nextCol, [other]: nextOther });
  };

  return <div className="dash-workspace">
    <header className="dash-hero">
      <div><h1>Trading Dashboard</h1><p>Paper activity, market movers, and your portfolio.</p></div>
      <nav aria-label="Dashboard shortcuts">
        <Button asChild size="sm"><Link to="/chart">Open chart <ArrowUpRight size={14} aria-hidden="true" /></Link></Button>
        <Button asChild variant="outline" size="sm"><Link to="/watchlist">Watchlist</Link></Button>
        <Button asChild variant="outline" size="sm"><Link to="/paper-trading/analytics">Analytics</Link></Button>
        {customizing && (
          <Button variant="ghost" size="sm" onClick={() => updateLayout(DEFAULT_LAYOUT)}>
            <RotateCcw size={14} className="mr-1" aria-hidden="true" />
            Reset
          </Button>
        )}
        <Button
          variant={customizing ? 'primary' : 'outline'}
          size="sm"
          onClick={() => setCustomizing(v => !v)}
          aria-pressed={customizing}
        >
          {customizing ? <Check size={14} className="mr-1" aria-hidden="true" /> : <LayoutGrid size={14} className="mr-1" aria-hidden="true" />}
          {customizing ? 'Done' : 'Arrange'}
        </Button>
      </nav>
    </header>
    <ErrorBoundary name="Quick launcher" level="widget"><QuickLauncherSection /></ErrorBoundary>
    <div className="dash-pair">
      {layout.topPair.map((id, index) => (
        <div key={id} className={cn('dash-widget-slot', customizing && 'dash-widget-slot-editing')}>
          {customizing && (
            <div className="dash-widget-controls" role="toolbar" aria-label={`Arrange ${WIDGET_LABELS[id]}`}>
              <span>{WIDGET_LABELS[id]}</span>
              <div>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2 text-xs"
                  onClick={swapTopPair}
                  aria-label={`Swap ${WIDGET_LABELS[id]} ${index === 0 ? 'right' : 'left'}`}
                >
                  {index === 0 ? <ArrowRight size={13} aria-hidden="true" /> : <ArrowLeft size={13} aria-hidden="true" />}
                  <span className="ml-1">Swap</span>
                </Button>
              </div>
            </div>
          )}
          {renderTopWidget(id)}
        </div>
      ))}
    </div>
    <div className="dash-columns">
      {(['left', 'right'] as const).map(col => (
        <div key={col} className="dash-stack">
          {layout[col].map((id, index) => (
            <div key={id} className={cn('dash-widget-slot', customizing && 'dash-widget-slot-editing')}>
              {customizing && (
                <div className="dash-widget-controls" role="toolbar" aria-label={`Arrange ${WIDGET_LABELS[id]}`}>
                  <span>{WIDGET_LABELS[id]}</span>
                  <div>
                    <Button
                      variant="outline"
                      size="icon"
                      className="h-7 w-7"
                      disabled={index === 0}
                      onClick={() => moveWidget(col, index, 'up')}
                      aria-label={`Move ${WIDGET_LABELS[id]} up`}
                    >
                      <ArrowUp size={13} aria-hidden="true" />
                    </Button>
                    <Button
                      variant="outline"
                      size="icon"
                      className="h-7 w-7"
                      disabled={index === layout[col].length - 1}
                      onClick={() => moveWidget(col, index, 'down')}
                      aria-label={`Move ${WIDGET_LABELS[id]} down`}
                    >
                      <ArrowDown size={13} aria-hidden="true" />
                    </Button>
                    <Button
                      variant="outline"
                      size="icon"
                      className="h-7 w-7"
                      onClick={() => moveWidget(col, index, 'other')}
                      aria-label={`Move ${WIDGET_LABELS[id]} to ${col === 'left' ? 'right' : 'left'} column`}
                    >
                      {col === 'left' ? <ArrowRight size={13} aria-hidden="true" /> : <ArrowLeft size={13} aria-hidden="true" />}
                    </Button>
                  </div>
                </div>
              )}
              {renderColumnWidget(id)}
            </div>
          ))}
        </div>
      ))}
    </div>
  </div>;
}

export default Dashboard;
