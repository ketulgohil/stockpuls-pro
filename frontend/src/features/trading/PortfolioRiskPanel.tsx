import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ShieldAlert, RefreshCw } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { openGlobalApiKeyModal } from '@/components/layout/GlobalApiKeyButton';

export interface PortfolioRiskSummary {
  account_id: string;
  as_of?: string | null;
  free_cash: number;
  total_equity: number;
  gross_exposure: number;
  net_exposure: number;
  utilization_pct: number;
  open_positions_count: number;
  planned_stop_risk: number;
  planned_stop_note?: string;
  high_water_equity: number;
  high_water_equity_persisted: boolean;
  high_water_equity_legacy_initialized: boolean;
  equity_high_water_mark_at?: string | null;
  drawdown_amount: number;
  drawdown_pct: number;
  instrument_exposure: Record<string, number>;
  sector_exposure: Record<string, number>;
  missing_marks: string[];
  missing_stops: string[];
  unknown_sector_symbols: string[];
  stale_marks?: string[];
  mark_data_quality?: {
    status: 'available' | 'unavailable';
    missing_symbols?: string[];
    invalid_symbols?: string[];
    stale_symbols?: string[];
    missing_timestamp_symbols?: string[];
    future_symbols?: string[];
    reasons?: string[];
  };
  sector_data_quality?: {
    status: 'available' | 'unavailable';
    unknown_symbols?: string[];
  };
  correlation?: {
    status: 'available' | 'unavailable';
    reason?: string;
    observation_count?: number;
    pairs?: Array<{
      symbols: string[];
      correlation: number;
      observation_count: number;
    }>;
  };
  portfolio_data_quality?: {
    status: 'available' | 'degraded' | 'unavailable';
    reasons?: string[];
  };
  limits: {
    max_capital_utilization_pct: number;
    max_exposure_per_instrument_pct: number;
    max_total_drawdown_pct: number;
  };
  limit_breaches: string[];
}

function inr(value: number): string {
  return `₹${Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

function readable(value: string): string {
  return value.replaceAll('_', ' ');
}

function uniqueSymbols(...groups: Array<string[] | undefined>): string[] {
  return [...new Set(groups.flatMap(group => group ?? []))];
}

export function PortfolioRiskPanel({ defaultAccount = 'auto_trial' }: { defaultAccount?: 'auto_trial' | 'manual_desk' }) {
  const [accountId, setAccountId] = useState<'auto_trial' | 'manual_desk'>(defaultAccount);

  const query = useQuery<PortfolioRiskSummary>({
    queryKey: ['portfolio-risk-summary', accountId],
    queryFn: ({ signal }) =>
      api.get<PortfolioRiskSummary>('/paper/risk-summary', {
        params: { account_id: accountId },
        signal,
      }),
    retry: false,
    staleTime: 15_000,
  });

  const needsKey = query.error instanceof ApiError && query.error.status === 401;
  const data = query.data;
  const markQuality = data?.mark_data_quality;
  const missingMarkSymbols = data
    ? uniqueSymbols(data.missing_marks, markQuality?.missing_symbols)
    : [];
  const invalidMarkSymbols = markQuality?.invalid_symbols ?? [];
  const staleMarkSymbols = data
    ? uniqueSymbols(data.stale_marks, markQuality?.stale_symbols)
    : [];
  const missingTimestampSymbols = markQuality?.missing_timestamp_symbols ?? [];
  const futureMarkSymbols = markQuality?.future_symbols ?? [];
  const markQualityReasons = markQuality?.reasons ?? [];

  return (
    <Card className="card-dashboard" aria-label="Portfolio Risk Intelligence">
      <CardHeader className="flex flex-wrap items-center justify-between gap-3 px-4 pb-2">
        <CardTitle className="flex items-center gap-2 text-base font-semibold">
          <ShieldAlert className="h-4 w-4 text-primary" aria-hidden="true" />
          Portfolio Risk
        </CardTitle>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-md border border-border p-0.5 text-xs" role="group" aria-label="Paper account selector">
            <button
              type="button"
              onClick={() => setAccountId('auto_trial')}
              className={`rounded px-2 py-1 ${accountId === 'auto_trial' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}
            >
              Auto Trial
            </button>
            <button
              type="button"
              onClick={() => setAccountId('manual_desk')}
              className={`rounded px-2 py-1 ${accountId === 'manual_desk' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}
            >
              Manual Desk
            </button>
          </div>
          <Button size="sm" variant="outline" onClick={() => void query.refetch()} disabled={query.isFetching}>
            <RefreshCw className={query.isFetching ? 'h-3.5 w-3.5 animate-spin' : 'h-3.5 w-3.5'} aria-hidden="true" />
            Refresh
          </Button>
        </div>
      </CardHeader>

      <CardBody className="space-y-3 px-4 pb-4 text-sm">
        {query.isPending && <p role="status" className="text-muted-foreground">Loading risk summary…</p>}

        {needsKey && (
          <div className="flex flex-wrap items-center gap-2 text-warning" role="status">
            <span>Connect your StockPulse API key to view paper account risk metrics.</span>
            <Button size="sm" variant="outline" onClick={() => openGlobalApiKeyModal()}>
              Connect API key
            </Button>
          </div>
        )}

        {query.isError && !needsKey && (
          <p role="alert" className="text-warning">Could not load risk summary.</p>
        )}

        {data && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Total Equity</div>
                <div className="font-mono text-sm font-semibold">{inr(data.total_equity)}</div>
              </div>
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Free Cash</div>
                <div className="font-mono text-sm font-semibold">{inr(data.free_cash)}</div>
              </div>
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Utilization</div>
                <div className="font-mono text-sm font-semibold">
                  {data.utilization_pct.toFixed(1)}% <span className="text-[11px] font-normal text-muted-foreground">/ {data.limits.max_capital_utilization_pct}%</span>
                </div>
              </div>
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">Drawdown</div>
                <div className="font-mono text-sm font-semibold">
                  {data.drawdown_pct.toFixed(2)}% <span className="text-[11px] font-normal text-muted-foreground">({inr(data.drawdown_amount)})</span>
                </div>
              </div>
              <div className="rounded border border-border/60 bg-muted/20 p-2.5">
                <div className="text-[11px] text-muted-foreground">High-water mark</div>
                <div className="font-mono text-sm font-semibold">{inr(data.high_water_equity)}</div>
                <div className="mt-1 text-[11px] text-muted-foreground">
                  {data.high_water_equity_legacy_initialized ? 'HWM legacy-initialized' : data.high_water_equity_persisted ? 'HWM persisted' : 'HWM persistence unavailable'}
                  {data.equity_high_water_mark_at && <span> · Persisted at {data.equity_high_water_mark_at}</span>}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
              <span>Gross exposure: <strong className="text-foreground">{inr(data.gross_exposure)}</strong></span>
              <span>Open positions: <strong className="text-foreground">{data.open_positions_count}</strong></span>
              <span>Planned stop risk: <strong className="text-foreground">{inr(data.planned_stop_risk)}</strong></span>
            </div>

            {data.limit_breaches.length > 0 ? (
              <div className="flex flex-wrap items-center gap-1.5" role="alert" aria-label="Blocking portfolio risk breaches">
                {data.limit_breaches.map(breach => (
                  <Badge key={breach} variant="destructive">{breach.replaceAll('_', ' ')}</Badge>
                ))}
              </div>
            ) : (
              <Badge variant="success">Within configured risk limits</Badge>
            )}

            {data.portfolio_data_quality && data.portfolio_data_quality.status !== 'available' && (
              <Badge variant="warning">Data quality {data.portfolio_data_quality.status}</Badge>
            )}

            <div className="grid gap-3 sm:grid-cols-3">
              <section aria-labelledby="mark-quality-heading" className="rounded border border-border/60 p-2.5">
                <h4 id="mark-quality-heading" className="text-xs font-semibold">Mark quality</h4>
                {markQuality?.status === 'unavailable' || missingMarkSymbols.length > 0 || invalidMarkSymbols.length > 0 || staleMarkSymbols.length > 0 || missingTimestampSymbols.length > 0 || futureMarkSymbols.length > 0 ? (
                  <div className="mt-1 space-y-1 text-xs text-warning" role="status">
                    {markQuality?.status === 'unavailable' && <div>Mark quality unavailable</div>}
                    {staleMarkSymbols.length > 0 && <div>Stale marks: {staleMarkSymbols.join(', ')}</div>}
                    {missingMarkSymbols.length > 0 && <div>Missing live marks: {missingMarkSymbols.join(', ')}</div>}
                    {invalidMarkSymbols.length > 0 && <div>Invalid marks: {invalidMarkSymbols.join(', ')}</div>}
                    {missingTimestampSymbols.length > 0 && <div>Missing mark timestamps: {missingTimestampSymbols.join(', ')}</div>}
                    {futureMarkSymbols.length > 0 && <div>Future marks: {futureMarkSymbols.join(', ')}</div>}
                    {markQualityReasons.length > 0 && <div>Reasons: {markQualityReasons.map(readable).join(', ')}</div>}
                  </div>
                ) : (
                  <div className="mt-1 text-xs text-muted-foreground" role="status">Mark quality available</div>
                )}
              </section>

              <section aria-labelledby="sector-exposure-heading" className="rounded border border-border/60 p-2.5">
                <h4 id="sector-exposure-heading" className="text-xs font-semibold">Sector exposure</h4>
                <div className="mt-1 space-y-1 text-xs">
                  {Object.entries(data.sector_exposure).map(([sector, exposure]) => (
                    <div key={sector} className="flex justify-between gap-2">
                      <span>{sector}</span><span className="font-mono">{inr(exposure)}</span>
                    </div>
                  ))}
                  {(data.unknown_sector_symbols.length > 0 || data.sector_data_quality?.status === 'unavailable') && (
                    <div className="text-warning" role="status">
                      Unknown sector: {(data.sector_data_quality?.unknown_symbols ?? data.unknown_sector_symbols).join(', ')}
                    </div>
                  )}
                </div>
              </section>

              <section aria-labelledby="correlation-heading" className="rounded border border-border/60 p-2.5">
                <h4 id="correlation-heading" className="text-xs font-semibold">Correlation</h4>
                {data.correlation?.status === 'available' ? (
                  <div className="mt-1 space-y-1 text-xs">
                    <div>{data.correlation.observation_count ?? 0} observations</div>
                    {data.correlation.pairs?.map(pair => (
                      <div key={pair.symbols.join('-')}>
                        {pair.symbols.join(' / ')}: <span className="font-mono">{pair.correlation.toFixed(2)}</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="mt-1 text-xs text-warning" role="status">
                    Correlation unavailable{data.correlation?.reason ? `: ${readable(data.correlation.reason)}` : ''}
                  </div>
                )}
              </section>
            </div>

            {data.missing_stops.length > 0 && (
              <div className="text-xs text-warning" role="status">
                Missing stops: {data.missing_stops.join(', ')}
              </div>
            )}

            {data.planned_stop_note && (
              <p className="text-[11px] text-muted-foreground">{data.planned_stop_note}</p>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
