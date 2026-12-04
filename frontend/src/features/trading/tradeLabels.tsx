import { Badge } from '@/components/ui/badge';
import type { OrderStatus } from '@/api/endpoints';

const ORDER_STATES = {
  PENDING: { label: 'Pending', variant: 'warning' },
  OPEN: { label: 'Open', variant: 'info' },
  FILLED: { label: 'Filled', variant: 'success' },
  PARTIAL: { label: 'Partially filled', variant: 'warning' },
  CANCELLED: { label: 'Cancelled', variant: 'default' },
  REJECTED: { label: 'Rejected', variant: 'destructive' },
} as const satisfies Record<OrderStatus, { label: string; variant: string }>;

const POSITION_STATES = {
  OPEN: { label: 'Open', variant: 'info' },
  CLOSED: { label: 'Closed', variant: 'default' },
} as const;

const MODES = {
  paper: 'Paper simulation',
  sample: 'Sample workflow',
  backtest: 'Sample backtest',
  marked: 'Market-marked holdings',
} as const;

export function TradeModeBadge({ mode }: { mode: keyof typeof MODES }) {
  return <Badge variant="info" size="sm">{MODES[mode]}</Badge>;
}

export function OrderStateBadge({ status }: { status: string }) {
  const state = Object.hasOwn(ORDER_STATES, status) ? ORDER_STATES[status as OrderStatus] : undefined;
  return <Badge variant={state?.variant ?? 'default'} size="sm">{state?.label ?? 'Unknown order state'}</Badge>;
}

export function PositionStateBadge({ status }: { status: string }) {
  const state = Object.hasOwn(POSITION_STATES, status) ? POSITION_STATES[status as keyof typeof POSITION_STATES] : undefined;
  return <Badge variant={state?.variant ?? 'default'} size="sm">{state?.label ?? 'Unknown position state'}</Badge>;
}
