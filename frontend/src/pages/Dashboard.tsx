import { useQuery } from '@tanstack/react-query';
import { ArrowRight, ArrowUpRight, BarChart3, Bell, Layers3, Wallet, Zap } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api, ApiError } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { LivePrice } from '@/components/ui/LivePrice';
import { useLivePortfolio } from '@/api/livePortfolio';
import { sentinelQueries } from '@/api/sentinel';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import { SentinelTime } from '@/features/feeds/SentinelTime';
import { formatResearchPriceChange } from '@/features/research/format';
import { summarizeWealth } from '@/features/research/wealth';
import { formatTrialTime, PAPER_TRIAL_STATUS, paperAutoTrialOptions, paperTradeActivity } from '@/features/trading/paperAutoTrial';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { usePositionsStore } from '@/stores/paper-trading/usePositionsStore';
import { useTradesStore } from '@/stores/paper-trading/useTradesStore';
import '@/features/dashboard/dashboard.css';

const AUTO_URL = '/paper-trading/auto-trade';
const isUnauthorized = (error: unknown) => error instanceof ApiError && error.status === 401;
const pnlColor = (value?: number | null) => value == null || value === 0 ? undefined : value > 0 ? 'text-bullish' : 'text-bearish';
const pnl = (value?: number | null) => formatResearchPriceChange(value ?? undefined);

function SectionLink({ to, children }: { to: string; children: React.ReactNode }) {
  return <Link to={to} className="dash-link">{children}<ArrowUpRight size={14} aria-hidden="true" /></Link>;
}

function PaperAutoSection() {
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
  const openPnl = livePositions.length > 0
    ? livePositions.reduce((sum, position) => sum + (Number.isFinite(position.unrealizedPnl) ? position.unrealizedPnl : 0), 0)
    : data?.unrealized_pnl;
  const equity = data && openPnl !== undefined && data.unrealized_pnl !== undefined
    ? data.total_portfolio_value + (openPnl - data.unrealized_pnl)
    : data?.total_portfolio_value;
  const closed = data?.positions.filter(position => position.status === 'CLOSED').length ?? 0;
  const activity = paperTradeActivity(data).slice(0, 4);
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
                <thead><tr>{['Symbol', 'Qty', 'Entry', 'Last mark', 'Gross P&L'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
                <tbody>{livePositions.map(position => <tr key={position.id}>
                  <th scope="row"><Link to={`/chart?symbol=${encodeURIComponent(position.symbol)}`}>{formatStockSymbol(position.symbol)}</Link></th>
                  <td>{position.quantity}</td><td>{formatQuotePrice(position.entry_price)}</td>
                  <td><LivePrice value={position.mark} /></td><td className={pnlColor(position.unrealizedPnl)}><LivePrice value={position.unrealizedPnl} format={v => pnl(v ?? 0)} /></td>
                </tr>)}</tbody>
              </table>
            </div>
            <ul className="dash-events dash-positions-mobile" aria-label="Open paper positions">
              {livePositions.map(position => <li key={position.id}>
                <div>
                  <Link to={`/chart?symbol=${encodeURIComponent(position.symbol)}`}>{formatStockSymbol(position.symbol)}</Link>
                  <p>{position.quantity} qty · {formatQuotePrice(position.entry_price)} → <LivePrice value={position.mark} /></p>
                </div>
                <div className="dash-event-value">
                  <strong className={pnlColor(position.unrealizedPnl)}>
                    <LivePrice value={position.unrealizedPnl} format={v => pnl(v ?? 0)} />
                  </strong>
                  <span>Gross P&amp;L</span>
                </div>
              </li>)}
            </ul>
          </> : <p className="dash-empty">No open paper positions.</p>}
        </section>
        <section aria-labelledby="dash-paper-activity">
          <div className="dash-section-heading"><h3 id="dash-paper-activity">Recent fills and exits</h3></div>
          {activity.length ? <ul className="dash-events">{activity.map(event => <li key={event.id}>
            <div><strong>{formatStockSymbol(event.symbol)}</strong>
              <p>{event.reason ? event.reason.replaceAll('_', ' ').toLowerCase() : event.kind} · {event.quantity} shares
                {event.pnl !== undefined && event.price !== null && ` · Exit ${formatQuotePrice(event.price)}`}
              </p>
            </div>
            <div className="dash-event-value">
              <strong className={pnlColor(event.pnl)}>{event.pnl === undefined ? formatQuotePrice(event.price) : `${pnl(event.pnl)} P&L`}</strong>
              <time dateTime={event.time}>{formatTrialTime(event.time)} IST</time>
            </div>
          </li>)}</ul> : <p className="dash-empty">No fills or exits recorded yet.</p>}
        </section>
      </div>
    </>}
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
  return <section className="dash-panel" aria-labelledby="dash-portfolio-title">
    <header className="dash-panel-header">
      <div className="dash-heading"><span className="dash-icon"><Wallet size={17} aria-hidden="true" /></span>
        <div><h2 id="dash-portfolio-title">Investment portfolio</h2><p>Saved holdings</p></div>
      </div>
      <SectionLink to="/portfolio">{needsKey ? 'Connect portfolio' : 'Portfolio'}</SectionLink>
    </header>
    {portfolio.isPending && <p className="dash-message" role="status">Loading holdings…</p>}
    {portfolio.isError && <p className="dash-message" role="status">{needsKey ? 'Connect your portfolio to see its balances.'
      : holdings ? 'Refresh failed. Showing the last loaded holdings.' : 'Portfolio data unavailable.'}</p>}
    {holdings && summary && (holdings.length ? <dl className="dash-small-metrics">
      <div><dt>Priced holdings value</dt><dd>{summary.pricedCount ? formatQuotePrice(summary.value) : '—'}</dd></div>
      <div><dt>Unrealized P&amp;L</dt><dd className={pnlColor(summary.pricedCount ? summary.pnl : null)}>{summary.pricedCount ? pnl(summary.pnl) : '—'}</dd></div>
      <div><dt>Quote coverage</dt><dd>{summary.pricedCount} / {holdings.length}</dd></div>
    </dl> : <p className="dash-message">No holdings saved yet.</p>)}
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

export function Dashboard() {
  return <div className="dash-workspace">
    <header className="dash-hero">
      <div><h1>Trading Dashboard</h1><p>Paper activity, market movers, and your portfolio.</p></div>
      <nav aria-label="Dashboard shortcuts">
        <Button asChild size="sm"><Link to="/chart">Open chart <ArrowUpRight size={14} aria-hidden="true" /></Link></Button>
        <Button asChild variant="outline" size="sm"><Link to="/watchlist">Watchlist</Link></Button>
        <Button asChild variant="outline" size="sm"><Link to="/paper-trading/analytics">Analytics</Link></Button>
      </nav>
    </header>
    <ErrorBoundary name="Paper Auto Trade" level="widget"><PaperAutoSection /></ErrorBoundary>
    <div className="dash-columns">
      <div className="dash-stack">
        <ErrorBoundary name="Market movers" level="widget"><MarketMoversSection /></ErrorBoundary>
        <ErrorBoundary name="Investment portfolio" level="widget"><InvestmentSnapshot /></ErrorBoundary>
      </div>
      <div className="dash-stack">
        <ErrorBoundary name="Paper simulator" level="widget"><BrowserPaperSnapshot /></ErrorBoundary>
        <ErrorBoundary name="Sentinel alerts" level="widget"><SentinelFeedSection /></ErrorBoundary>
      </div>
    </div>
  </div>;
}

export default Dashboard;
