import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { BookOpen, RefreshCw } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { openGlobalApiKeyModal } from '@/components/layout/GlobalApiKeyButton';

export interface JournalDaySummary {
  account_id: string;
  session_day: string | null;
  total_events: number;
  entries: number;
  exits: number;
  shadows: number;
  rejections: number;
  rejections_by_reason: Record<string, number>;
  total_fees: number | null;
  total_net_pnl: number | null;
}

function inrOrDash(value: number | null): string {
  if (value === null || value === undefined) return '—';
  return `₹${Number(value).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

export function JournalSummaryPanel({ accountId = 'auto_trial' }: { accountId?: string }) {
  const [sessionDay, setSessionDay] = useState('');

  const query = useQuery<JournalDaySummary>({
    queryKey: ['journal-summary', accountId, sessionDay],
    queryFn: ({ signal }) =>
      api.get<JournalDaySummary>('/paper/journal/summary', {
        params: {
          account_id: accountId,
          ...(sessionDay ? { session_day: sessionDay } : {}),
        },
        signal,
      }),
    retry: false,
    staleTime: 15_000,
  });

  const needsKey = query.error instanceof ApiError && query.error.status === 401;
  const data = query.data;
  const reasons = data ? Object.entries(data.rejections_by_reason || {}) : [];

  return (
    <Card className="card-dashboard" aria-label="Journal Daily Summary">
      <CardHeader className="flex flex-wrap items-center justify-between gap-3 px-4 pb-2">
        <CardTitle className="flex items-center gap-2 text-base font-semibold">
          <BookOpen className="h-4 w-4 text-primary" aria-hidden="true" />
          Decision Summary
          <span className="text-[11px] font-normal text-muted-foreground">({accountId})</span>
        </CardTitle>
        <div className="flex flex-wrap items-center gap-2">
          <div className="w-40">
            <Input
              aria-label="Journal session date"
              type="date"
              value={sessionDay}
              onChange={event => setSessionDay(event.target.value)}
              className="h-8 text-xs"
            />
          </div>
          {sessionDay && (
            <Button size="sm" variant="ghost" onClick={() => setSessionDay('')}>
              All days
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={() => void query.refetch()} disabled={query.isFetching}>
            <RefreshCw className={query.isFetching ? 'h-3.5 w-3.5 animate-spin' : 'h-3.5 w-3.5'} aria-hidden="true" />
            Refresh
          </Button>
        </div>
      </CardHeader>

      <CardBody className="space-y-3 px-4 pb-4 text-sm">
        {query.isPending && <p role="status" className="text-muted-foreground">Loading journal summary…</p>}

        {needsKey && (
          <div className="flex flex-wrap items-center gap-2 text-warning" role="status">
            <span>Connect your StockPulse API key to view journal summaries.</span>
            <Button size="sm" variant="outline" onClick={() => openGlobalApiKeyModal()}>
              Connect API key
            </Button>
          </div>
        )}

        {query.isError && !needsKey && (
          <p role="alert" className="text-warning">Could not load journal summary.</p>
        )}

        {data && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Entries</div>
                <div className="font-mono text-sm font-semibold">{data.entries}</div>
              </div>
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Exits</div>
                <div className="font-mono text-sm font-semibold">{data.exits}</div>
              </div>
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Shadows</div>
                <div className="font-mono text-sm font-semibold">{data.shadows}</div>
              </div>
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Rejections</div>
                <div className="font-mono text-sm font-semibold">{data.rejections}</div>
              </div>
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Net P&L</div>
                <div className="font-mono text-sm font-semibold">{inrOrDash(data.total_net_pnl)}</div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
              <span>Total events: <strong className="text-foreground">{data.total_events}</strong></span>
              <span>Fees: <strong className="text-foreground">{inrOrDash(data.total_fees)}</strong></span>
            </div>

            {reasons.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-muted-foreground">Rejection mix:</span>
                {reasons.map(([reason, count]) => (
                  <Badge key={reason} variant="warning">
                    {reason.replaceAll('_', ' ')}: {count}
                  </Badge>
                ))}
              </div>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
