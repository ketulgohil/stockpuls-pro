import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { BarChart3, RefreshCw } from 'lucide-react';
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import { ApiError } from '@/api/client';
import { Button } from '@/components/ui/button';
import { ResearchTableRegion } from '@/features/research/researchTable';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { useTradesStore } from '@/stores/paper-trading/useTradesStore';
import { paperAutoTrialOptions } from '@/features/trading/paperAutoTrial';
import { autoPerformanceTrades, browserPerformanceTrades, performanceReport } from '@/features/trading/performance';
import '@/features/research/research.css';
import '@/features/research/analysis.css';

type Account = 'browser' | 'auto';
type View = 'overview' | 'daily' | 'drawdown' | 'symbols' | 'trades';
const VIEWS: { id: View; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'daily', label: 'Daily P&L' },
  { id: 'drawdown', label: 'Drawdown' },
  { id: 'symbols', label: 'By symbol' },
  { id: 'trades', label: 'Closed trades' },
];

const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 });
const compact = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 });
const dayLabel = new Intl.DateTimeFormat('en-IN', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const tradeTime = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' });
const number = new Intl.NumberFormat('en-IN');
const pnlTone = (value: number) => value > 0 ? 'text-bullish' : value < 0 ? 'text-bearish' : undefined;

type Report = ReturnType<typeof performanceReport>;

function PerformanceChart({ report, view }: { report: Report; view: 'overview' | 'daily' | 'drawdown' }) {
  const daily = view === 'daily';
  const drawdown = view === 'drawdown';
  const label = daily ? 'Daily gross P&L' : drawdown ? 'Drawdown from realized P&L peak' : 'Cumulative gross P&L';
  const color = drawdown ? 'var(--color-destructive)' : 'var(--color-primary)';
  const axes = [
    <CartesianGrid key="grid" stroke="var(--color-border)" vertical={false} />,
    <XAxis key="x" dataKey="day" interval="preserveStartEnd" minTickGap={24} tickFormatter={day => dayLabel.format(Date.parse(day))}
      tick={{ fill: 'var(--color-muted-foreground)', fontSize: 11 }} tickLine={false} />,
    <YAxis key="y" width={62} tickFormatter={value => compact.format(value)} tick={{ fill: 'var(--color-muted-foreground)', fontSize: 11 }}
      axisLine={false} tickLine={false} />,
    <ReferenceLine key="zero" y={0} stroke="var(--color-muted-foreground)" strokeOpacity={0.6} />,
    <Tooltip key="tooltip" formatter={(value: number) => [currency.format(value), label]} labelFormatter={day => dayLabel.format(Date.parse(day))}
      contentStyle={{ background: 'var(--color-card)', borderColor: 'var(--color-border)', borderRadius: 8, color: 'var(--color-foreground)' }}
      itemStyle={{ color: 'var(--color-foreground)' }} />,
  ];
  return (
    <section className="analysis-card" aria-label={label}>
      <header className="analysis-card-heading">
        <h2>{label}</h2>
        <p>{drawdown ? 'Measured at each trading day’s close from the start of the selected range.' : 'Grouped by exit date in IST.'}</p>
      </header>
      <div className="analysis-chart">
        <ResponsiveContainer width="100%" height="100%">
          {daily ? <BarChart data={report.sessions} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
            {axes}<Bar dataKey="daily" fill={color} maxBarSize={50} isAnimationActive={false} />
          </BarChart> : <AreaChart data={report.sessions} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
            {axes}<Area dataKey={drawdown ? 'drawdown' : 'cumulative'} stroke={color} strokeWidth={2}
              fill={color} fillOpacity={0.12} dot={report.sessions.length === 1} isAnimationActive={false} />
          </AreaChart>}
        </ResponsiveContainer>
      </div>
      <details className="analysis-chart-data">
        <summary>View chart data</summary>
        <ResearchTableRegion label={label + ' by day'}>
          <table className="analysis-table">
            <thead><tr><th scope="col">Date (IST)</th><th scope="col">{label}</th></tr></thead>
            <tbody>{report.sessions.map(row => <tr key={row.day}>
              <th scope="row">{row.day}</th><td>{currency.format(daily ? row.daily : drawdown ? row.drawdown : row.cumulative)}</td>
            </tr>)}</tbody>
          </table>
        </ResearchTableRegion>
      </details>
    </section>
  );
}

export function Analysis() {
  const [account, setAccount] = useState<Account>('browser');
  const [range, setRange] = useState(90);
  const [symbol, setSymbol] = useState('');
  const [view, setView] = useState<View>('overview');
  const localTrades = useTradesStore(state => state.trades);
  const trial = useQuery({ ...paperAutoTrialOptions, enabled: account === 'auto' });
  const trades = useMemo(() => account === 'browser' ? browserPerformanceTrades(localTrades) : autoPerformanceTrades(trial.data),
    [account, localTrades, trial.data]);
  const symbols = useMemo(() => [...new Set(trades.map(trade => trade.symbol))].sort(), [trades]);
  const selectedSymbol = symbols.includes(symbol) ? symbol : '';
  const report = useMemo(() => performanceReport(trades, range, selectedSymbol), [trades, range, selectedSymbol]);
  const needsKey = trial.error instanceof ApiError && trial.error.status === 401;
  const remote = account === 'auto';
  const remoteUnavailable = remote && (needsKey || (trial.isError && !trial.data));
  const ready = !remote || Boolean(trial.data && !remoteUnavailable);

  return (
    <div className="analysis-workspace research-workspace">
      <header className="analysis-header">
        <div className="analysis-title">
          <span className="analysis-icon"><BarChart3 size={21} aria-hidden="true" /></span>
          <div><h1>Deep Analytics</h1><p>Closed paper trades · Gross P&L before fees</p></div>
        </div>
        <div className="analysis-controls">
          <label><span id="analysis-account-label">Account</span>
            <select aria-labelledby="analysis-account-label" value={account} onChange={event => {
              setAccount(event.target.value === 'auto' ? 'auto' : 'browser');
              setSymbol('');
            }}>
              <option value="browser">This browser’s simulator</option>
              <option value="auto">Paper Auto Trade</option>
            </select>
          </label>
          <label><span id="analysis-date-label">Exit date</span>
            <select aria-labelledby="analysis-date-label" value={range} onChange={event => setRange(Number(event.target.value))}>
              <option value={30}>Last 30 days</option><option value={90}>Last 90 days</option>
              <option value={180}>Last 180 days</option><option value={365}>Last 365 days</option>
              <option value={730}>Last 730 days</option><option value={0}>All time</option>
            </select>
          </label>
          <label><span id="analysis-symbol-label">Symbol</span>
            <select aria-labelledby="analysis-symbol-label" value={selectedSymbol} onChange={event => setSymbol(event.target.value)} disabled={!ready || !symbols.length}>
              <option value="">All symbols</option>
              {symbols.map(value => <option key={value} value={value}>{formatStockSymbol(value)}</option>)}
            </select>
          </label>
          {remote && <Button size="sm" variant="outline" disabled={trial.isFetching} onClick={() => void trial.refetch()}>
            <RefreshCw size={14} aria-hidden="true" className={trial.isFetching ? 'motion-safe:animate-spin' : undefined} /> Refresh
          </Button>}
        </div>
      </header>

      {remote && trial.isPending && <p className="analysis-empty" role="status">Loading paper trade history…</p>}
      {remoteUnavailable && <div className="analysis-empty" role="alert">
        <p>{needsKey ? 'Connect Paper Auto Trade to view its closed trades.' : 'Could not load Paper Auto Trade history. Try Refresh.'}</p>
        {needsKey && <Link to="/paper-trading/auto-trade">Open Paper Auto Trade</Link>}
      </div>}
      {ready && <>
        {remote && trial.isError && <p className="text-sm text-warning" role="status">Could not refresh. Showing the last loaded trades.</p>}
        {!report.trades.length ? <div className="analysis-empty">
          <p role="status">{trades.length ? 'No closed trades match this date range and symbol.' : 'No closed trades recorded in this account yet.'}</p>
          {trades.length ? <Button variant="outline" size="sm" onClick={() => { setRange(0); setSymbol(''); }}>Show all trades</Button>
            : <Link to={remote ? '/paper-trading/auto-trade' : '/paper-trading/positions'}>Open {remote ? 'Paper Auto Trade' : 'paper positions'}</Link>}
        </div> : <>
          <dl className="analysis-metrics">
            {[
              ['Gross P&L', currency.format(report.total), pnlTone(report.total)],
              ['Closed trades', number.format(report.trades.length)],
              ['Win rate', `${report.winRate?.toFixed(1)}%`],
              ['Profit factor', report.profitFactor?.toFixed(2) ?? '—'],
              ['Max. daily drawdown', currency.format(report.maxDrawdown)],
              ['Average P&L', currency.format(report.average ?? 0)],
            ].map(([label, value, tone]) => <div key={label} className="analysis-card">
              <dt>{label}</dt><dd className={tone}>{value}</dd>
            </div>)}
          </dl>

          <nav className="analysis-views" aria-label="Performance views">
            {VIEWS.map(item => <Button key={item.id} variant={view === item.id ? 'primary' : 'ghost'} size="sm"
              aria-current={view === item.id ? 'page' : undefined} onClick={() => setView(item.id)}>{item.label}</Button>)}
          </nav>

          {view === 'overview' ? <div className="analysis-overview">
            <PerformanceChart report={report} view="overview" />
            <section className="analysis-card">
              <header className="analysis-card-heading"><h2>Trade outcomes</h2><p>Based on realized P&L per closed trade.</p></header>
              <dl className="analysis-outcomes">
                {([['Wins', report.wins, 'win'], ['Losses', report.losses, 'loss'], ['Breakeven', report.flat, 'flat']] as const)
                  .map(([label, value, tone]) => <div key={label}>
                    <dt>{label}</dt><dd>{value}</dd>
                    <progress className={tone} aria-label={label} value={value} max={report.trades.length} />
                  </div>)}
              </dl>
              {report.profitFactor === null && <p className="analysis-small-note">Profit factor requires at least one losing trade.</p>}
              <details className="analysis-chart-data">
                <summary>View return distribution</summary>
                <ResearchTableRegion label="Closed trade return distribution">
                  <table className="analysis-table">
                    <thead><tr><th scope="col">Return on entry value</th><th scope="col">Trades</th></tr></thead>
                    <tbody>{report.returnBands.map(band => <tr key={band.label}>
                      <th scope="row">{band.label}</th><td>{band.count}</td>
                    </tr>)}</tbody>
                  </table>
                </ResearchTableRegion>
              </details>
            </section>
          </div> : (view === 'daily' || view === 'drawdown') && <PerformanceChart report={report} view={view} />}

          {view === 'symbols' && <section className="analysis-card">
            <header className="analysis-card-heading"><h2>Performance by symbol</h2><p>Traded value is the sum of entry price × quantity for closed trades.</p></header>
            <ResearchTableRegion label="Performance by symbol">
              <table className="analysis-table">
                <thead><tr>{['Symbol', 'Closed trades', 'Traded value', 'Gross P&L'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
                <tbody>{report.symbols.map(row => <tr key={row.symbol}>
                  <th scope="row">{formatStockSymbol(row.symbol)}</th><td>{row.count}</td>
                  <td>{currency.format(row.tradedValue)}</td><td className={pnlTone(row.pnl)}>{currency.format(row.pnl)}</td>
                </tr>)}</tbody>
              </table>
            </ResearchTableRegion>
          </section>}

          {view === 'trades' && <section className="analysis-card">
            <header className="analysis-card-heading"><h2>Closed trades</h2></header>
            <ResearchTableRegion label="Closed trade history">
              <table className="analysis-table">
                <thead><tr>{['Symbol', 'Closed (IST)', 'Side', 'Quantity', 'Entry', 'Exit', 'Gross P&L', ...(remote ? ['Exit reason'] : [])].map(label =>
                  <th key={label} scope="col">{label}</th>)}</tr></thead>
                <tbody>{report.trades.map(trade => <tr key={trade.id}>
                  <th scope="row">{formatStockSymbol(trade.symbol)}</th><td>{tradeTime.format(trade.closedAt)}</td>
                  <td>{trade.side}</td><td>{number.format(trade.quantity)}</td>
                  <td>{currency.format(trade.entryPrice)}</td><td>{trade.exitPrice === null ? '—' : currency.format(trade.exitPrice)}</td>
                  <td className={pnlTone(trade.pnl)}>{currency.format(trade.pnl)}</td>
                  {remote && <td>{trade.detail || '—'}</td>}
                </tr>)}</tbody>
              </table>
            </ResearchTableRegion>
          </section>}
        </>}
      </>}
    </div>
  );
}

export default Analysis;
