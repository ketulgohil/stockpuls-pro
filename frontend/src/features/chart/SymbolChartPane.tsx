import { formatStockSymbol } from '@/lib/stockSymbol';
import { useQuery } from '@tanstack/react-query';
import type { IChartApi } from 'lightweight-charts';
import { Button } from '@/components/ui/button';
import { formatQuotePrice } from '@/api/liveQuotes';
import { ComparisonPane } from './ComparisonPane';
import { chartHistoryOptions } from './history';
import type { PaneCrosshair } from './paneCrosshair';
import { RESOLUTIONS, type ChartBar, type Resolution } from './workspace';

interface Props {
  symbol: string;
  resolution: Resolution;
  main: IChartApi;
  timeline: ChartBar[];
  crosshair: PaneCrosshair;
  theme: 'dark' | 'light';
  quote?: number;
  onRemove: () => void;
  onPromote: () => void;
}

export function SymbolChartPane({ symbol, resolution, main, timeline, crosshair, theme, quote, onRemove, onPromote }: Props) {
  const history = useQuery(chartHistoryOptions(symbol, resolution));
  const actions = <div className="flex flex-wrap items-center gap-1">
    <span aria-label={`Last price for ${formatStockSymbol(symbol)}`} className="font-mono">{formatQuotePrice(quote)}</span>
    <Button size="sm" variant="ghost" aria-label={`Open ${formatStockSymbol(symbol)} as main chart`} onClick={onPromote}>Set as main</Button>
    <Button size="sm" variant="ghost" aria-label={`Remove ${formatStockSymbol(symbol)} pane`} onClick={onRemove}>Remove</Button>
  </div>;
  if (!history.data?.candles.length) {
    return <section aria-label={`${formatStockSymbol(symbol)} price pane`} className="min-w-0 rounded-md border border-border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-1 border-b px-2 text-xs">
        <span className="font-semibold">{formatStockSymbol(symbol)} · {RESOLUTIONS[resolution].label}</span>{actions}
      </div>
      <div className="flex h-56 items-center justify-center gap-2 p-2 text-sm" role="status">
        {history.isPending ? 'Loading price history…' : history.isError ? 'Price history unavailable' : 'No candles for this interval'}
        {!history.isPending && <Button size="sm" variant="outline" onClick={() => void history.refetch()}>Retry {formatStockSymbol(symbol)}</Button>}
      </div>
    </section>;
  }
  return <ComparisonPane symbol={symbol} main={main} timeline={timeline} comparison={history.data.candles}
    crosshair={crosshair} kind="candles" theme={theme} quote={quote} actions={actions} />;
}
