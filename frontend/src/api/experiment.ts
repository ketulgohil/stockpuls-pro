import { api, getEnv } from './client';

interface Status {
  mode: string;
  strategy_version: string;
  session: { date: string };
  live: { label: string; reason: string };
  worker: { last_heartbeat_at: string | null };
  symbols_covered: number;
  symbols_expected: number;
  depth_coverage: Record<string, number>;
  last_scan_at: string | null;
  next_scan_at: string | null;
  quote_age_seconds: number | null;
  metrics: Record<string, number>;
  alerts: { at: string; detail: string; severity: string }[];
}

interface Order {
  symbol: string;
  side: string;
  quantity: number;
  order_id: string;
  filled_quantity: number;
  reason: string;
}

interface Fill {
  symbol: string;
  side: string;
  quantity: number;
  price: number;
  value: number;
  fees: number;
  position_id: string;
  decision_id: string;
  filled_at: string;
  detail: { realized_pnl: number; exit_reason?: string; trigger_price?: number };
}

interface Decision {
  decision_id: string;
  symbol: string;
  at: string;
  bar_start: string;
  bar_end: string | null;
  kind: string;
  reason: string;
  checks: Record<string, boolean>;
  indicators: Record<string, number | null>;
  sizing: { quantity?: number; risk_per_share?: number; budget?: number; estimated_cost?: number };
}

interface Position {
  symbol: string;
  quantity: number;
  entry_price: number;
  last_price: number;
  last_price_age_seconds: number;
  stop: number;
  target: number;
  current_risk: number;
  unrealized_pnl_net: number;
  time_held_seconds: number;
}

interface Controls {
  controls: { paused_entries: boolean; flatten_locked: boolean };
  history: { id: number; at: string; operator: string; reason: string; control: string; value: number }[];
}

interface Performance {
  metrics: Record<string, number | null>;
  equity_curve: { at: string; equity: number; drawdown_pct: number }[];
  benchmark?: { nifty50_return_pct: number | null };
}

interface SessionReview {
  mode: string;
  sessions: number;
  clean_sessions: number;
  required_sessions: number;
  closed_trades: number;
  required_trades: number;
  recent: { date: string; depth: number; scans: number; longest_gap_seconds: number; issues: string[] }[];
}

async function read<T>(path: string, signal: AbortSignal) {
  return (await api.get<{ data: T }>(`/experiment/${path}`, { signal })).data;
}

export async function loadExperiment(filters: string, signal: AbortSignal) {
  const [status, portfolio, session, performance, controls, review] = await Promise.all([
    read<Status>('status', signal),
    read<{ initialized: boolean; positions: Position[] }>('portfolio', signal),
    read<{ fills: Fill[]; decisions: Decision[]; pending_orders: Order[] }>('today', signal),
    read<Performance>(`performance?${filters}`, signal),
    read<Controls>('controls', signal),
    read<SessionReview | null>('review', signal),
  ]);
  return { status, portfolio, session, performance, controls, review };
}

export type ExperimentData = Awaited<ReturnType<typeof loadExperiment>>;

export function changeControl(flatten: boolean, enabled: boolean, operator: string, reason: string) {
  return api.post(`/experiment/controls/${flatten ? 'flatten-lock' : 'pause-entries'}`, {
    operator, reason, [flatten ? 'locked' : 'paused']: enabled,
  });
}

export function exportUrl(dataset: string) {
  return `${getEnv().VITE_API_URL.replace(/\/$/, '')}/experiment/export?dataset=${dataset}`;
}
