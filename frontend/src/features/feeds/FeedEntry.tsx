import { formatStockSymbol } from '@/lib/stockSymbol';
import type { ReactNode } from 'react';
import { Badge, type BadgeProps } from '@/components/ui/badge';

const IST_DATE_TIME = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

// eslint-disable-next-line react-refresh/only-export-components
export function formatFeedTime(value: string | number) {
  const timestamp = typeof value === 'number' ? value : Date.parse(value);
  return Number.isFinite(timestamp) ? `${IST_DATE_TIME.format(timestamp)} IST` : 'Time unavailable';
}

export function FeedTime({ value }: { value: string | null | undefined }) {
  return value && Number.isFinite(Date.parse(value))
    ? <time dateTime={value}>{formatFeedTime(value)}</time> : <span>Time unavailable</span>;
}

export function FeedStatus({ children, variant = 'default' }: { children: ReactNode; variant?: BadgeProps['variant'] }) {
  return <Badge variant={variant} size="sm">{children}</Badge>;
}

export function FeedEntry({ instrument, title, reason, metadata, status, actions, children }: {
  instrument?: string;
  title: ReactNode;
  reason?: ReactNode;
  metadata?: ReactNode;
  status?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <article className="feed-entry">
      {instrument && <p className="feed-instrument">{formatStockSymbol(instrument)}</p>}
      <h2 className="text-base font-semibold text-foreground">{title}</h2>
      {reason && <p className="text-sm leading-relaxed text-muted-foreground">{reason}</p>}
      {(metadata || status) && <div className="feed-meta">
        {metadata && <div className="feed-meta-details">{metadata}</div>}
        {status && <div className="flex min-w-0 flex-wrap items-center gap-2">{status}</div>}
      </div>}
      {children}
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </article>
  );
}
