import { queryOptions } from '@tanstack/react-query';
import { api } from '@/api/client';

export interface TrialPosition {
  id: string;
  symbol: string;
  quantity: number;
  strategy?: string;
  signal_source: string;
  product_type?: 'MIS' | 'CNC';
  status: 'OPEN' | 'CLOSED';
  entry_price: number;
  current_price: number;
  stop_loss: number;
  target: number;
  unrealized_pnl: number;
  realized_pnl: number;
  exit_price: number | null;
  exit_reason: string | null;
  created_at?: string;
  closed_at?: string | null;
  proposed_quantity?: number;
  approved_quantity?: number;
}

interface TrialCandidate {
  symbol: string;
  strategy: string;
  source: string;
  mode: 'shadow' | 'live';
  product_type?: 'MIS' | 'CNC';
  score: number | null;
  result: string;
  proposed_quantity: number;
  approved_quantity: number;
  rejection_reason: string | null;
}

interface TrialStrategy {
  key: string;
  label: string;
  mode: 'shadow' | 'live';
}

export interface TrialKillSwitch {
  active: boolean;
  reason: string | null;
  triggered_at: string | null;
}

export interface TrialRiskConfig {
  risk_per_trade_pct: number;
  max_daily_loss_pct: number;
  max_total_drawdown_pct: number;
  max_open_positions: number;
  max_trades_per_day: number;
  max_exposure_per_instrument_pct: number;
  max_capital_utilization_pct: number;
  max_consecutive_losses: number;
  min_risk_reward: number;
  min_stop_pct: number;
  min_target_cost_multiple: number;
  slippage_rate: number;
  cooldown_minutes: number;
  kill_switch_close_existing: boolean;
}

export interface TrialStrategyConfig {
  strategy_id: string;
  label: string;
  version: number;
  enabled: boolean;
  mode: 'shadow' | 'live';
  direction: 'LONG' | 'SHORT' | 'BOTH';
  min_alignment_score: number;
  trailing_stop_enabled: boolean;
  trailing_stop_atr_mult: number;
  reward_risk: number;
  risk_per_trade_pct: number;
  exit_conditions: string[];
  entry_conditions: Array<{ id: string; enabled: boolean; weight: number; params?: Record<string, number> }>;
}

export interface Trial {
  enabled: boolean;
  status: string;
  execution_suspended?: boolean;
  suspension_reason?: string | null;
  initial_capital: number;
  cash: number;
  total_portfolio_value: number;
  realized_pnl: number;
  unrealized_pnl: number;
  last_scan: string | null;
  max_entries: number | null;
  position_cap: number;
  selection_mode?: 'fixed' | 'multi' | 'regime_auto';
  fixed_strategy_id?: string | null;
  product_type?: 'MIS' | 'CNC';
  kill_switch?: TrialKillSwitch;
  risk_config?: TrialRiskConfig;
  strategy_configs?: Record<string, TrialStrategyConfig>;
  decision_log_count?: number;
  candidates: TrialCandidate[];
  positions: TrialPosition[];
  strategies?: TrialStrategy[];
  review_sessions?: string[];
}

export const TRIAL_KEY = ['paper-auto-trial'] as const;
export const TRIAL_PATH = '/paper/auto-trial';

export const paperAutoTrialOptions = queryOptions({
  queryKey: TRIAL_KEY,
  queryFn: ({ signal }) => api.get<Trial>(TRIAL_PATH, { signal }),
  staleTime: 10_000,
  retry: false,
});

export const PAPER_TRIAL_STATUS: Record<string, string> = {
  paused: 'New entries paused',
  waiting: 'Waiting for the first scan',
  market_closed: 'NSE session closed',
  no_fresh_quotes: 'Waiting for fresh Upstox quotes',
  schedule_unavailable: 'NSE session schedule unavailable',
  warming_up: 'Collecting complete five-minute candles',
  scanning: 'Scanning the current session',
  entries_closed: 'Closing positions before the session ends',
  kill_switch_active: 'Emergency kill switch active — new entries blocked',
  persistence_suspended: 'Execution suspended — reconcile and resume required',
  scan_error: 'Scan failed. The server will retry.',
};

export const formatPaperModeLabel = (mode?: string): string => (
  mode === 'live' ? 'Paper active' : 'Shadow'
);

export function summarizeTrialModes(trial?: Trial) {
  const strategies = trial?.strategies ?? [];
  let paperActive = 0;
  let shadow = 0;
  for (const s of strategies) {
    if (s.mode === 'live') paperActive += 1;
    else shadow += 1;
  }
  const blocked = (trial?.candidates ?? []).filter(c => Boolean(c.rejection_reason)).length;
  return {
    paperActive,
    shadow,
    blocked,
    killSwitchActive: Boolean(trial?.kill_switch?.active),
    statusLabel: trial?.status ? (PAPER_TRIAL_STATUS[trial.status] ?? trial.status) : 'Unavailable',
  };
}

export const formatTrialTime = (value: string) => new Date(value).toLocaleString('en-IN', {
  timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short',
});

export function createTrialOrderIdempotencyKey(): string {
  const random = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
  return `ui-${random}`;
}

export interface SellTrialPositionInput {
  symbol: string;
  quantity: number;
  price: number;
  tag?: string;
  idempotencyKey?: string;
}

export function sellAutoTrialPosition(input: SellTrialPositionInput) {
  return api.post<{ status: string; position: TrialPosition; account?: Trial; duplicate?: boolean }>(
    '/paper/auto-trial/order',
    {
      symbol: input.symbol,
      side: 'SELL',
      quantity: input.quantity,
      price: input.price,
      tag: input.tag ?? 'Manual exit',
      idempotency_key: input.idempotencyKey ?? createTrialOrderIdempotencyKey(),
    },
  );
}

export function reconcileAndResumeAutoTrial() {
  return api.post<Trial>('/paper/auto-trial/reconcile-resume');
}

export function updateAutoTrialCapital(initialCapital: number) {
  return api.put<Trial>('/paper/auto-trial/capital', { initial_capital: initialCapital });
}

export function isPaperExecutionSuspendedMessage(message?: string | null): boolean {
  if (!message) return false;
  const lower = message.toLowerCase();
  return lower.includes('execution suspended') || lower.includes('reconcile and resume');
}

export function paperTradeActivity(trial?: Trial) {
  return (trial?.positions ?? []).flatMap(position => {
    const { id, symbol, quantity, created_at, closed_at, exit_price, exit_reason } = position;
    return [
      { id: id + '-entry', symbol, quantity, time: created_at, price: position.entry_price, kind: 'Paper buy filled' },
      { id: id + '-exit', symbol, quantity, time: closed_at, price: exit_price, kind: 'Paper position closed',
        reason: exit_reason, pnl: position.realized_pnl },
    ];
  }).flatMap(event => {
    const timestamp = Date.parse(event.time ?? '');
    return event.time && Number.isFinite(timestamp) ? [{ ...event, time: event.time, timestamp }] : [];
  }).sort((first, second) => second.timestamp - first.timestamp);
}
