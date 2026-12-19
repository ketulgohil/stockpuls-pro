import { useEffect, useState, type ReactNode } from 'react';
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { changeControl, exportUrl, loadExperiment, type ExperimentData } from '@/api/experiment';

const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const money = (n?: number | null) => n == null ? '—' : currency.format(n);
const pct = (n?: number | null) => n == null ? '—' : `${Number(n.toFixed(3))}%`;
const clock = (at?: string | null) => at ? new Date(at).toLocaleTimeString('en-GB', { timeZone: 'Asia/Kolkata' }) : '—';
const field = 'rounded-md border border-border bg-background px-3 py-2 text-sm max-w-full';
const button = `${field} hover:bg-muted disabled:opacity-50`;
const panel = 'card-base p-4 space-y-3 min-w-0';
const readable = (key: string) => key.replaceAll('_', ' ');

function Stats({ items }: { items: Record<string, ReactNode> }) {
  return <dl className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-5">
    {Object.entries(items).map(([label, value]) => <div key={label}>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-semibold mt-1">{value ?? '—'}</dd>
    </div>)}
  </dl>;
}

function Table({ headings, rows }: { headings: string[]; rows: ReactNode[][] }) {
  if (!rows.length) return <p className="text-muted-foreground">No records.</p>;
  return <div className="overflow-x-auto"><table className="w-full text-left whitespace-nowrap text-xs">
    <thead><tr>{headings.map(h => <th className="py-2 pr-4 text-muted-foreground" key={h}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((row, i) => <tr className="border-t border-border" key={i}>
      {row.map((v, j) => <td className="py-3 pr-4" key={headings[j]}>{v ?? '—'}</td>)}
    </tr>)}</tbody>
  </table></div>;
}

function Journal({ session }: Pick<ExperimentData, 'session'>) {
  const [kind, setKind] = useState('entered');
  const [symbol, setSymbol] = useState('');
  const [limit, setLimit] = useState(20);
  const matches = session.decisions.filter(d => (!kind || d.kind === kind) && d.symbol.includes(symbol.toUpperCase()));
  return <section className={panel}>
    <h3 className="font-semibold">Why this trade?</h3>
    <div className="flex flex-wrap gap-2 items-center">
      <select aria-label="Decision type" className={field} value={kind} onChange={e => setKind(e.target.value)}>
        <option value="">All decisions</option><option value="entered">Entry orders</option>
        <option value="exit">Exits</option><option value="near_miss">Near misses / skipped</option>
        <option value="rejected_signal">Rejected signals</option>
      </select>
      <input className={field} aria-label="Journal symbol" placeholder="Find symbol" value={symbol} onChange={e => setSymbol(e.target.value)} />
      <span>{matches.length} decisions</span>
    </div>
    {matches.slice(0, limit).map(d => {
      const fill = session.fills.filter(f => f.decision_id === d.decision_id).at(-1);
      const s = d.sizing;
      return <details key={d.decision_id} className="border-t border-border pt-2">
        <summary className="cursor-pointer py-1">{clock(d.at)} · <strong>{d.symbol}</strong> · {readable(d.reason)}</summary>
        <div className="space-y-3 bg-muted/30 rounded-md p-3 text-xs">
          <p>{d.bar_end && `Candle ${clock(d.bar_start)}–${clock(d.bar_end)} IST · `}{d.decision_id}
            {fill && ` · First fill ${Date.parse(fill.filled_at) - Date.parse(d.at)} ms after decision`}</p>
          {s.budget != null && <p>{s.quantity} shares × {money(s.risk_per_share)} stop distance, including costs and slippage: {money(s.estimated_cost)} of {money(s.budget)} risk budget</p>}
          <Stats items={Object.fromEntries(Object.entries(d.indicators).map(([k,v]) => [readable(k), v]))} />
          <ul className="grid sm:grid-cols-2 gap-1">{Object.entries(d.checks).map(([k,v]) =>
            <li key={k}>{v ? 'Pass' : 'Fail'} · {readable(k)}</li>)}</ul>
        </div>
      </details>;
    })}
    {matches.length > limit && <button className={button} onClick={() => setLimit(limit + 20)}>More decisions</button>}
  </section>;
}

function Performance({ performance, apply }: Pick<ExperimentData, 'performance'> & { apply: (query: string) => void }) {
  const m = performance.metrics;
  return <section className={panel}>
    <h3 className="font-semibold">Performance · closed trades</h3>
    <form className="flex flex-wrap gap-2 items-end" onSubmit={e => {
      e.preventDefault();
      const params = new URLSearchParams();
      new FormData(e.currentTarget).forEach((value, key) => { if (value) params.set(key, String(value)); });
      apply(params.toString());
    }} onReset={() => apply('')}>
      {['from_date', 'to_date', 'symbol', 'sector', 'strategy_version'].map(k =>
        <label key={k} className="grid text-xs gap-1 capitalize">{readable(k)}
          <input className={`${field} w-36`} type={k.endsWith('date') ? 'date' : 'text'} name={k} />
        </label>)}
      <select className={field} aria-label="Entry time IST" name="time_of_day">
        <option value="">All hours</option><option value="morning">Before noon</option><option value="afternoon">From noon</option>
      </select>
      <button className={button}>Apply</button><button className={button} type="reset">Reset</button>
    </form>
    <Stats items={{ Trades: m.closed_trades, 'Net P&L': money(m.net_pnl), 'Gross P&L': money(m.gross_pnl),
      'Win rate': pct(m.win_rate), 'Profit factor': m.profit_factor, 'Average win': money(m.avg_win),
      'Average loss': money(m.avg_loss), Expectancy: money(m.expectancy), Turnover: money(m.turnover),
      Fees: money(m.fees), Slippage: money(m.slippage_cost) }} />
    <h4 className="font-medium">Account equity · date range only</h4>
    {performance.equity_curve.length > 0 && <ResponsiveContainer width="100%" height={185}>
      <AreaChart data={performance.equity_curve}>
        <XAxis dataKey="at" tickFormatter={v => `${v.slice(5,10)} ${clock(v).slice(0,5)}`} minTickGap={48} fontSize={11} />
        <YAxis domain={['auto', 'auto']} width={85} fontSize={11} tickFormatter={v => `₹${Math.round(v).toLocaleString('en-IN')}`} />
        <Tooltip formatter={value => money(Number(value))} contentStyle={{ color: 'black' }} />
        <Area type="linear" dataKey="equity" stroke="var(--color-chart-info)" fill="var(--color-chart-info)" fillOpacity={0.12} isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>}
    <Stats items={{ 'Max drawdown': pct(m.max_drawdown_pct), 'Average exposure': pct(m.exposure_pct),
      'NIFTY 50 intraday return': performance.benchmark?.nifty50_return_pct == null ? 'Unavailable' : pct(performance.benchmark.nifty50_return_pct) }} />
  </section>;
}

function Controls({ controls, refresh }: Pick<ExperimentData, 'controls'> & { refresh: () => void }) {
  const [operator, setOperator] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const { paused_entries: paused, flatten_locked: locked } = controls.controls;
  async function submit(flatten: boolean) {
    if (busy || !operator.trim() || !reason.trim()) return;
    if (flatten && !locked && !window.confirm('Request closure of all experiment holdings and lock entries?')) return;
    setBusy(true);
    try {
      await changeControl(flatten, flatten ? !locked : !paused, operator.trim(), reason.trim());
      setMessage('Change saved. The worker applies controls on its next cycle.');
      setReason('');
      refresh();
    } catch (error) {
      setMessage(`Could not confirm change. Check the audit history. ${String(error)}`);
    } finally {
      setBusy(false);
    }
  }
  return <section className={panel}>
    <h3 className="font-semibold">Experiment controls</h3>
    <p>Pausing keeps exits active. Flattening requires fresh quotes to close holdings.</p>
    <div className="flex flex-wrap gap-3">
      <label className="grid gap-1">Operator<input className={field} value={operator} maxLength={120} onChange={e => setOperator(e.target.value)} /></label>
      <label className="grid gap-1 grow">Reason<input className={field} value={reason} maxLength={500} onChange={e => setReason(e.target.value)} /></label>
    </div>
    <fieldset disabled={busy || !operator.trim() || !reason.trim()} className="flex flex-wrap gap-2">
      <button className={button} onClick={() => submit(false)}>{paused ? 'Resume entries' : 'Pause entries'}</button>
      <button className={`${button} text-destructive`} onClick={() => submit(true)}>{locked ? 'Clear lock' : 'Flatten and lock'}</button>
    </fieldset>
    <p role="status">{message}</p>
    {controls.history.map(h => <p key={h.id}>{h.at.slice(0,10)} {clock(h.at)} · {h.operator} · {readable(h.control)} {h.value ? 'on' : 'off'} · {h.reason}</p>)}
  </section>;
}

export function Experiment() {
  const [data, setData] = useState<ExperimentData>();
  const [filters, setFilters] = useState('');
  const [update, setUpdate] = useState(0);
  const [error, setError] = useState('');
  const refresh = () => setUpdate(v => v + 1);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function load() {
      try {
        const result = await loadExperiment(filters, controller.signal);
        if (!controller.signal.aborted) { setData(result); setError(''); }
      } catch (err) {
        if (!controller.signal.aborted) setError(`Experiment data unavailable. ${String(err)}`);
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(load, 15000);
      }
    }
    void load();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [filters, update]);
  if (error) return <p role="alert">{error} <button className={button} onClick={refresh}>Retry</button></p>;
  if (!data) return <p role="status">Loading experiment…</p>;
  const { status: s, portfolio, session, review } = data;
  return <div className="space-y-4 text-sm tabular-nums pb-6">
    <section className={panel}>
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-semibold text-base">PAPER · {s.strategy_version}</h2>
        <strong className="text-primary">{s.mode === 'validation' ? 'Data validation · trading disabled' : s.mode === 'replay' ? 'REPLAY · synthetic data' : 'Forward paper'}</strong>
        <span role="status">{s.live.label}</span>
        <button className={`${button} ml-auto`} onClick={refresh}>Refresh</button>
      </div>
      <p className="text-muted-foreground">{s.live.reason}</p>
      <Stats items={{ Equity: money(s.metrics.equity), Cash: money(s.metrics.cash), 'Session P&L': money(s.metrics.daily_pnl),
        Drawdown: pct(s.metrics.drawdown_pct), 'Open holdings': portfolio.positions.length,
        'Heartbeat IST': clock(s.worker.last_heartbeat_at), 'Quote age': s.quote_age_seconds == null ? '—' : `${s.quote_age_seconds}s`,
        'Fresh symbols': `${s.symbols_covered} / ${s.symbols_expected}`, 'Last scan IST': clock(s.last_scan_at), 'Next scan IST': clock(s.next_scan_at) }} />
      {s.mode === 'validation' && <details>
        <summary className="cursor-pointer">Fresh depth by five-minute interval · {Object.keys(s.depth_coverage).length} / 75 intervals recorded</summary>
        <Table headings={['Start IST', 'Symbols with depth', 'Expected']}
          rows={Object.entries(s.depth_coverage).map(([at, count]) => [at, count, s.symbols_expected])} />
      </details>}
    </section>
    {review && <section className={panel}>
      <h3 className="font-semibold">{review.mode === 'validation' ? 'Data validation' : 'Forward trial'} · session review</h3>
      <Stats items={{
        'Sessions reviewed': `${review.sessions} / ${review.required_sessions}`,
        'All checks passed': review.clean_sessions,
        'Needs review': review.sessions - review.clean_sessions,
        ...(review.required_trades ? { 'Closed trades': `${review.closed_trades} / ${review.required_trades}` } : {}),
      }} />
      {review.recent.length ? <Table headings={['Date', 'Depth observations', 'Symbol scans', 'Longest heartbeat gap', 'Issues']}
        rows={review.recent.map(d => [d.date, `${d.depth} / 3750`, `${d.scans} / 3300`, `${d.longest_gap_seconds}s`,
          d.issues.map(readable).join(', ') || 'None'])} /> :
        <p className="text-muted-foreground">The first report appears after market close and reconciliation.</p>}
      {review.mode === 'validation' && <p>Review data gaps and verify fees against contract notes before starting a separate forward trial.</p>}
    </section>}
    {portfolio.initialized && <>
      <section className={panel}>
        <div className="flex flex-wrap justify-between gap-2">
          <h3 className="font-semibold">Buys and sells · {s.session.date} IST</h3>
          <div className="flex gap-3">{['trades', 'decisions', 'equity'].map(k =>
            <a key={k} className="text-primary underline capitalize" href={exportUrl(k)}>{k} CSV</a>)}</div>
        </div>
        <Table headings={['Time','Symbol','Side','Qty','Price','Value','Fees','Trigger','Net P&L','Position']}
          rows={session.fills.map(f => [clock(f.filled_at), f.symbol, f.side, f.quantity, money(f.price), money(f.value), money(f.fees),
            f.detail.exit_reason ? `${f.detail.exit_reason} ${money(f.detail.trigger_price)}` : 'Breakout',
            f.side === 'SELL' ? money(f.detail.realized_pnl) : '—', f.position_id])} />
        <h4>Pending orders · {session.pending_orders.length}</h4>
        {session.pending_orders.map(o => <p key={o.order_id}>{o.symbol} {o.side} · {o.filled_quantity}/{o.quantity} filled · {o.reason}</p>)}
        <h4>Holdings · {portfolio.positions.length}</h4>
        {!!portfolio.positions.length && <Table headings={['Symbol','Qty','Entry','Bid','Age','Stop','Target','Risk','Unrealized net','Held']}
          rows={portfolio.positions.map(p => [p.symbol, p.quantity, money(p.entry_price), money(p.last_price),
            `${p.last_price_age_seconds}s ${p.last_price_age_seconds > 5 ? 'stale' : ''}`, money(p.stop), money(p.target),
            money(p.current_risk), money(p.unrealized_pnl_net), `${Math.floor(p.time_held_seconds / 60)} min`])} />}
      </section>
      <Journal session={session} />
      <Performance performance={data.performance} apply={setFilters} />
      {s.mode !== 'validation' && <Controls controls={data.controls} refresh={refresh} />}
    </>}
    <section className={panel}><h3 className="font-semibold">Recent alerts · IST</h3>
      {s.alerts.length ? s.alerts.map((a,i) => <p key={i}>{a.at.slice(0,10)} {clock(a.at)} · {a.severity} · {a.detail}</p>) : 'No alerts.'}
    </section>
  </div>;
}
