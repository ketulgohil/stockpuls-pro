import { formatStockSymbol } from '@/lib/stockSymbol';
import { TradeModeBadge } from '@/features/trading/tradeLabels';
import { formatResearchPriceChange } from '@/features/research/format';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { LivePrice } from '@/components/ui/LivePrice';
import {
  isPaperExecutionSuspendedMessage,
  paperAutoTrialOptions,
  reconcileAndResumeAutoTrial,
  sellAutoTrialPosition,
  TRIAL_KEY,
} from '@/features/trading/paperAutoTrial';
import { api, ApiError } from '@/api/client';

import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { TrendingUp, TrendingDown, X, Inbox, Activity, Zap, Pencil } from 'lucide-react';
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
  rawId?: string;
  strategyLabel?: string;
};

export function PositionsTable() {
  const queryClient = useQueryClient();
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
      rawId: position.id,
      strategyLabel: position.signal_source,
    };
  });

  const positions = [...autoPositions, ...manualPositions];
  const [closeFeedback, setCloseFeedback] = useState<{ error: boolean; message: string }>();
  const [pendingClose, setPendingClose] = useState<CombinedPosition | null>(null);
  const [editingPos, setEditingPos] = useState<CombinedPosition | null>(null);
  const [editSl, setEditSl] = useState('');
  const [editTarget, setEditTarget] = useState('');
  const [editError, setEditError] = useState<string | null>(null);

  const updateLevelsMutation = useMutation({
    mutationFn: ({ id, stop_loss, target }: { id: string; stop_loss: number; target: number }) =>
      api.patch(`/paper/auto-trial/positions/${encodeURIComponent(id)}`, { stop_loss, target }),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({ queryKey: TRIAL_KEY });
      const sym = editingPos ? formatStockSymbol(editingPos.symbol) : '';
      setEditingPos(null);
      setEditError(null);
      setCloseFeedback({
        error: false,
        message: `Updated ${sym} SL to ${formatQuotePrice(variables.stop_loss)} and Target to ${formatQuotePrice(variables.target)}.`,
      });
    },
    onError: (err: unknown) => {
      setEditError(err instanceof Error ? err.message : 'Failed to update SL / Target.');
    },
  });

  const openEditLevels = (pos: CombinedPosition) => {
    setEditError(null);
    setEditSl(pos.stopLoss != null ? String(pos.stopLoss) : '');
    setEditTarget(pos.target != null ? String(pos.target) : '');
    setEditingPos(pos);
  };

  const handleSaveLevels = (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingPos?.rawId) return;
    const sl = Number(editSl);
    const tgt = Number(editTarget);
    if (!Number.isFinite(sl) || sl <= 0 || !Number.isFinite(tgt) || tgt <= 0) {
      setEditError('Enter valid positive numbers for both Stop Loss and Target.');
      return;
    }
    if (editingPos.type === 'LONG' && sl >= tgt) {
      setEditError('For LONG positions, Stop Loss must be below Target.');
      return;
    }
    if (editingPos.type === 'SHORT' && sl <= tgt) {
      setEditError('For SHORT positions, Stop Loss must be above Target.');
      return;
    }
    setEditError(null);
    updateLevelsMutation.mutate({ id: editingPos.rawId, stop_loss: sl, target: tgt });
  };

  const totalMtm = positions.reduce((sum, p) => sum + (Number.isFinite(p.mtm) ? p.mtm : 0), 0);
  const totalDayChange = positions.reduce((sum, p) => sum + (Number.isFinite(p.dayChange) ? p.dayChange : 0), 0);
  const totalDayChangePct = positions.length > 0
    ? positions.reduce((sum, p) => {
        const pct = (p.dayChange / (p.entryPrice * p.quantity)) * 100;
        return sum + (Number.isFinite(pct) ? pct : 0);
      }, 0) / positions.length
    : 0;

  const sellAutoMutation = useMutation({
    mutationFn: ({ symbol, quantity, price }: { symbol: string; quantity: number; price: number }) =>
      sellAutoTrialPosition({ symbol, quantity, price, tag: 'Manual positions exit' }),
    onSuccess: (result, variables) => {
      if (result.account) {
        queryClient.setQueryData(TRIAL_KEY, result.account);
      }
      void queryClient.invalidateQueries({ queryKey: TRIAL_KEY });
      setCloseFeedback({
        error: false,
        message: `Sold ${variables.quantity} ${formatStockSymbol(variables.symbol)} paper position at ${formatQuotePrice(variables.price)}.`,
      });
    },
    onError: (err: unknown) => {
      const detail = err instanceof ApiError && err.details && typeof err.details === 'object' && 'detail' in err.details && typeof err.details.detail === 'string'
        ? err.details.detail
        : 'Could not sell auto paper position. Please retry.';
      setCloseFeedback({ error: true, message: detail });
    },
  });

  const isAutoSuspended =
    autoTrial.data?.status === 'persistence_suspended'
    || autoTrial.data?.execution_suspended === true
    || isPaperExecutionSuspendedMessage(closeFeedback?.message);

  const resumeAutoMutation = useMutation({
    mutationFn: () => reconcileAndResumeAutoTrial(),
    onSuccess: (account) => {
      if (account) {
        queryClient.setQueryData(TRIAL_KEY, account);
      }
      void queryClient.invalidateQueries({ queryKey: TRIAL_KEY });
      setCloseFeedback({
        error: false,
        message: 'Paper execution reconciled and resumed. You can now sell positions.',
      });
    },
    onError: (err: unknown) => {
      const detail = err instanceof ApiError && err.details && typeof err.details === 'object' && 'detail' in err.details && typeof err.details.detail === 'string'
        ? err.details.detail
        : 'Could not reconcile and resume paper execution. Check operator API key.';
      setCloseFeedback({ error: true, message: detail });
    },
  });

  const handleClose = (position: CombinedPosition) => {
    setCloseFeedback(undefined);
    setPendingClose(position);
  };

  const confirmClose = () => {
    if (!pendingClose) return;
    const target = pendingClose;
    setPendingClose(null);
    if (target.source === 'auto') {
      const mark = quotes.isError
        ? target.currentPrice
        : quotes.data?.[target.symbol.toUpperCase()]?.price ?? target.currentPrice;
      if (!mark || !Number.isFinite(mark) || mark <= 0) {
        setCloseFeedback({ error: true, message: 'A current quote is unavailable. Retry before selling the paper position.' });
        return;
      }
      sellAutoMutation.mutate({ symbol: target.symbol, quantity: target.quantity, price: mark });
      return;
    }
    const mark = quotes.isError ? undefined : quotes.data?.[target.symbol.toUpperCase()]?.price;
    if (!mark || !Number.isFinite(mark)) {
      setCloseFeedback({ error: true, message: 'A current quote is unavailable. Retry before closing the paper position.' });
      return;
    }
    closePosition(target.symbol, mark);
    setCloseFeedback({ error: false, message: `${formatStockSymbol(target.symbol)} paper position closed at ${formatQuotePrice(mark)}.` });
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
        {isAutoSuspended && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-2 mt-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-xs">
            <span className="text-warning">Paper execution is suspended. Reconcile &amp; resume to enable manual sells.</span>
            <Button
              variant="outline"
              size="sm"
              className="h-7 px-2.5 text-xs"
              disabled={resumeAutoMutation.isPending}
              onClick={() => resumeAutoMutation.mutate()}
            >
              {resumeAutoMutation.isPending ? 'Resuming…' : 'Reconcile & Resume'}
            </Button>
          </div>
        )}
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
          <>
            {/* Desktop compact table — fits inside viewport without horizontal scroll */}
            <div className="hidden md:block w-full">
              <table className="w-full text-sm border-collapse">
                <thead>
                  <tr className="border-b border-border/60 bg-muted/20 text-xs font-medium text-muted-foreground">
                    <th scope="col" className="px-3 py-2.5 text-left">Position</th>
                    <th scope="col" className="px-2 py-2.5 text-right whitespace-nowrap">Qty</th>
                    <th scope="col" className="px-2 py-2.5 text-right whitespace-nowrap">Entry</th>
                    <th scope="col" className="px-2 py-2.5 text-right whitespace-nowrap">Current</th>
                    <th scope="col" className="px-2 py-2.5 text-right whitespace-nowrap">SL</th>
                    <th scope="col" className="px-2 py-2.5 text-right whitespace-nowrap">Target</th>
                    <th scope="col" className="px-2 py-2.5 text-right whitespace-nowrap">Unrealized P&L</th>
                    <th scope="col" className="px-2 py-2.5 text-right whitespace-nowrap">Day</th>
                    <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {positions.map((pos) => (
                    <tr key={pos.id} className="hover:bg-muted/20 transition-colors">
                      <td className="px-3 py-2.5 align-middle min-w-0 max-w-[230px]">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-semibold font-mono text-foreground">{formatStockSymbol(pos.symbol)}</span>
                          <Badge variant={pos.type === 'LONG' ? 'success' : 'destructive'} size="sm" dot>{pos.type}</Badge>
                          {pos.source === 'auto' && <Badge variant="info" size="sm">Auto</Badge>}
                        </div>
                        <p className="text-xs text-muted-foreground truncate mt-0.5" title={pos.name}>{pos.name}</p>
                      </td>
                      <td className="px-2 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap text-foreground">
                        {formatNumber(pos.quantity)}
                      </td>
                      <td className="px-2 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap text-muted-foreground">
                        {formatQuotePrice(pos.entryPrice)}
                      </td>
                      <td className="px-2 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap font-semibold text-foreground">
                        <LivePrice value={pos.currentPrice} />
                      </td>
                      <td className="px-2 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap text-bearish/90">
                        {pos.stopLoss != null ? formatQuotePrice(pos.stopLoss) : '—'}
                      </td>
                      <td className="px-2 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap text-bullish/90">
                        {pos.target != null ? formatQuotePrice(pos.target) : '—'}
                      </td>
                      <td className={cn('px-2 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap font-medium', pos.unrealizedPnl >= 0 ? 'text-bullish' : 'text-bearish')}>
                        <LivePrice value={pos.unrealizedPnl} format={v => formatResearchPriceChange(v ?? 0)} />
                      </td>
                      <td className={cn('px-2 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap text-xs', pos.dayChange >= 0 ? 'text-bullish' : 'text-bearish')}>
                        <div><LivePrice value={pos.dayChange} format={v => formatResearchPriceChange(v ?? 0)} /></div>
                        <div className="opacity-80">{formatQuoteChange(pos.dayChangePct)}</div>
                      </td>
                      <td className="px-3 py-2.5 align-middle text-right whitespace-nowrap">
                        <div className="inline-flex items-center justify-end gap-0.5">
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
                            <>
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-7 w-7 text-foreground hover:bg-muted"
                                onClick={() => openEditLevels(pos)}
                                aria-label={`Edit stop loss and target for ${formatStockSymbol(pos.symbol)}`}
                                title="Edit SL / Target"
                              >
                                <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                              </Button>
                              <Button asChild size="icon" variant="ghost" className="h-7 w-7 text-primary hover:bg-primary/10">
                                <Link to="/paper-trading/auto-trade" aria-label={`Manage ${formatStockSymbol(pos.symbol)} in Auto Trade`} title="Manage in Auto Trade">
                                  <Zap className="h-3.5 w-3.5" aria-hidden="true" />
                                </Link>
                              </Button>
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-7 w-7 text-destructive hover:bg-destructive/10"
                                disabled={sellAutoMutation.isPending || !Number.isFinite(pos.currentPrice) || pos.currentPrice <= 0}
                                onClick={() => handleClose(pos)}
                                aria-label={`Sell ${formatStockSymbol(pos.symbol)} paper position`}
                                title="Sell position"
                              >
                                <X className="h-3.5 w-3.5" aria-hidden="true" />
                              </Button>
                            </>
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

            {/* Mobile stacked cards — zero horizontal scroll */}
            <ul className="md:hidden divide-y divide-border/50" aria-label="Open paper positions">
              {positions.map((pos) => (
                <li key={pos.id} className="p-3.5 space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-semibold font-mono text-sm text-foreground">{formatStockSymbol(pos.symbol)}</span>
                        <Badge variant={pos.type === 'LONG' ? 'success' : 'destructive'} size="sm" dot>{pos.type}</Badge>
                        {pos.source === 'auto' && <Badge variant="info" size="sm">Auto</Badge>}
                      </div>
                      <p className="text-xs text-muted-foreground truncate mt-0.5" title={pos.name}>{pos.name}</p>
                    </div>
                    <div className="text-right shrink-0 font-mono tabular-nums">
                      <div className={cn('text-sm font-semibold', pos.unrealizedPnl >= 0 ? 'text-bullish' : 'text-bearish')}>
                        <LivePrice value={pos.unrealizedPnl} format={v => formatResearchPriceChange(v ?? 0)} />
                      </div>
                      <div className={cn('text-xs', pos.dayChangePct >= 0 ? 'text-bullish' : 'text-bearish')}>
                        Day {formatQuoteChange(pos.dayChangePct)}
                      </div>
                    </div>
                  </div>

                  <dl className="grid grid-cols-3 gap-2 text-xs font-mono tabular-nums bg-muted/20 rounded-md px-2.5 py-2">
                    <div>
                      <dt className="font-sans text-[11px] text-muted-foreground">Qty</dt>
                      <dd className="text-foreground font-medium">{formatNumber(pos.quantity)}</dd>
                    </div>
                    <div>
                      <dt className="font-sans text-[11px] text-muted-foreground">Entry</dt>
                      <dd className="text-muted-foreground">{formatQuotePrice(pos.entryPrice)}</dd>
                    </div>
                    <div className="text-right">
                      <dt className="font-sans text-[11px] text-muted-foreground">Current</dt>
                      <dd className="text-foreground font-semibold"><LivePrice value={pos.currentPrice} /></dd>
                    </div>
                    <div>
                      <dt className="font-sans text-[11px] text-muted-foreground">Stop Loss</dt>
                      <dd className="text-bearish/90">{pos.stopLoss != null ? formatQuotePrice(pos.stopLoss) : '—'}</dd>
                    </div>
                    <div>
                      <dt className="font-sans text-[11px] text-muted-foreground">Target</dt>
                      <dd className="text-bullish/90">{pos.target != null ? formatQuotePrice(pos.target) : '—'}</dd>
                    </div>
                    <div className="text-right">
                      <dt className="font-sans text-[11px] text-muted-foreground">Day Chg</dt>
                      <dd className={pos.dayChange >= 0 ? 'text-bullish' : 'text-bearish'}>
                        <LivePrice value={pos.dayChange} format={v => formatResearchPriceChange(v ?? 0)} />
                      </dd>
                    </div>
                  </dl>

                  <div className="flex items-center justify-end gap-1.5">
                    <Button asChild size="sm" variant="outline" className="h-7 px-2.5 text-xs">
                      <Link
                        to={pos.source === 'auto' ? `/chart?${new URLSearchParams({ symbol: pos.symbol })}` : `/chart?${new URLSearchParams({ symbol: pos.symbol, paperRisk: pos.id })}`}
                      >
                        <Activity className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
                        Chart
                      </Link>
                    </Button>
                    {pos.source === 'auto' ? (
                      <>
                        <Button
                          variant="outline"
                          size="sm"
                          className="h-7 px-2.5 text-xs"
                          onClick={() => openEditLevels(pos)}
                        >
                          <Pencil className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
                          SL / Target
                        </Button>
                        <Button asChild size="sm" variant="ghost" className="h-7 px-2 text-xs text-primary">
                          <Link to="/paper-trading/auto-trade" aria-label={`Manage ${formatStockSymbol(pos.symbol)} in Auto Trade`}>
                            <Zap className="h-3.5 w-3.5" aria-hidden="true" />
                          </Link>
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          className="h-7 px-2.5 text-xs text-destructive"
                          disabled={sellAutoMutation.isPending || !Number.isFinite(pos.currentPrice) || pos.currentPrice <= 0}
                          onClick={() => handleClose(pos)}
                          aria-label={`Sell ${formatStockSymbol(pos.symbol)} paper position`}
                        >
                          <X className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
                          Sell
                        </Button>
                      </>
                    ) : (
                      <Button
                        variant="outline"
                        size="sm"
                        className="h-7 px-2.5 text-xs text-destructive"
                        disabled={quotes.isError || !Number.isFinite(pos.currentPrice)}
                        onClick={() => handleClose(pos)}
                      >
                        <X className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
                        Close
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </>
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
      {editingPos && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="edit-levels-title"
          onClick={() => !updateLevelsMutation.isPending && setEditingPos(null)}
        >
          <Card className="w-full max-w-sm shadow-xl" onClick={e => e.stopPropagation()}>
            <CardHeader className="pb-3 border-b border-border/60">
              <CardTitle id="edit-levels-title" className="text-base font-semibold">
                Edit SL / Target · {formatStockSymbol(editingPos.symbol)}
              </CardTitle>
              <p className="text-xs text-muted-foreground mt-1 font-mono tabular-nums">
                {editingPos.quantity} qty · Entry {formatQuotePrice(editingPos.entryPrice)} · Mark <LivePrice value={editingPos.currentPrice} />
              </p>
            </CardHeader>
            <CardBody className="pt-4">
              <form onSubmit={handleSaveLevels} noValidate className="space-y-4">
                <div className="space-y-1.5">
                  <label htmlFor="edit-sl-input" className="text-xs font-medium text-muted-foreground">
                    Stop Loss (₹)
                  </label>
                  <Input
                    id="edit-sl-input"
                    type="number"
                    step="any"
                    min="0.01"
                    inputMode="decimal"
                    value={editSl}
                    onChange={e => setEditSl(e.target.value)}
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="edit-target-input" className="text-xs font-medium text-muted-foreground">
                    Target (₹)
                  </label>
                  <Input
                    id="edit-target-input"
                    type="number"
                    step="any"
                    min="0.01"
                    inputMode="decimal"
                    value={editTarget}
                    onChange={e => setEditTarget(e.target.value)}
                    required
                  />
                </div>
                {editError && (
                  <p role="alert" className="text-xs text-destructive">{editError}</p>
                )}
                <div className="flex items-center justify-end gap-2 pt-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={updateLevelsMutation.isPending}
                    onClick={() => setEditingPos(null)}
                  >
                    Cancel
                  </Button>
                  <Button type="submit" size="sm" disabled={updateLevelsMutation.isPending}>
                    {updateLevelsMutation.isPending ? 'Saving…' : 'Save'}
                  </Button>
                </div>
              </form>
            </CardBody>
          </Card>
        </div>
      )}
    </Card>
  );
}