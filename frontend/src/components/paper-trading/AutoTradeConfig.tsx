import { useState } from 'react';
import { Activity, Bell, ChevronRight, ShieldAlert, Settings2, Zap, FileText } from 'lucide-react';
import { formatTrialTime, PAPER_TRIAL_STATUS, paperAutoTrialOptions, TRIAL_KEY, TRIAL_PATH, type Trial } from '@/features/trading/paperAutoTrial';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, setSessionToken } from '@/api/client';
import { notifyAuthTokenChanged } from '@/components/layout/GlobalApiKeyButton';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { formatQuotePrice } from '@/api/liveQuotes';
import { formatResearchPriceChange } from '@/features/research/format';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { PaperTelegramSettings } from './PaperTelegramSettings';

interface ReviewBucket {
  candidates: number;
  fills: number;
  skips: number;
  gross_pnl: number;
  estimated_costs: number;
  net_pnl: number;
}

interface ReviewSummary extends ReviewBucket {
  exits: number;
  by_strategy: Record<string, ReviewBucket>;
}

interface ReviewCandidate {
  symbol: string;
  strategy: string;
  source: string;
  mode: 'shadow' | 'live';
  result: string;
  proposed_quantity: number;
  approved_quantity: number;
  rejection_reason: string | null;
  signal_bar: string | null;
  recorded_at: string;
}

interface ReviewFill {
  id: string;
  symbol: string;
  strategy: string;
  proposed_quantity: number;
  approved_quantity: number;
  entry_time: string;
  entry_price: number;
  stop_loss: number;
  target: number;
}

interface ReviewExit {
  id: string;
  symbol: string;
  strategy: string;
  exit_time: string;
  exit_price: number;
  exit_reason: string;
  gross_pnl: number;
  estimated_costs: number;
  net_pnl: number;
}

interface ReviewSession {
  session_date: string;
  candidates: ReviewCandidate[];
  fills: ReviewFill[];
  exits: ReviewExit[];
  summary: ReviewSummary;
}

interface Review {
  available_sessions: string[];
  available_strategies: string[];
  sessions: ReviewSession[];
  totals: ReviewSummary;
}


interface DecisionEntry {
  timestamp: string;
  symbol: string;
  strategy: string;
  strategy_version?: string;
  action: 'ENTRY' | 'EXIT';
  product_type?: 'MIS' | 'CNC';
  decision: string;
  alignment_score?: number | null;
  market_regime?: string | null;
  explanation?: string | null;
  passed_conditions?: Array<{ id: string; detail: string }>;
  failed_conditions?: Array<{ id: string; detail: string }>;
}

interface DecisionsResponse {
  count: number;
  decisions: DecisionEntry[];
}

export function AutoTradeConfig() {
  const client = useQueryClient();
  const [key, setKey] = useState('');
  const [view, setView] = useState<'overview' | 'setup' | 'risk' | 'decisions' | 'review' | 'notifications'>('overview');
  const [draft, setDraft] = useState<Record<string, 'shadow' | 'live'>>({});
  const [feedback, setFeedback] = useState('');
  const [sessionFilter, setSessionFilter] = useState('');
  const [strategyFilter, setStrategyFilter] = useState('');
  const [riskDraft, setRiskDraft] = useState<Record<string, string>>({});
  const trial = useQuery({
    ...paperAutoTrialOptions,
    refetchInterval: query => query.state.error instanceof ApiError && query.state.error.status === 401 ? false : 5000,
  });
  const decisions = useQuery({
    queryKey: ['paper-auto-trial-decisions'],
    queryFn: ({ signal }) => api.get<DecisionsResponse>(`${TRIAL_PATH}/decisions`, { signal, params: { limit: 100 } }),
    enabled: view === 'decisions' && Boolean(trial.data),
    refetchInterval: 10000,
    retry: false,
  });
  const killSwitchMutation = useMutation({
    mutationFn: (active: boolean) => api.post(`${TRIAL_PATH}/kill-switch`, {
      active,
      reason: active ? 'Manual emergency kill switch from dashboard' : 'Reset by user',
    }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: TRIAL_KEY });
      setFeedback('Kill switch updated.');
    },
  });
  const riskMutation = useMutation({
    mutationFn: (payload: { selection_mode?: string; product_type?: 'MIS' | 'CNC'; risk_config?: Record<string, number | boolean> }) =>
      api.put(`${TRIAL_PATH}/risk-config`, payload),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: TRIAL_KEY });
      setRiskDraft({});
      setFeedback('Risk & regime settings saved.');
    },
  });
  const review = useQuery({
    queryKey: ['paper-auto-trial-review', sessionFilter, strategyFilter],
    queryFn: ({ signal }) => api.get<Review>(`${TRIAL_PATH}/review`, {
      signal,
      params: { session: sessionFilter || undefined, strategy: strategyFilter || undefined },
    }),
    enabled: view === 'review' && Boolean(trial.data),
    refetchInterval: 15000,
    retry: false,
  });
  const connect = useMutation({
    mutationFn: () => api.get<Trial>(TRIAL_PATH, {
      skipAuth: true, headers: { Authorization: `Bearer ${key.trim()}` },
    }),
    onSuccess: data => {
      const token = key.trim();
      localStorage.setItem('auth_token', token);
      setSessionToken(token);
      notifyAuthTokenChanged();
      setKey('');
      client.setQueryData(TRIAL_KEY, data);
    },
  });
  const change = useMutation({
    onMutate: async () => {
      setFeedback('');
      await client.cancelQueries({ queryKey: TRIAL_KEY });
    },
    mutationFn: (enabled: boolean) => api.put<Trial>(TRIAL_PATH, { enabled }),
    onSuccess: data => {
      client.setQueryData(TRIAL_KEY, data);
      void client.invalidateQueries({ queryKey: TRIAL_KEY });
      setFeedback(!data.enabled ? 'New paper entries paused. Open positions still have exit protection.'
        : data.strategies?.every(strategy => strategy.mode === 'shadow') ? 'Shadow scanning enabled.' : 'Paper entries enabled.');
    },
  });
  const setMode = useMutation({
    onMutate: async () => {
      setFeedback('');
      await client.cancelQueries({ queryKey: TRIAL_KEY });
    },
    mutationFn: (modes: Record<string, 'shadow' | 'live'>) =>
      api.put<Trial>(`${TRIAL_PATH}/strategies`, { modes }),
    onSuccess: data => {
      client.setQueryData(TRIAL_KEY, data);
      void client.invalidateQueries({ queryKey: TRIAL_KEY });
      setDraft({});
      setFeedback('Strategy settings saved.');
    },
  });
  const data = trial.data;
  const changes = Object.fromEntries((data?.strategies ?? [])
    .filter(strategy => draft[strategy.key] && draft[strategy.key] !== strategy.mode)
    .map(strategy => [strategy.key, draft[strategy.key]]));
  const hasChanges = Object.keys(changes).length > 0;
  const shadowOnly = Boolean(data?.strategies?.length && data.strategies.every(strategy => strategy.mode === 'shadow'));
  const busy = change.isPending || setMode.isPending;
  const needsKey = trial.error instanceof ApiError && trial.error.status === 401;

  return (
    <section className="space-y-4" aria-labelledby="paper-trial-title">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-card p-4 sm:p-5">
        <div className="flex items-center gap-3">
          <span className="rounded-lg bg-primary/10 p-2.5 text-primary"><Zap className="h-5 w-5" aria-hidden="true" /></span>
          <div>
            <h2 id="paper-trial-title" className="text-lg font-semibold">Paper Auto Trade</h2>
            {data && <p className="text-sm text-muted-foreground">{!data.enabled ? 'New entries paused' : shadowOnly ? 'Shadow scanning enabled' : 'New entries enabled'} · NSE · Long only</p>}
          </div>
        </div>
        {data && <div className="flex flex-wrap items-center gap-2">
          <Button variant={data.kill_switch?.active ? 'outline' : 'outline'}
            size="sm"
            onClick={() => killSwitchMutation.mutate(!data.kill_switch?.active)}
            disabled={killSwitchMutation.isPending || needsKey}>
            <ShieldAlert className="h-4 w-4" aria-hidden="true" />
            {data.kill_switch?.active ? 'Reset Kill Switch' : 'Kill Switch'}
          </Button>
          <Button variant={data.enabled ? 'outline' : 'primary'}
            onClick={() => change.mutate(!data.enabled)}
            disabled={busy || needsKey || (!data.enabled && hasChanges)}>
            {change.isPending ? 'Updating…' : data.enabled ? (shadowOnly ? 'Pause scanning' : 'Pause entries')
              : shadowOnly ? 'Start shadow scan' : 'Enable paper entries'}
          </Button>
        </div>}
      </div>
      {needsKey && <form aria-label="Connect paper trial" className="flex flex-wrap items-end gap-2" onSubmit={event => {
        event.preventDefault();
        if (key.trim()) connect.mutate();
      }}>
        <div className="w-full max-w-xs"><Input label="StockPulse API key" type="password" value={key}
          onChange={event => setKey(event.target.value)} required /></div>
        <Button type="submit" disabled={!key.trim() || connect.isPending}>Connect paper trial</Button>
      </form>}
      {(connect.isError || change.isError) && <p role="alert" className="text-sm text-warning">
        {connect.isError ? 'Could not connect with this API key.' : 'Could not change the trial status.'}
      </p>}
      {trial.isPending && <p role="status">Loading paper trial…</p>}
      {trial.isError && !needsKey && <p role="status" className="text-sm text-warning">Could not refresh the trial. The server may still be running it.</p>}
      {data && <>
        <nav className="flex flex-wrap gap-2" aria-label="Auto trade views">
          {([
            ['overview', 'Overview', Activity],
            ['setup', 'Strategy setup', Settings2],
            ['risk', 'Indicators & Risk', ShieldAlert],
            ['decisions', 'Decision log', FileText],
            ['review', 'Session review', ChevronRight],
            ['notifications', 'Notifications', Bell],
          ] as const).map(([id, label, Icon]) => <Button key={id} size="sm" variant={view === id ? 'primary' : 'outline'}
            aria-current={view === id ? 'page' : undefined} onClick={() => setView(id)}>
            <Icon className="h-4 w-4" aria-hidden="true" />{label}
          </Button>)}
        </nav>
        <p className={feedback ? "text-sm text-muted-foreground" : "sr-only"} role="status">{feedback}</p>
        {shadowOnly && <p className="text-sm text-muted-foreground">
          All strategies are in Shadow mode. Scans record signals without opening paper positions.
        </p>}
        {view === 'overview' && <>
        <div className="rounded-lg border border-border bg-card p-4">
          <p role="status" className="font-medium">{PAPER_TRIAL_STATUS[data.status] ?? data.status}</p>
          <p className="text-sm text-muted-foreground">
            {data.max_entries == null ? 'Until cash available' : `${data.max_entries} entries per day`} · {formatQuotePrice(data.position_cap)} maximum per position · Long-only · {(data.product_type ?? 'MIS') === 'CNC' ? 'CNC (Delivery — holds overnight)' : 'MIS (Intraday — session exit)'}
          </p>
          {data.last_scan && <p className="text-sm text-muted-foreground">Last scan {formatTrialTime(data.last_scan)} IST</p>}
          <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {[
              ['Starting cash', formatQuotePrice(data.initial_capital)], ['Available cash', formatQuotePrice(data.cash)],
              ['Equity', formatQuotePrice(data.total_portfolio_value)], ['Realized gross P&L', formatResearchPriceChange(data.realized_pnl)],
              ['Open gross P&L', formatResearchPriceChange(data.unrealized_pnl)],
            ].map(([label, value]) => <div key={label}>
              <dt className="text-xs text-muted-foreground">{label}</dt><dd className="font-mono">{value}</dd>
            </div>)}
          </dl>
        </div>
        <div className="rounded-lg border border-border bg-card p-4">
          <h3 className="font-semibold">Latest scan candidates</h3>
          {!data.candidates.length && <p className="mt-2 text-sm text-muted-foreground">No new candidates in the latest scan.</p>}
          {!!data.candidates.length && <ul className="mt-2 space-y-2 text-sm">
            {data.candidates.map(candidate => <li key={`${candidate.symbol}-${candidate.strategy}-${candidate.source}`}>
              <strong>{formatStockSymbol(candidate.symbol)}</strong> · {candidate.source}{candidate.score === null ? '' : ` (${candidate.score}/100)`} · {candidate.result}
              <span className="block text-xs text-muted-foreground">
                {candidate.mode} · {candidate.product_type ?? data.product_type ?? 'MIS'} · proposed {candidate.proposed_quantity} · approved {candidate.approved_quantity}
                {candidate.rejection_reason ? ` · ${candidate.rejection_reason.replaceAll('_', ' ')}` : ''}
              </span>
            </li>)}
          </ul>}
        </div>
        <div className="rounded-lg border border-border bg-card p-4">
          <h3 className="font-semibold">Trade review</h3>
          <p className="text-sm text-muted-foreground">Fills use observed quotes. P&L excludes fees and slippage.</p>
          {!data.positions.length ? <p className="mt-2 text-sm text-muted-foreground">No simulated trades yet.</p> :
            <div className="trading-table mt-2" role="region" aria-label="Paper trial positions" tabIndex={0}>
              <table className="w-full text-left text-sm">
                <thead><tr>{['Stock', 'Product', 'Strategy', 'Proposed', 'Approved', 'Entry', 'Stop', 'Target', 'Exit or last mark', 'Gross P&L', 'Status'].map(label =>
                  <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
                <tbody>{[...data.positions].reverse().map(position => <tr key={position.id} className="border-t border-border">
                  <th scope="row" className="p-2">{formatStockSymbol(position.symbol)}</th>
                  <td className="p-2">{position.product_type ?? 'MIS'}</td>
                  <td className="p-2">{position.signal_source}</td>
                  <td className="p-2">{position.proposed_quantity ?? position.quantity}</td>
                  <td className="p-2">{position.approved_quantity ?? position.quantity}</td>
                  {[position.entry_price, position.stop_loss, position.target, position.exit_price ?? position.current_price].map((price, index) =>
                    <td key={index} className="p-2">{formatQuotePrice(price)}</td>)}
                  <td className="p-2">{formatResearchPriceChange(position.status === 'OPEN' ? position.unrealized_pnl : position.realized_pnl)}</td>
                  <td className="p-2">{position.exit_reason?.toLowerCase().replaceAll('_', ' ') ?? 'Open'}</td>
                </tr>)}</tbody>
              </table>
            </div>}
        </div>
        </>}
        {view === 'setup' && <div className="rounded-lg border border-border bg-card p-4 sm:p-5">
          <h3 className="font-semibold">Strategy execution</h3>
          <p className="text-sm text-muted-foreground">Shadow records signals. Paper execution can open simulated positions when entries are enabled.</p>
          <p className="mt-2 text-xs text-muted-foreground">
            {data.max_entries == null ? 'Until cash available' : `${data.max_entries} entries per session`} · {formatQuotePrice(data.position_cap)} maximum per position. Pausing entries keeps stop-loss, target, and session exits active.
          </p>
          {!data.strategies?.length ? <p className="mt-3 text-sm text-muted-foreground">Strategy settings are unavailable.</p> :
            <form className="mt-4 space-y-3" onSubmit={event => {
              event.preventDefault();
              if (hasChanges && !busy && !needsKey) setMode.mutate(changes);
            }}>
              <div className="grid gap-3 md:grid-cols-3">
                {data.strategies.map(strategy => <label key={strategy.key} className="min-w-0 rounded-lg border border-border bg-muted/20 p-3 text-sm">
                  <span className="block font-medium">{strategy.label}</span>
                  <span className="block text-xs text-muted-foreground">Saved: {strategy.mode === 'live' ? 'Paper active' : 'Shadow'}</span>
                  <select className="mt-3 w-full rounded border bg-card p-2 text-sm" value={draft[strategy.key] ?? strategy.mode}
                    aria-label={strategy.label + ' execution mode'} disabled={busy || needsKey}
                    onChange={event => {
                      const mode = event.target.value === 'live' ? 'live' : 'shadow';
                      setDraft(previous => ({ ...previous, [strategy.key]: mode }));
                      setMode.reset();
                      setFeedback('');
                    }}>
                    <option value="shadow">Shadow</option>
                    <option value="live">Paper active</option>
                  </select>
                </label>)}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button type="submit" disabled={!hasChanges || busy || needsKey}>
                  {setMode.isPending ? 'Saving…' : 'Save strategy settings'}
                </Button>
                {hasChanges && <Button type="button" variant="ghost" disabled={busy} onClick={() => {
                  setDraft({});
                  setMode.reset();
                }}>Discard changes</Button>}
                {hasChanges && data.enabled && <p className="text-xs text-warning">Saved modes apply to the next scan.</p>}
              </div>
              {setMode.isError && <p role="alert" className="text-sm text-warning">
                {setMode.error instanceof ApiError && setMode.error.details && typeof setMode.error.details === 'object' && 'detail' in setMode.error.details && typeof setMode.error.details.detail === 'string'
                  ? `Could not save strategy settings: ${setMode.error.details.detail}`
                  : 'Could not save strategy settings. Your changes are still here.'}
              </p>}
            </form>}
        </div>}
        {view === 'risk' && <div className="space-y-4">
          <div className="rounded-lg border border-border bg-card p-4 sm:p-5">
            <h3 className="font-semibold">Product Type (Session Exit Behavior)</h3>
            <p className="text-sm text-muted-foreground">Choose whether auto-traded long positions are closed at session end (MIS) or allowed to carry overnight (CNC).</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {([
                ['MIS', 'MIS — Intraday (session exit active)'],
                ['CNC', 'CNC — Delivery (skip session exit)'],
              ] as const).map(([pt, label]) => (
                <Button key={pt} size="sm"
                  variant={(data.product_type ?? 'MIS') === pt ? 'primary' : 'outline'}
                  disabled={riskMutation.isPending || needsKey}
                  onClick={() => riskMutation.mutate({ product_type: pt })}>
                  {label}
                </Button>
              ))}
            </div>
          </div>

          <div className="rounded-lg border border-border bg-card p-4 sm:p-5">
            <h3 className="font-semibold">Market-Regime Selection Mode</h3>
            <p className="text-sm text-muted-foreground">Choose how indicator-driven strategies are selected during each scan.</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {([
                ['multi', 'Multiple concurrent strategies'],
                ['regime_auto', 'Automatic regime-based selection'],
                ['fixed', 'Fixed strategy mode'],
              ] as const).map(([mode, label]) => (
                <Button key={mode} size="sm"
                  variant={(data.selection_mode ?? 'multi') === mode ? 'primary' : 'outline'}
                  disabled={riskMutation.isPending || needsKey}
                  onClick={() => riskMutation.mutate({ selection_mode: mode })}>
                  {label}
                </Button>
              ))}
            </div>
          </div>

          <div className="rounded-lg border border-border bg-card p-4 sm:p-5">
            <h3 className="font-semibold">Portfolio Risk Limits & Execution Simulation</h3>
            <p className="text-sm text-muted-foreground">Mandatory checks run before every automated indicator entry.</p>
            {data.risk_config && <form className="mt-3 space-y-3" onSubmit={event => {
              event.preventDefault();
              const parsed: Record<string, number> = {};
              for (const [k, v] of Object.entries(riskDraft)) {
                const n = Number(v);
                if (Number.isFinite(n)) parsed[k] = n;
              }
              if (Object.keys(parsed).length) riskMutation.mutate({ risk_config: parsed });
            }}>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {([
                  ['risk_per_trade_pct', 'Risk / trade (%)'],
                  ['max_daily_loss_pct', 'Max daily loss (%)'],
                  ['max_total_drawdown_pct', 'Max drawdown (%)'],
                  ['max_open_positions', 'Max open positions (0 = unlimited)'],
                  ['max_trades_per_day', 'Max trades / day (0 = unlimited)'],
                  ['max_consecutive_losses', 'Max losing streak'],
                  ['min_risk_reward', 'Min R:R ratio'],
                  ['slippage_rate', 'Slippage rate'],
                ] as const).map(([field, label]) => (
                  <Input key={field} label={label} type="number" step="any"
                    value={riskDraft[field] ?? String(data.risk_config?.[field] ?? '')}
                    onChange={event => setRiskDraft(prev => ({ ...prev, [field]: event.target.value }))} />
                ))}
              </div>
              <Button type="submit" disabled={!Object.keys(riskDraft).length || riskMutation.isPending || needsKey}>
                {riskMutation.isPending ? 'Saving…' : 'Save risk limits'}
              </Button>
            </form>}
          </div>

          {data.strategy_configs && <div className="rounded-lg border border-border bg-card p-4 sm:p-5">
            <h3 className="font-semibold">Indicator Strategy Templates</h3>
            <p className="text-sm text-muted-foreground">Shared by auto paper trading, screening, and backtesting.</p>
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              {Object.values(data.strategy_configs).map(cfg => (
                <div key={cfg.strategy_id} className="rounded-lg border border-border bg-muted/20 p-3 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <strong>{cfg.label}</strong>
                    <span className="text-xs text-muted-foreground">v{cfg.version} · {cfg.mode}</span>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {cfg.direction} · Min score {cfg.min_alignment_score}/100 · R:R {cfg.reward_risk} · Risk {cfg.risk_per_trade_pct}%
                    {cfg.trailing_stop_enabled ? ` · Trail ${cfg.trailing_stop_atr_mult}x ATR` : ''}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Exits: {(cfg.exit_conditions ?? []).map(x => x.replaceAll('_', ' ')).join(', ') || 'Fixed SL/Target only'}
                  </p>
                </div>
              ))}
            </div>
          </div>}
        </div>}
        {view === 'decisions' && <div className="rounded-lg border border-border bg-card p-4 sm:p-5">
          <h3 className="font-semibold">Trade Decision Transparency Log</h3>
          <p className="text-sm text-muted-foreground">Every generated, rejected, executed, and closed trade with indicator values, regime, and exact reason.</p>
          {decisions.isPending && <p role="status" className="mt-2 text-sm text-muted-foreground">Loading decisions…</p>}
          {decisions.isError && <p role="status" className="mt-2 text-sm text-warning">Could not load decision log.</p>}
          {decisions.data && !decisions.data.decisions.length && <p className="mt-3 text-sm text-muted-foreground">No decisions logged yet.</p>}
          {decisions.data && !!decisions.data.decisions.length && <ul className="mt-3 space-y-2 text-sm">
            {decisions.data.decisions.map((entry, idx) => (
              <li key={`${entry.timestamp}-${entry.symbol}-${idx}`} className="rounded border border-border bg-muted/10 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong>{formatStockSymbol(entry.symbol)} · {entry.action} · {entry.decision}</strong>
                  <span className="text-xs text-muted-foreground">{formatTrialTime(entry.timestamp)} IST</span>
                </div>
                <p className="mt-1 text-xs text-muted-foreground">
                  {entry.strategy}{entry.strategy_version ? ` (${entry.strategy_version})` : ''}
                  {entry.product_type ? ` · ${entry.product_type}` : ''}
                  {entry.market_regime ? ` · Regime: ${entry.market_regime}` : ''}
                  {entry.alignment_score != null ? ` · Score: ${entry.alignment_score}/100` : ''}
                </p>
                {entry.explanation && <p className="mt-1 text-xs">{entry.explanation}</p>}
                {!!entry.passed_conditions?.length && <p className="mt-1 text-xs text-muted-foreground">
                  Passed: {entry.passed_conditions.map(c => c.id).join(', ')}
                </p>}
                {!!entry.failed_conditions?.length && <p className="text-xs text-warning">
                  Failed: {entry.failed_conditions.map(c => c.id).join(', ')}
                </p>}
              </li>
            ))}
          </ul>}
        </div>}
        {view === 'notifications' && <PaperTelegramSettings />}
        {view === 'review' &&         <div className="rounded-lg border border-border bg-card p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h3 className="font-semibold">Session review</h3>
              <p className="text-sm text-muted-foreground">Candidate decisions, fills, exits, and after-cost results stored by session.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <select aria-label="Filter review by session" className="rounded border bg-card px-2 py-1 text-sm"
                value={sessionFilter} onChange={event => setSessionFilter(event.target.value)}>
                <option value="">All sessions</option>
                {(review.data?.available_sessions ?? data.review_sessions ?? []).map(session =>
                  <option key={session} value={session}>{session}</option>)}
              </select>
              <select aria-label="Filter review by strategy" className="rounded border bg-card px-2 py-1 text-sm"
                value={strategyFilter} onChange={event => setStrategyFilter(event.target.value)}>
                <option value="">All strategies</option>
                {(review.data?.available_strategies ?? []).map(strategy =>
                  <option key={strategy} value={strategy}>{strategy.replaceAll('_', ' ')}</option>)}
              </select>
            </div>
          </div>
          {review.isPending && <p role="status" className="mt-2 text-sm text-muted-foreground">Loading review…</p>}
          {review.isError && <p role="status" className="mt-2 text-sm text-warning">Could not load the review history.</p>}
          {review.data && <>
            {!Object.keys(review.data.totals.by_strategy).length ?
              <p className="mt-3 text-sm text-muted-foreground">No review history for this filter yet.</p> :
              <div className="trading-table mt-3" role="region" aria-label="Review totals by strategy" tabIndex={0}>
                <table className="w-full text-left text-sm">
                  <thead><tr>{['Strategy', 'Candidates', 'Fills', 'Skips', 'Gross P&L', 'Est. costs', 'Net P&L'].map(label =>
                    <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
                  <tbody>{Object.entries(review.data.totals.by_strategy).map(([strategy, bucket]) =>
                    <tr key={strategy} className="border-t border-border">
                      <th scope="row" className="p-2">{strategy.replaceAll('_', ' ')}</th>
                      <td className="p-2">{bucket.candidates}</td><td className="p-2">{bucket.fills}</td><td className="p-2">{bucket.skips}</td>
                      <td className="p-2">{formatResearchPriceChange(bucket.gross_pnl)}</td>
                      <td className="p-2">{formatQuotePrice(bucket.estimated_costs)}</td>
                      <td className="p-2">{formatResearchPriceChange(bucket.net_pnl)}</td>
                    </tr>)}</tbody>
                </table>
              </div>}
            {review.data.sessions.map(session => <div key={session.session_date} className="mt-4 border-t border-border pt-3">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h4 className="font-medium">{session.session_date}</h4>
                <p className="text-sm text-muted-foreground">
                  {session.summary.candidates} candidates · {session.summary.fills} fills · {session.summary.skips} skips · net {formatResearchPriceChange(session.summary.net_pnl)}
                </p>
              </div>
              {!!session.exits.length && <div className="trading-table mt-2" role="region" aria-label={`Exits for ${session.session_date}`} tabIndex={0}>
                <table className="w-full text-left text-sm">
                  <thead><tr>{['Stock', 'Strategy', 'Exit time', 'Reason', 'Gross P&L', 'Est. costs', 'Net P&L'].map(label =>
                    <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
                  <tbody>{session.exits.map(exit => <tr key={exit.id} className="border-t border-border">
                    <th scope="row" className="p-2">{formatStockSymbol(exit.symbol)}</th>
                    <td className="p-2">{exit.strategy.replaceAll('_', ' ')}</td>
                    <td className="p-2">{exit.exit_time?.replace('T', ' ').slice(0, 19) ?? '—'}</td>
                    <td className="p-2">{exit.exit_reason?.toLowerCase().replaceAll('_', ' ') ?? '—'}</td>
                    <td className="p-2">{formatResearchPriceChange(exit.gross_pnl)}</td>
                    <td className="p-2">{formatQuotePrice(exit.estimated_costs)}</td>
                    <td className="p-2">{formatResearchPriceChange(exit.net_pnl)}</td>
                  </tr>)}</tbody>
                </table>
              </div>}
              {!!session.candidates.length && <details className="mt-2 text-sm">
                <summary className="cursor-pointer text-muted-foreground">Candidate decisions ({session.candidates.length})</summary>
                <ul className="mt-2 space-y-1">
                  {session.candidates.map((candidate, index) => <li key={`${candidate.symbol}-${candidate.strategy}-${candidate.signal_bar ?? index}`}>
                    <strong>{formatStockSymbol(candidate.symbol)}</strong> · {candidate.strategy.replaceAll('_', ' ')} · {candidate.result}
                    <span className="block text-xs text-muted-foreground">
                      {candidate.mode} · proposed {candidate.proposed_quantity} · approved {candidate.approved_quantity}
                      {candidate.rejection_reason ? ` · ${candidate.rejection_reason.replaceAll('_', ' ')}` : ''}
                    </span>
                  </li>)}
                </ul>
              </details>}
            </div>)}
          </>}
        </div>}
      </>}
    </section>
  );
}
