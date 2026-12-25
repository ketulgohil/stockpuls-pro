import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { cn } from '@/components/ui/cn';
import { Tooltip } from '@/components/ui/tooltip';

export type MarketStatusCode = 'OPEN' | 'PRE_MARKET' | 'AFTER_HOURS' | 'HOLIDAY' | 'CLOSED';

export interface MarketStatusResponse {
  status: MarketStatusCode;
  isOpen: boolean;
  message: string;
  holidayName?: string | null;
  nextOpen?: string | null;
  calendarExpired?: boolean;
  currentTime: string;
  marketOpen: string;
  marketClose: string;
}

const STATUS_STYLES: Record<
  MarketStatusCode,
  { dot: string; badge: string; label: string; shortLabel: string; pulse?: boolean }
> = {
  OPEN: {
    dot: 'bg-bullish',
    badge: 'border-bullish/30 bg-bullish/10 text-bullish',
    label: 'Market Open',
    shortLabel: 'Open',
    pulse: true,
  },
  PRE_MARKET: {
    dot: 'bg-warning',
    badge: 'border-warning/30 bg-warning/10 text-warning',
    label: 'Pre-Market',
    shortLabel: 'Pre',
  },
  HOLIDAY: {
    dot: 'bg-bearish',
    badge: 'border-bearish/30 bg-bearish/10 text-bearish',
    label: 'Market Off',
    shortLabel: 'Off',
  },
  AFTER_HOURS: {
    dot: 'bg-muted-foreground',
    badge: 'border-border/60 bg-muted/40 text-muted-foreground',
    label: 'Market Closed',
    shortLabel: 'Closed',
  },
  CLOSED: {
    dot: 'bg-muted-foreground',
    badge: 'border-border/60 bg-muted/40 text-muted-foreground',
    label: 'Market Off',
    shortLabel: 'Off',
  },
};

export function useMarketStatus() {
  return useQuery<MarketStatusResponse>({
    queryKey: ['market-status'],
    queryFn: () => api.get<MarketStatusResponse>('/more/market-status'),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: 1,
  });
}

export function MarketStatusBadge() {
  const { data, isPending, isError } = useMarketStatus();

  if (isPending || isError || !data) {
    return null;
  }

  const style = STATUS_STYLES[data.status] ?? STATUS_STYLES.CLOSED;
  const holidaySuffix = data.status === 'HOLIDAY' && data.holidayName ? ` · ${data.holidayName}` : '';
  const tooltipText = [
    data.message,
    data.nextOpen ? `Next open: ${data.nextOpen}` : null,
    `Hours: ${data.marketOpen} – ${data.marketClose}`,
    data.currentTime,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <Tooltip content={tooltipText} side="bottom">
      <div
        role="status"
        aria-live="polite"
        aria-label={`${data.message}${data.nextOpen ? `. Next open: ${data.nextOpen}` : ''}`}
        className={cn(
          'inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap select-none',
          style.badge
        )}
      >
        <span className="relative flex h-2 w-2 shrink-0" aria-hidden="true">
          {style.pulse && (
            <span className={cn('absolute inline-flex h-full w-full animate-ping rounded-full opacity-60', style.dot)} />
          )}
          <span className={cn('relative inline-flex h-2 w-2 rounded-full', style.dot)} />
        </span>
        <span className="sm:hidden">{style.shortLabel}</span>
        <span className="hidden sm:inline">
          {style.label}
          {holidaySuffix && <span className="hidden md:inline opacity-80">{holidaySuffix}</span>}
        </span>
      </div>
    </Tooltip>
  );
}
