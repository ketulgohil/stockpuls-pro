import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate, useParams } from 'react-router-dom';
import { Compass, RefreshCw } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { formatQuotePrice } from '@/api/liveQuotes';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { formatFeedTime } from '@/features/feeds/FeedEntry';
import '@/features/trading/trading.css';
import { formatStockSymbol } from '@/lib/stockSymbol';
import {
  paperAutoTrialOptions,
  summarizeTrialModes,
} from '@/features/trading/paperAutoTrial';
import { MarketRegimePanel } from '@/features/trading/MarketRegimePanel';
import { useAppStore } from '@/stores/useAppStore';

const STEPS = [
  ['step-1', 'Scanner'], ['step-2', 'Entry trigger'], ['step-3', 'Exit plan'],
  ['step-4', 'Position size'], ['step-5', 'Risk checks'], ['step-6', 'Order proposals'],
  ['step-7', 'Time Machine'], ['step-8', 'Institutional deals'],
  ['step-9', 'Company fundamentals'], ['step-10', 'Alert rules'],
] as const;
type Step = typeof STEPS[number][0];

interface DeskRow {
  key: string;
  cells: Array<string | number>;
  symbol?: string;
}

interface DeskPanel {
  columns: string[];
  rows: DeskRow[];
  context?: string;
  empty?: string;
}

interface EntryCheck {
  symbol: string;
  now: string;
  status: string;
  reason: string;
  date: string;
}

interface ExitPlan {
  symbol: string;
  date: string;
  entry: number;
  stop: number;
  target: number;
  net_reward_risk: number;
}

interface Proposal {
  id: string;
  symbol: string;
  quantity: number;
  limit_price: string;
  total_loss_at_stop: string;
  order_type: string;
  status: string;
}

const FIELD_CLASS = 'rounded border border-border bg-background px-3 py-2 text-sm';

const SETUPS: Record<string, string> = {
  breakout_20d: '20-session breakout',
  bull_flag: 'Bull flag',
  reclaim_ma20: 'MA20 reclaim',
  oversold: 'Oversold watchlist',
  oversold_bounce: 'Oversold bounce',
};

function numberLabel(value: number | string | null | undefined) {
  if (value == null || value === '') return '—';
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric.toLocaleString('en-IN', { maximumFractionDigits: 2 }) : '—';
}

function money(value: number | string | null | undefined) {
  return value == null || value === '' ? '—' : formatQuotePrice(Number(value));
}

function label(value: string) {
  return value.replaceAll('_', ' ');
}

function errorText(error: Error) {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Connect your API key in Paper Trading → Auto Trade.';
    const detail = (error.details as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Could not load data. Try again.';
}

async function loadPanel(step: Step, symbol: string, signal: AbortSignal): Promise<DeskPanel> {
  switch (step) {
    case 'step-1': {
      const feed = await api.get<{
        last_session_date: string | null;
        reason: string | null;
        setups: Array<{ symbol: string; setup_tags: string[]; liquidity: { price?: number; volume?: number } }>;
      }>('/paper/auto-trial/discovery', { signal });
      return {
        columns: ['Symbol', 'Daily setups', 'Session close', 'Session volume'],
        rows: feed.setups.map(row => ({
          key: row.symbol, symbol: row.symbol,
          cells: [formatStockSymbol(row.symbol), row.setup_tags.map(tag => SETUPS[tag] ?? label(tag)).join(', '),
            money(row.liquidity.price), numberLabel(row.liquidity.volume)],
        })),
        context: feed.last_session_date ? `Completed NSE session ${feed.last_session_date}` : undefined,
        empty: feed.reason ?? (feed.last_session_date ? 'No qualifying daily setups.' : 'Waiting for the first daily scan.'),
      };
    }
    case 'step-2': {
      const { entries } = await api.get<{ entries: EntryCheck[] }>('/entry/history', { signal });
      return {
        columns: ['Symbol', 'Session', 'Checked at (IST)', 'Status', 'Reason'],
        rows: entries.map((row, index) => ({
          key: `${row.symbol}-${row.now}-${index}`,
          cells: [formatStockSymbol(row.symbol), row.date, row.now, label(row.status), row.reason],
        })),
        empty: 'No saved triggered entries.',
      };
    }
    case 'step-3': {
      const { plans } = await api.get<{ plans: Record<string, ExitPlan> }>('/exit/plans', { signal });
      return {
        columns: ['Symbol', 'Session', 'Entry', 'Stop', 'Target', 'Net reward / risk'],
        rows: Object.values(plans).map(row => ({
          key: row.symbol,
          cells: [formatStockSymbol(row.symbol), row.date, money(row.entry), money(row.stop),
            money(row.target), numberLabel(row.net_reward_risk)],
        })),
        empty: 'No saved exit plans.',
      };
    }
    case 'step-4':
    case 'step-6': {
      const { orders } = await api.get<{ orders: Array<{ created_at: string; orders: Proposal[] }> }>(
        '/budget/orders', { signal },
      );
      return {
        columns: ['Symbol', 'Shares', 'Limit price', 'Estimated loss at stop', 'Order type', 'Status', 'Proposed at'],
        rows: orders.flatMap(record => record.orders.map((row, index) => ({
          key: `${record.created_at}-${row.id}-${index}`,
          cells: [formatStockSymbol(row.symbol), numberLabel(row.quantity), money(row.limit_price),
            money(row.total_loss_at_stop), row.order_type, label(row.status), formatFeedTime(record.created_at)],
        }))),
        context: 'These are saved sizing proposals. No broker orders are created here.',
        empty: 'No saved proposals.',
      };
    }
    case 'step-5': {
      const { checks } = await api.get<{ checks: Array<{
        created_at: string; expires_at?: string; paper: boolean;
        results: Array<{ symbol: string; verdict: string; reasons: string[]; warnings: string[] }>;
      }> }>('/risk/checks', { signal });
      return {
        columns: ['Symbol', 'Account mode', 'Recorded verdict', 'Reasons and warnings', 'Checked at', 'Expires at'],
        rows: checks.flatMap(check => check.results.map((row, index) => ({
          key: `${check.created_at}-${row.symbol}-${index}`,
          cells: [formatStockSymbol(row.symbol), check.paper ? 'Paper' : 'Live', row.verdict,
            [...row.reasons, ...row.warnings].join(' · ') || '—', formatFeedTime(check.created_at),
            check.expires_at ? formatFeedTime(check.expires_at) : '—'],
        }))),
        context: 'Historical advisory results for the original proposals and account inputs.',
        empty: 'No recorded risk checks.',
      };
    }
    case 'step-7': {
      const { runs } = await api.get<{ runs: Array<{
        created_at: string;
        data?: { session_count?: number; symbol?: string; pool_sessions?: number };
        comparison?: Array<{ label: string; fills: number; net_pnl: number }>;
      }> }>('/timemachine/history', { signal });
      return {
        columns: ['Run date', 'Instrument / strategy', 'Sessions', 'Fills', 'Net P&L'],
        rows: runs.flatMap((run, index) => run.comparison?.length
          ? run.comparison.map((row, strategyIndex) => ({
            key: `${run.created_at}-${index}-${strategyIndex}`,
            cells: [formatFeedTime(run.created_at), row.label, numberLabel(run.data?.session_count), row.fills, money(row.net_pnl)],
          }))
          : [{ key: `${run.created_at}-${index}`,
            cells: [formatFeedTime(run.created_at), run.data?.symbol ? formatStockSymbol(run.data.symbol) : 'Saved simulation',
              numberLabel(run.data?.pool_sessions), '—', '—'] }]),
        context: 'Saved Time Machine runs. Simulated results use the assumptions of the original run.',
        empty: 'No saved replays. Run one from Upstox Intraday → ORB Backtest.',
      };
    }
    case 'step-8': {
      const feed = await api.get<{ source?: string; deals: Array<{
        symbol: string; client?: string; deal_type?: string; quantity?: number | string; price?: number | string; date?: string;
      }> }>('/institutional/deals', { signal, timeout: 20_000 });
      return {
        columns: ['Disclosure date', 'Symbol', 'Disclosed client', 'Side', 'Quantity', 'Price'],
        rows: feed.deals.map((row, index) => ({
          key: `${row.date}-${row.symbol}-${index}`,
          cells: [row.date || '—', formatStockSymbol(row.symbol), row.client || '—',
            row.deal_type || '—', numberLabel(row.quantity), money(row.price)],
        })),
        context: feed.source === 'cache' ? 'Cached exchange disclosures. Check each row’s disclosure date.'
          : 'Public NSE bulk-deal disclosures.',
        empty: feed.source === 'cache' ? 'Live disclosures unavailable and no cached deals are available.' : 'No deals returned.',
      };
    }
    case 'step-9': {
      const ticker = symbol.replace(/\.(NS|BO)$/, '');
      const feed = await api.get<{
        error?: string; stock?: { name?: string; sector?: string };
        fundamentals?: { pe?: number; earnings_per_share?: number; roe?: number };
      }>(`/downstox/stocks/${encodeURIComponent(ticker)}`, { signal });
      if (feed.error) throw new Error(feed.error);
      const facts = feed.fundamentals;
      return {
        columns: ['Company', 'Sector', 'P/E', 'EPS', 'Return on equity (provider value)'],
        rows: facts ? [{ key: ticker, cells: [feed.stock?.name || ticker, feed.stock?.sector || '—',
          numberLabel(facts.pe), money(facts.earnings_per_share), numberLabel(facts.roe)] }] : [],
        context: 'Downstox fundamentals snapshot. A reporting date and analyst consensus were not supplied.',
        empty: 'No fundamentals returned for this symbol.',
      };
    }
    case 'step-10': {
      const { rules } = await api.get<{ rules: Array<{
        id: string; symbol: string; type: string; label: string; paused?: boolean; rung?: boolean; rung_at?: string;
      }> }>('/alerts/rules', { signal });
      return {
        columns: ['Symbol', 'Rule', 'Condition', 'State', 'Triggered at'],
        rows: rules.map(row => ({
          key: row.id,
          cells: [formatStockSymbol(row.symbol), row.label, label(row.type),
            row.paused ? 'Paused' : row.rung ? 'Triggered' : 'Armed', row.rung_at ? formatFeedTime(row.rung_at) : '—'],
        })),
        empty: 'No saved alert rules.',
      };
    }
  }
}

export function TraderDesk() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { subTab } = useParams<{ subTab?: string }>();
  const setActiveSubTab = useAppStore(store => store.setActiveSubTab);
  const current = STEPS.find(([step]) => step === subTab) ?? STEPS[0];
  const [step, title] = current;
  const [symbol, setSymbol] = useState('');
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{
      stocks: Array<{ symbol: string; video_watch: boolean }>;
    }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
  });
  const trialQuery = useQuery(paperAutoTrialOptions);
  const trialSummary = summarizeTrialModes(trialQuery.data);
  const quickPicks = (eligible.data?.stocks ?? []).slice(0, 8);
  const panel = useQuery({
    queryKey: ['trader-desk', step, step === 'step-9' ? symbol : null],
    queryFn: ({ signal }) => loadPanel(step, symbol, signal),
    enabled: step !== 'step-9' || Boolean(symbol),
    retry: false,
  });
  const entry = useMutation({
    mutationFn: (ticker: string) => api.post<EntryCheck>('/entry/check', {
      symbol: ticker, setup: 'orb', or_minutes: 15,
    }, { timeout: 25_000 }),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['trader-desk', 'step-2'] }); },
  });
  const exit = useMutation({
    mutationFn: (input: Record<string, string | number>) => api.post<ExitPlan>('/exit/plan', input),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['trader-desk', 'step-3'] }); },
  });
  const sizing = useMutation({
    mutationFn: (input: Record<string, string | number>) => api.post<{
      qty: number; total_loss_at_stop: number; refusal?: string | null;
    }>('/budget/size', input),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['trader-desk', 'step-4'] });
      void queryClient.invalidateQueries({ queryKey: ['trader-desk', 'step-6'] });
    },
  });

  function go(next: Step) {
    setActiveSubTab('traderdesk', next);
    navigate(`/traderdesk/${next}`);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const ticker = String(fields.get('symbol') ?? '').trim().toUpperCase();
    if (!ticker) return;
    setSymbol(ticker);
    if (step === 'step-2') entry.mutate(ticker);
    if (step === 'step-3') exit.mutate({
      symbol: ticker, entry: Number(fields.get('entry')), stop_rule: 'price',
      stop_param: Number(fields.get('stop')), target_rule: 'price',
      target_param: Number(fields.get('target')), qty: Number(fields.get('qty')),
    });
    if (step === 'step-4') sizing.mutate({
      symbol: ticker, entry: Number(fields.get('entry')), stop: Number(fields.get('stop')),
      target: Number(fields.get('target')), budget: Number(fields.get('budget')),
    });
  }

  const form = step === 'step-2' ? { action: 'Check 15m ORB', mutation: entry }
    : step === 'step-3' ? { action: 'Calculate and save plan', mutation: exit }
    : step === 'step-4' ? { action: 'Calculate sizing proposal', mutation: sizing }
    : step === 'step-9' ? { action: 'Load fundamentals', mutation: null } : null;
  const data = panel.data;

  return (
    <div className="trading-workspace space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 text-2xl font-bold">
          <Compass className="h-6 w-6 text-primary" aria-hidden="true" /> Trader Desk
        </h1>
        {symbol && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-muted px-2.5 py-1 font-mono text-xs font-semibold">{symbol}</span>
            <Button size="sm" variant="outline" onClick={() => navigate(`/chart?symbol=${encodeURIComponent(symbol)}`)}>
              View chart
            </Button>
            <Button size="sm" variant="outline" onClick={() => navigate(`/ai-analysis?symbol=${encodeURIComponent(symbol)}`)}>
              AI Research
            </Button>
          </div>
        )}
      </div>

      <section
        aria-label="Operator status summary"
        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs"
      >
        <div className="flex flex-wrap items-center gap-3 text-muted-foreground">
          <span>
            Status:{' '}
            <strong className={trialSummary.killSwitchActive ? 'text-destructive' : 'text-foreground'}>
              {trialQuery.isError ? 'Unavailable' : trialSummary.statusLabel}
            </strong>
          </span>
          <span>Paper active: <strong className="text-foreground">{trialSummary.paperActive}</strong></span>
          <span>Shadow: <strong className="text-foreground">{trialSummary.shadow}</strong></span>
          <span>Blocked: <strong className="text-foreground">{trialSummary.blocked}</strong></span>
          <span>
            Kill switch:{' '}
            <strong className={trialSummary.killSwitchActive ? 'text-destructive' : 'text-foreground'}>
              {trialSummary.killSwitchActive ? 'Active' : 'Clear'}
            </strong>
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="ghost" onClick={() => navigate('/strategy-lab')}>Strategy Lab</Button>
          <Button size="sm" variant="ghost" onClick={() => navigate('/paper-trading')}>Paper Trading</Button>
        </div>
      </section>
      {quickPicks.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-muted-foreground mr-1">Quick pick:</span>
          {quickPicks.map(item => (
            <button
              key={item.symbol}
              type="button"
              onClick={() => setSymbol(item.symbol)}
              className={`rounded-full px-2.5 py-0.5 text-xs font-mono font-medium transition-colors ${
                symbol === item.symbol
                  ? 'bg-primary text-primary-foreground'
                  : 'bg-muted text-foreground hover:bg-primary/15 hover:text-primary'
              }`}
            >
              {item.video_watch ? '★ ' : ''}{item.symbol}
            </button>
          ))}
        </div>
      )}
      <MarketRegimePanel defaultSymbol={symbol || 'RELIANCE'} />
      <nav aria-label="Trader Desk steps" className="flex flex-wrap gap-2">
        {STEPS.map(([id, name], index) => (
          <Button key={id} size="sm" variant={id === step ? 'primary' : 'outline'}
            aria-current={id === step ? 'step' : undefined} onClick={() => go(id)}>
            {index + 1}. {name}
          </Button>
        ))}
      </nav>
      <Card className="card-dashboard">
        <CardHeader className="flex flex-wrap items-center justify-between gap-3 px-4 pb-2">
          <CardTitle>{title}</CardTitle>
          {(step !== 'step-9' || symbol) && <Button variant="outline" size="sm"
            disabled={panel.isFetching} onClick={() => void panel.refetch()}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
          </Button>}
        </CardHeader>
        <CardBody className="space-y-4 px-4 pb-4">
          {step === 'step-7' && <Button variant="outline" size="sm" onClick={() => navigate('/upstox/backtest')}>
            Open ORB replay
          </Button>}
          {form && <form key={step} className="flex flex-wrap items-end gap-3" onSubmit={submit}>
            <label className="flex flex-col gap-1 text-sm">
              NSE symbol
              <input className={FIELD_CLASS} name="symbol" value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())} required maxLength={30} />
            </label>
            {(step === 'step-3' || step === 'step-4') && [
              ['entry', 'Entry (₹)'], ['stop', 'Stop (₹)'], ['target', 'Target (₹)'],
              step === 'step-3' ? ['qty', 'Shares for cost estimate'] : ['budget', 'Budget (₹)'],
            ].map(([name, fieldLabel]) => <label key={name} className="flex flex-col gap-1 text-sm">
              {fieldLabel}
              <input className={FIELD_CLASS} name={name} type="number" min={name === 'qty' ? '1' : '0.01'}
                step={name === 'qty' ? '1' : '0.01'} required />
            </label>)}
            <Button type="submit" disabled={form.mutation?.isPending || (step === 'step-9' && panel.isFetching)}>
              {form.mutation?.isPending ? 'Calculating…' : form.action}
            </Button>
          </form>}
          <div role="status" className="space-y-1 text-sm text-muted-foreground">
            {form?.mutation?.error && <p>{errorText(form.mutation.error)}</p>}
            {step === 'step-2' && entry.data && <p>
              {formatStockSymbol(entry.data.symbol)} · {entry.data.now} IST · {label(entry.data.status)} · {entry.data.reason}
            </p>}
            {step === 'step-3' && exit.data && <p>Saved exit plan for {formatStockSymbol(exit.data.symbol)}.</p>}
            {step === 'step-4' && sizing.data && <p>{sizing.data.refusal ||
              `Proposed ${numberLabel(sizing.data.qty)} shares · Estimated loss at stop ${money(sizing.data.total_loss_at_stop)}`}</p>}
            {panel.error && <p>{errorText(panel.error)}</p>}
            {panel.isPending && panel.isFetching && <p>Loading {title.toLowerCase()}…</p>}
            {data?.context && <p>{data.context}</p>}
            {data && !data.rows.length && <p>{data.empty ?? 'No records available.'}</p>}
          </div>
          {data && data.rows.length > 0 && <div className="trading-table" role="region" aria-label={title} tabIndex={0}>
            <table className="w-full text-sm">
              <thead><tr className="border-b border-border bg-muted/30">
                {data.columns.map(column => <th key={column} scope="col" className="px-3 py-2 text-left">{column}</th>)}
                {step === 'step-1' && <th scope="col" className="px-3 py-2 text-left">Action</th>}
              </tr></thead>
              <tbody className="divide-y divide-border/50">
                {data.rows.map(row => <tr key={row.key}>
                  {row.cells.map((value, index) => <td key={data.columns[index]} className="px-3 py-2 tabular-nums">{value}</td>)}
                  {step === 'step-1' && row.symbol && <td className="px-3 py-2">
                    <Button size="sm" variant="outline" onClick={() => {
                      setSymbol(row.symbol ?? '');
                      go('step-2');
                    }}>Analyze {formatStockSymbol(row.symbol)}</Button>
                  </td>}
                </tr>)}
              </tbody>
            </table>
          </div>}
        </CardBody>
      </Card>
    </div>
  );
}

export default TraderDesk;
