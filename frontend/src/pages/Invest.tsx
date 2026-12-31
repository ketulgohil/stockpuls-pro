import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpRight, RefreshCw, Wallet } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api, ApiError, setSessionToken } from '@/api/client';
import { notifyAuthTokenChanged } from '@/components/layout/GlobalApiKeyButton';
import { livePortfolioOptions, useLivePortfolio } from '@/api/livePortfolio';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ResearchTableRegion } from '@/features/research/researchTable';
import { summarizeWealth, wealthActivity, wealthDividendsOptions, wealthSalesOptions } from '@/features/research/wealth';
import { formatStockSymbol } from '@/lib/stockSymbol';
import '@/features/research/research.css';
import '@/features/research/wealth.css';

type View = 'overview' | 'activity' | 'planning';
const VIEWS: { value: View; label: string }[] = [
  { value: 'overview', label: 'Overview' },
  { value: 'activity', label: 'Activity' },
  { value: 'planning', label: 'Planning' },
];

const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 });
const number = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 6 });
const quoteTime = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' });
const dateFormat = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeZone: 'UTC' });
const amount = (value: number | null) => value == null || !Number.isFinite(value) ? '—' : rupees.format(value);
const tone = (value: number | null) => value == null ? undefined : value < 0 ? 'text-bearish' : value > 0 ? 'text-bullish' : undefined;
const unauthorized = (error: unknown) => error instanceof ApiError && error.status === 401;

export function Invest() {
  const [view, setView] = useState<View>('overview');
  const [key, setKey] = useState('');
  const client = useQueryClient();
  const portfolio = useLivePortfolio(view !== 'planning');
  const needsKey = unauthorized(portfolio.error);
  const holdings = needsKey ? [] : portfolio.data?.holdings ?? [];
  const summary = summarizeWealth(holdings);
  const sales = useQuery({ ...wealthSalesOptions, enabled: view === 'activity' && !needsKey && Boolean(portfolio.data) });
  const dividends = useQuery({ ...wealthDividendsOptions, enabled: view === 'activity' && !needsKey && Boolean(portfolio.data) });
  const activityUnauthorized = unauthorized(sales.error) || unauthorized(dividends.error);
  const showConnect = view !== 'planning' && (needsKey || (view === 'activity' && activityUnauthorized));
  const activity = activityUnauthorized ? [] : wealthActivity(sales.data?.trades ?? [], dividends.data?.dividends ?? []);
  const connect = useMutation({
    mutationFn: (token: string) => api.get<NonNullable<typeof portfolio.data>>('/portfolio/live-pnl', {
      skipAuth: true, headers: { Authorization: `Bearer ${token}` },
    }),
    onSuccess: (data, token) => {
      localStorage.setItem('auth_token', token);
      setSessionToken(token);
      notifyAuthTokenChanged();
      setKey('');
      client.setQueryData(livePortfolioOptions.queryKey, data);
      void client.invalidateQueries({ queryKey: ['wealth'] });
    },
  });
  const refreshing = portfolio.isFetching || (view === 'activity' && (sales.isFetching || dividends.isFetching));
  const partial = summary.pricedCount < holdings.length;
  const refresh = () => {
    void portfolio.refetch();
    if (view === 'activity' && !showConnect && portfolio.data) {
      void sales.refetch();
      void dividends.refetch();
    }
  };

  return (
    <div className="wealth-workspace research-workspace">
      <header className="wealth-header">
        <div className="wealth-title">
          <span className="wealth-icon"><Wallet size={21} aria-hidden="true" /></span>
          <div><h1>Wealth &amp; Invest</h1><p>Your saved StockPulse portfolio and recorded investment activity</p></div>
        </div>
        <div className="wealth-actions">
          <Link className="wealth-link" to="/portfolio">Manage holdings <ArrowUpRight size={15} aria-hidden="true" /></Link>
          {view !== 'planning' && <Button variant="outline" size="sm" disabled={refreshing || showConnect} onClick={refresh}>
            <RefreshCw size={14} aria-hidden="true" className={refreshing ? 'motion-safe:animate-spin' : undefined} /> Refresh
          </Button>}
        </div>
      </header>

      <nav className="wealth-views" aria-label="Wealth views">
        {VIEWS.map(item => <Button key={item.value} size="sm" variant={view === item.value ? 'primary' : 'ghost'}
          aria-current={item.value === view ? 'page' : undefined} onClick={() => setView(item.value)}>{item.label}</Button>)}
      </nav>

      {showConnect ? <section className="wealth-card wealth-content">
        <h2>Connect your portfolio</h2>
        <p>Enter your StockPulse API key to load saved holdings and activity.</p>
        <form className="wealth-key-form" onSubmit={event => {
          event.preventDefault();
          if (key.trim()) connect.mutate(key.trim());
        }}>
          <Input label="StockPulse API key" type="password" autoComplete="off" value={key}
            onChange={event => setKey(event.target.value)} required />
          <Button type="submit" disabled={!key.trim() || connect.isPending}>Connect</Button>
        </form>
        {connect.isError && <p role="alert">Could not connect to the portfolio with this key.</p>}
      </section> : view !== 'planning' && portfolio.isPending ? <p className="wealth-empty" role="status">Loading portfolio…</p>
        : view !== 'planning' && portfolio.isError && !portfolio.data ? <p className="wealth-empty" role="alert">Could not load your portfolio. Use Refresh to try again.</p>
        : null}

      {!showConnect && view === 'overview' && portfolio.data && <>
        {portfolio.isError && <p role="status" className="text-sm text-warning">Could not refresh. Showing the last loaded holdings and quotes.</p>}
        {!holdings.length ? <section className="wealth-empty">
          <p role="status">Your StockPulse portfolio has no saved holdings.</p>
          <Link className="wealth-link" to="/portfolio">Add a holding <ArrowUpRight size={15} aria-hidden="true" /></Link>
        </section> : <>
          <dl className="wealth-metrics">
            <div className="wealth-card"><dt>Cost basis</dt><dd>{amount(summary.invested)}</dd><span>All saved holdings</span></div>
            <div className="wealth-card"><dt>{partial ? 'Priced holdings value' : 'Holdings value'}</dt>
              <dd>{amount(summary.pricedCount ? summary.value : null)}</dd><span>{summary.pricedCount} of {holdings.length} holdings priced</span></div>
            <div className="wealth-card"><dt>Unrealized P&amp;L</dt>
              <dd className={tone(summary.pricedCount ? summary.pnl : null)}>{amount(summary.pricedCount ? summary.pnl : null)}</dd>
              <span>{summary.returnPct === null ? 'Quotes unavailable' : `${summary.returnPct.toFixed(2)}% on priced holdings`}</span></div>
          </dl>
          {partial && <p className="text-sm text-warning" role="status">Some quotes are unavailable. Value, P&amp;L, and allocation only include priced holdings.</p>}
          <section className="wealth-card">
            <header className="wealth-section-heading"><h2>Holdings</h2><p>Latest available trade prices from Upstox.</p></header>
            <ResearchTableRegion label="Saved holdings">
              <table className="wealth-table">
                <thead><tr>{['Holding', 'Quantity', 'Cost basis', 'Last price', 'Market value', 'Unrealized P&L', 'Last trade (IST)'].map(label =>
                  <th scope="col" key={label}>{label}</th>)}</tr></thead>
                <tbody>{holdings.map(holding => {
                  const time = Date.parse(holding.tradeTimestamp ?? '');
                  return <tr key={holding.symbol}>
                    <th scope="row">{formatStockSymbol(holding.symbol)}</th>
                    <td>{number.format(holding.quantity)}</td><td>{amount(holding.invested)}</td>
                    <td>{amount(holding.currentPrice)}</td><td>{amount(holding.currentValue)}</td>
                    <td className={tone(holding.pnl)}>{amount(holding.pnl)}</td>
                    <td>{Number.isFinite(time) ? <time dateTime={holding.tradeTimestamp ?? undefined}>{quoteTime.format(time)}</time> : '—'}</td>
                  </tr>;
                })}</tbody>
              </table>
            </ResearchTableRegion>
          </section>
          <section className="wealth-card wealth-content">
            <h2>Sector allocation</h2>
            {summary.value <= 0 ? <p>Allocation is unavailable until holdings have quotes.</p>
              : <ul className="wealth-allocation">{summary.sectors.map(([sector, value]) => <li key={sector}>
                <span>{sector}</span>
                <strong>{amount(value)} · {(100 * value / summary.value).toFixed(1)}%</strong>
                <progress aria-label={sector + ' allocation'} value={value} max={summary.value} />
              </li>)}</ul>}
          </section>
        </>}
      </>}

      {!showConnect && view === 'activity' && portfolio.data && <section className="wealth-card">
        <header className="wealth-section-heading"><h2>Recorded activity</h2><p>Sales and dividends saved in the portfolio ledger.</p></header>
        {(sales.isPending || dividends.isPending) && <p className="wealth-content" role="status">Loading activity…</p>}
        {(sales.isError || dividends.isError) && <p className="wealth-content text-warning" role="status">
          Could not refresh {sales.isError && dividends.isError ? 'sales or dividends' : sales.isError ? 'sales' : 'dividends'}. Available records are shown below.
        </p>}
        {activity.length > 0 ? <ResearchTableRegion label="Recorded sales and dividends">
          <table className="wealth-table">
            <thead><tr>{['Date', 'Type', 'Symbol', 'Quantity', 'Proceeds / dividend', 'Realized P&L', 'Note'].map(label =>
              <th scope="col" key={label}>{label}</th>)}</tr></thead>
            <tbody>{activity.map((item, index) => {
              const time = Date.parse(item.date ?? '');
              return <tr key={`${item.symbol}-${item.date}-${item.kind}-${index}`}>
                <td>{Number.isFinite(time) ? <time dateTime={item.date}>{dateFormat.format(time)}</time> : '—'}</td>
                <td>{item.kind}</td><th scope="row">{formatStockSymbol(item.symbol)}</th>
                <td>{item.quantity === null ? '—' : number.format(item.quantity)}</td>
                <td>{amount(item.amount)}</td><td className={tone(item.pnl)}>{amount(item.pnl)}</td><td>{item.note || '—'}</td>
              </tr>;
            })}</tbody>
          </table>
        </ResearchTableRegion> : sales.isSuccess && dividends.isSuccess && <p className="wealth-content" role="status">No recorded sales or dividends yet.</p>}
      </section>}

      {view === 'planning' && <div className="wealth-planning">
        <section className="wealth-card wealth-content"><h2>Goals and SIPs</h2>
          <p>Personal goals and SIP contributions aren’t recorded in this portfolio.</p>
          <Link className="wealth-link" to="/mutual-funds">Browse mutual funds <ArrowUpRight size={15} aria-hidden="true" /></Link>
        </section>
        <section className="wealth-card wealth-content"><h2>Portfolio value history</h2>
          <p>Daily account snapshots aren’t available. Recorded sales and dividends are in Activity.</p>
          <Button variant="outline" size="sm" onClick={() => setView('activity')}>View activity</Button>
        </section>
      </div>}
    </div>
  );
}

export default Invest;
