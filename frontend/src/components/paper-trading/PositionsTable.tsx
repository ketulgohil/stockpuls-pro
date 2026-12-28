import { formatStockSymbol } from '@/lib/stockSymbol';
import { PositionStateBadge, TradeModeBadge } from '@/features/trading/tradeLabels';
import { formatResearchPriceChange } from '@/features/research/format';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { LivePrice } from '@/components/ui/LivePrice';
import { paperAutoTrialOptions } from '@/features/trading/paperAutoTrial';
import { ApiError } from '@/api/client';

import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { TrendingUp, TrendingDown, X, Inbox, Activity, Zap } from 'lucide-react';
import { cn, formatNumber } from '@/components/ui/cn';

type CombinedPosition = {
  id: string;
  symbol: string;
  name: string;
  type: 'LONG' | 'SHORT';
  quantity: number;
  entryPrice: number;
  currentPrice: number;
  stopLoss?: number;
  target?: number;
  mtm: number;
  unrealizedPnl: number;
  dayChange: number;
  dayChangePct: number;
  source: 'manual' | 'auto';
  strategyLabel?: string;
};

export function PositionsTable() {
  const { positions: storedPositions, closePosition } = usePaperTradingStore();
  const autoTrial = useQuery({
    ...paperAutoTrialOptions,
    refetchInterval: query => query.state.error instanceof ApiError && query.state.error.status === 401 ? false : 5000,
  });
  const openAutoPositions = (autoTrial.data?.positions ?? []).filter(position => position.status === 'OPEN');
  const allSymbols = Array.from(new Set([
    ...storedPositions.map(position => position.symbol),
    ...openAutoPositions.map(position => position.symbol),
  ]));
  const quotes = useLiveQuotes(allSymbols, true);

  const manualPositions: CombinedPosition[] = storedPositions.map(position => {
    const quote = quotes.data?.[position.symbol.toUpperCase()];
    const sign = position.type === 'LONG' ? 1 : -1;
    const mark = quote?.price ?? NaN;
    const pnl = (mark - position.entryPrice) * position.quantity * sign;
    return {
      id: position.id,
      symbol: position.symbol,
      name: position.name,
      type: position.type,
      quantity: position.quantity,
      entryPrice: position.entryPrice,
      currentPrice: mark,
      mtm: pnl,
      unrealizedPnl: pnl,
      dayChange: (quote?.change ?? NaN) * position.quantity * sign,
      dayChangePct: (quote?.changePercent ?? NaN) * sign,
      source: 'manual',
    };
  });

  const autoPositions: CombinedPosition[] = openAutoPositions.map(position => {
    const quote = quotes.data?.[position.symbol.toUpperCase()];
    const mark = quote?.price ?? position.current_price;
    const pnl = Number.isFinite(mark) ? (mark - position.entry_price) * position.quantity : position.unrealized_pnl;
    return {
      id: `auto-${position.id}`,
      symbol: position.symbol,
      name: position.signal_source,
      type: 'LONG',
      quantity: position.quantity,
      entryPrice: position.entry_price,
      currentPrice: mark,
      stopLoss: Number.isFinite(position.stop_loss) ? position.stop_loss : undefined,
      target: Number.isFinite(position.target) ? position.target : undefined,
      mtm: pnl,
      unrealizedPnl: pnl,
      dayChange: (quote?.change ?? 0) * position.quantity,
      dayChangePct: quote?.changePercent ?? 0,
      source: 'auto',
      strategyLabel: position.signal_source,
    };
  });

  const positions = [...autoPositions, ...manualPositions];
  const [closeFeedback, setCloseFeedback] = useState<{ error: boolean; message: string }>();
  const [pendingClose, setPendingClose] = useState<CombinedPosition | null>(null);

  const totalMtm = positions.reduce((sum, p) => sum + (Number.isFinite(p.mtm) ? p.mtm : 0), 0);
  const totalDayChange = positions.reduce((sum, p) => sum + (Number.isFinite(p.dayChange) ? p.dayChange : 0), 0);
  const totalDayChangePct = positions.length > 0
    ? positions.reduce((sum, p) => {
        const pct = (p.dayChange / (p.entryPrice * p.quantity)) * 100;
        return sum + (Number.isFinite(pct) ? pct : 0);
      }, 0) / positions.length
    : 0;

  const handleClose = (position: CombinedPosition) => {
    if (position.source !== 'manual') return;
    setCloseFeedback(undefined);
    setPendingClose(position);
  };

  const confirmClose = () => {
    if (pendingClose) {
      const mark = quotes.isError ? undefined : quotes.data?.[pendingClose.symbol.toUpperCase()]?.price;
      setPendingClose(null);
      if (!mark || !Number.isFinite(mark)) {
        setCloseFeedback({ error: true, message: 'A current quote is unavailable. Retry before closing the paper position.' });
        return;
      }
      closePosition(pendingClose.symbol, mark);
      setCloseFeedback({ error: false, message: `${formatStockSymbol(pendingClose.symbol)} paper position closed at ${formatQuotePrice(mark)}.` });
    }
  };

  const autoNeedsKey = autoTrial.error instanceof ApiError && autoTrial.error.status === 401;

  return (
    <Card className="h-full flex flex-col card-base">
      <CardHeader className="p-4 pb-3 border-b border-border/60">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base font-semibold flex items-center gap-2">
            <span>Paper positions</span>
            <Badge variant="default" size="sm">{positions.length}</Badge>
            {autoPositions.length > 0 && (
              <Badge variant="info" size="sm">{autoPositions.length} auto</Badge>
            )}
          </CardTitle>
          <div className="flex flex-wrap items-center gap-4 text-sm font-mono tabular-nums">
            <div className={cn('flex items-center gap-1 whitespace-nowrap', totalMtm >= 0 ? 'text-bullish' : 'text-bearish')}>
              {totalMtm >= 0 ? <TrendingUp className="h-3.5 w-3.5" /> : <TrendingDown className="h-3.5 w-3.5" />}
              <span className="font-sans text-xs text-muted-foreground mr-0.5">Unrealized</span>
              <span>{formatResearchPriceChange(totalMtm)}</span>
            </div>
            <div className={cn('flex items-center gap-1 whitespace-nowrap', totalDayChange >= 0 ? 'text-bullish' : 'text-bearish')}>
              <span className="font-sans text-xs text-muted-foreground mr-0.5">Day</span>
              <span>{formatResearchPriceChange(totalDayChange)} ({formatQuoteChange(totalDayChangePct)})</span>
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 mt-1">
          <TradeModeBadge mode="paper" />
          <span className="text-xs text-muted-foreground">P&L before brokerage and taxes</span>
          {autoNeedsKey && (
            <Link to="/paper-trading/auto-trade" className="text-xs text-primary underline">
              Connect Auto Trade to view live auto positions
            </Link>
          )}
        </div>
        {closeFeedback && <p role={closeFeedback.error ? 'alert' : 'status'} className={cn('text-sm mt-1', closeFeedback.error ? 'text-destructive' : 'text-muted-foreground')}>{closeFeedback.message}</p>}
        {quotes.isError && <div className="flex flex-wrap items-center gap-2 mt-1">
          <span role="status" className="text-sm text-warning">Position quotes unavailable.</span>
          <Button variant="outline" size="sm" onClick={() => void quotes.refetch()}>Retry quotes</Button>
        </div>}
      </CardHeader>
      <CardBody className="p-0 flex-1 min-h-0 overflow-auto">
        {positions.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-muted-foreground p-8">
            <div className="h-12 w-12 rounded-full bg-muted flex items-center justify-center mb-3">
              <Inbox className="h-6 w-6 text-muted-foreground" />
            </div>
            <p className="text-sm font-medium text-foreground">No open positions</p>
            <p className="text-xs text-muted-foreground mt-1">Place an order from the Orders tab to begin simulation</p>
          </div>
        ) : (
          <div className="w-full overflow-x-auto">
            <table className="w-full text-sm border-collapse">
              <thead>
                <tr className="border-b border-border/60 bg-muted/20 text-xs font-medium text-muted-foreground">
                  <th scope="col" className="px-4 py-2.5 text-left whitespace-nowrap">Symbol</th>
                  <th scope="col" className="px-4 py-2.5 text-left whitespace-nowrap">Source / Strategy</th>
                  <th scope="col" className="px-3 py-2.5 text-left whitespace-nowrap">Type</th>
                  <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Qty</th>
                  <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Entry</th>
                  <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Current</th>
                  <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">SL</th>
                  <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Target</th>
                  <th scope="col" className="px-3 py-2.5 text-center whitespace-nowrap">State</th>
                  <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Unrealized P&L</th>
                  <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Day Chg</th>
                  <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Day %</th>
                  <th scope="col" className="px-4 py-2.5 text-right whitespace-nowrap">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {positions.map((pos) => (
                  <tr key={pos.id} className="hover:bg-muted/20 transition-colors">
                    <td className="px-4 py-3 align-middle whitespace-nowrap">
                      <span className="font-semibold font-mono text-foreground">{formatStockSymbol(pos.symbol)}</span>
                    </td>
                    <td className="px-4 py-3 align-middle">
                      <div className="flex items-center gap-2 whitespace-nowrap">
                        {pos.source === 'auto' && <Badge variant="info" size="sm">Auto</Badge>}
                        <span className="text-sm text-muted-foreground" title={pos.name}>{pos.name}</span>
                      </div>
                    </td>
                    <td className="px-3 py-3 align-middle whitespace-nowrap">
                      <Badge variant={pos.type === 'LONG' ? 'success' : 'destructive'} size="sm" dot>{pos.type}</Badge>
                    </td>
                    <td className="px-3 py-3 align-middle text-right font-mono tabular-nums whitespace-nowrap text-foreground">
                      {formatNumber(pos.quantity)}
                    </td>
                    <td className="px-3 py-3 align-middle text-right font-mono tabular-nums whitespace-nowrap text-muted-foreground">
                      {formatQuotePrice(pos.entryPrice)}
                    </td>
                    <td className="px-3 py-3 align-middle text-right font-mono tabular-nums whitespace-nowrap font-semibold text-foreground">
                      <LivePrice value={pos.currentPrice} />
                    </td>
                    <td className="px-3 py-3 align-middle text-right font-mono tabular-nums whitespace-nowrap text-bearish/90">
                      {pos.stopLoss != null ? formatQuotePrice(pos.stopLoss) : '—'}
                    </td>
                    <td className="px-3 py-3 align-middle text-right font-mono tabular-nums whitespace-nowrap text-bullish/90">
                      {pos.target != null ? formatQuotePrice(pos.target) : '—'}
                    </td>
                    <td className="px-3 py-3 align-middle text-center whitespace-nowrap">
                      <PositionStateBadge status="OPEN" />
                    </td>
                    <td className={cn('px-3 py-3 align-middle text-right font-mono tabular-nums whitespace-nowrap font-medium', pos.unrealizedPnl >= 0 ? 'text-bullish' : 'text-bearish')}>
                      <LivePrice value={pos.unrealizedPnl} format={v => formatResearchPriceChange(v ?? 0)} />
                    </td>
                    <td className={cn('px-3 py-3 align-middle text-right font-mono tabular-nums whitespace-nowrap', pos.dayChange >= 0 ? 'text-bullish' : 'text-bearish')}>
                      <LivePrice value={pos.dayChange} format={v => formatResearchPriceChange(v ?? 0)} />
                    </td>
                    <td className={cn('px-3 py-3 align-middle text-right font-mono tabular-nums whitespace-nowrap', pos.dayChangePct >= 0 ? 'text-bullish' : 'text-bearish')}>
                      {formatQuoteChange(pos.dayChangePct)}
                    </td>
                    <td className="px-4 py-3 align-middle text-right whitespace-nowrap">
                      <div className="inline-flex items-center justify-end gap-1">
                        <Button asChild size="icon" variant="ghost" className="h-7 w-7">
                          <Link
                            to={pos.source === 'auto' ? `/chart?${new URLSearchParams({ symbol: pos.symbol })}` : `/chart?${new URLSearchParams({ symbol: pos.symbol, paperRisk: pos.id })}`}
                            aria-label={`Measure risk and reward for ${formatStockSymbol(pos.symbol)}`}
                            title="Open chart"
                          >
                            <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                          </Link>
                        </Button>
                        {pos.source === 'auto' ? (
                          <Button asChild size="icon" variant="ghost" className="h-7 w-7 text-primary hover:bg-primary/10">
                            <Link to="/paper-trading/auto-trade" aria-label={`Manage ${formatStockSymbol(pos.symbol)} in Auto Trade`} title="Manage in Auto Trade">
                              <Zap className="h-3.5 w-3.5" aria-hidden="true" />
                            </Link>
                          </Button>
                        ) : (
                          <Button
                            variant="ghost"
                            size="icon"
                            className="h-7 w-7 text-destructive hover:bg-destructive/10"
                            disabled={quotes.isError || !Number.isFinite(pos.currentPrice)}
                            onClick={() => handleClose(pos)}
                            aria-label={`Close ${formatStockSymbol(pos.symbol)} position`}
                            title="Close position"
                          >
                            <X className="h-3.5 w-3.5" />
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardBody>
      <ConfirmDialog
        open={pendingClose !== null}
        title={pendingClose ? `Close ${formatStockSymbol(pendingClose.symbol)} paper position?` : 'Close paper position?'}
        description={
          pendingClose
            ? `This will exit the ${pendingClose.type} position of ${formatNumber(pendingClose.quantity)} shares using the latest available quote.`
            : undefined
        }
        confirmLabel="Close paper position"
        destructive
        onConfirm={confirmClose}
        onCancel={() => setPendingClose(null)}
      />
    </Card>
  );
}