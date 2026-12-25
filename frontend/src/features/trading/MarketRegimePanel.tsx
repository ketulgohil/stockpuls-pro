import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Activity, RefreshCw } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { openGlobalApiKeyModal } from '@/components/layout/GlobalApiKeyButton';

export interface RegimeSnapshot {
  regime: string;
  heuristic_score?: number;
  confidence?: number;
  classifier_version?: string;
  scope?: string;
  instrument_id?: string | null;
  timeframe?: string | null;
  as_of?: string | null;
  trend_strength?: string;
  volatility_state?: string;
  data_quality?: string;
  missing_features?: string[];
  reasons?: string[];
  eligible_strategy_ids?: string[];
  blocked_reasons?: Array<{ strategy_id: string; reason: string }>;
}

const REGIME_TONE: Record<string, 'bullish' | 'bearish' | 'warning' | 'neutral'> = {
  STRONG_BULLISH_TREND: 'bullish',
  HIGH_VOL_BREAKOUT: 'bullish',
  STRONG_BEARISH_TREND: 'bearish',
  HIGH_VOLATILITY: 'warning',
  CONFLICTING: 'warning',
  SIDEWAYS: 'neutral',
  LOW_VOL_CONSOLIDATION: 'neutral',
  INSUFFICIENT_DATA: 'neutral',
};

function humanize(value?: string | null): string {
  return value ? value.replaceAll('_', ' ') : '—';
}

interface MarketRegimePanelProps {
  defaultSymbol?: string;
  defaultTimeframe?: string;
}

export function MarketRegimePanel({
  defaultSymbol = 'RELIANCE',
  defaultTimeframe = '5m',
}: MarketRegimePanelProps) {
  const [draftSymbol, setDraftSymbol] = useState(defaultSymbol.toUpperCase());
  const [symbol, setSymbol] = useState(defaultSymbol.toUpperCase());
  const timeframe = defaultTimeframe;

  const query = useQuery<RegimeSnapshot>({
    queryKey: ['market-regime', symbol, timeframe],
    queryFn: ({ signal }) =>
      api.get<RegimeSnapshot>('/paper/auto-trial/regime', {
        params: { symbol, timeframe },
        signal,
      }),
    retry: false,
    staleTime: 30_000,
  });

  const needsKey = query.error instanceof ApiError && query.error.status === 401;
  const data = query.data;
  const tone = data ? REGIME_TONE[data.regime] ?? 'neutral' : 'neutral';
  const scorePct = data ? Math.round(((data.heuristic_score ?? data.confidence ?? 0) * 100)) : 0;

  return (
    <Card className="card-dashboard" aria-label="Market Regime Engine">
      <CardHeader className="flex flex-wrap items-center justify-between gap-3 px-4 pb-2">
        <CardTitle className="flex items-center gap-2 text-base font-semibold">
          <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
          Market Regime
          {data?.classifier_version && (
            <span className="text-[11px] font-normal text-muted-foreground">({data.classifier_version})</span>
          )}
        </CardTitle>
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={event => {
            event.preventDefault();
            const clean = draftSymbol.trim().toUpperCase();
            if (clean) setSymbol(clean);
          }}
        >
          <div className="w-32">
            <Input
              aria-label="Regime symbol"
              value={draftSymbol}
              onChange={event => setDraftSymbol(event.target.value.toUpperCase())}
              placeholder="RELIANCE"
              className="h-8 text-xs"
            />
          </div>
          <Button type="submit" size="sm" variant="outline" disabled={query.isFetching}>
            <RefreshCw className={query.isFetching ? 'h-3.5 w-3.5 animate-spin' : 'h-3.5 w-3.5'} aria-hidden="true" />
            Check
          </Button>
        </form>
      </CardHeader>

      <CardBody className="space-y-3 px-4 pb-4 text-sm">
        {query.isPending && <p role="status" className="text-muted-foreground">Checking regime for {symbol}…</p>}

        {needsKey && (
          <div className="flex flex-wrap items-center gap-2 text-warning" role="status">
            <span>Connect your StockPulse API key to view live regime classification.</span>
            <Button size="sm" variant="outline" onClick={() => openGlobalApiKeyModal()}>
              Connect API key
            </Button>
          </div>
        )}

        {query.isError && !needsKey && (
          <p role="alert" className="text-warning">Could not load regime snapshot for {symbol}.</p>
        )}

        {data && (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={tone === 'bullish' ? 'success' : tone === 'bearish' ? 'destructive' : tone === 'warning' ? 'warning' : 'default'}>
                {humanize(data.regime)}
              </Badge>
              <span className="text-xs text-muted-foreground">
                {data.instrument_id ?? symbol} · {data.timeframe ?? timeframe} · {data.scope ?? 'instrument'}
              </span>
              <span className="text-xs text-muted-foreground">
                Score: <strong>{scorePct}%</strong> (heuristic, uncalibrated)
              </span>
              <span className="text-xs text-muted-foreground">
                Data: <strong>{data.data_quality ?? 'unknown'}</strong>
              </span>
            </div>

            <div className="flex flex-wrap gap-4 text-xs text-muted-foreground">
              <span>Trend: <strong className="text-foreground">{humanize(data.trend_strength)}</strong></span>
              <span>Volatility: <strong className="text-foreground">{humanize(data.volatility_state)}</strong></span>
              {data.as_of && <span>As of: <strong className="text-foreground">{data.as_of}</strong></span>}
            </div>

            {data.reasons && data.reasons.length > 0 && (
              <ul className="list-disc pl-5 text-xs text-muted-foreground">
                {data.reasons.map((reason, idx) => (
                  <li key={idx}>{reason}</li>
                ))}
              </ul>
            )}

            <div className="flex flex-wrap gap-4 pt-1 text-xs">
              <span>
                Approved eligible:{' '}
                <strong>{data.eligible_strategy_ids?.length ? data.eligible_strategy_ids.join(', ') : 'None'}</strong>
              </span>
              {data.blocked_reasons && data.blocked_reasons.length > 0 && (
                <span className="text-muted-foreground">
                  Blocked (needs approval): {data.blocked_reasons.map(b => b.strategy_id).join(', ')}
                </span>
              )}
            </div>

            {data.missing_features && data.missing_features.length > 0 && (
              <p className="text-[11px] text-muted-foreground">
                Missing inputs: {data.missing_features.join(', ')}
              </p>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
