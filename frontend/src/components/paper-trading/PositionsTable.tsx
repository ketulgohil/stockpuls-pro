import { formatStockSymbol } from '@/lib/stockSymbol';
import { PositionStateBadge, TradeModeBadge } from '@/features/trading/tradeLabels';
import { formatResearchPriceChange } from '@/features/research/format';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useState } from 'react';
import { Link } from 'react-router-dom';
import { VirtualizedTable, type Column } from '@/components/ui/virtualized-table';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { TrendingUp, TrendingDown, X, Inbox, Activity } from 'lucide-react';
import { cn, formatNumber } from '@/components/ui/cn';

export function PositionsTable() {
  const { positions: storedPositions, closePosition } = usePaperTradingStore();
  const quotes = useLiveQuotes(storedPositions.map(position => position.symbol));
  const positions = storedPositions.map(position => {
    const quote = quotes.data?.[position.symbol.toUpperCase()];
    const sign = position.type === 'LONG' ? 1 : -1;
    const mark = quote?.price ?? NaN;
    const pnl = (mark - position.entryPrice) * position.quantity * sign;
    return { ...position, currentPrice: mark, mtm: pnl, unrealizedPnl: pnl,
      dayChange: (quote?.change ?? NaN) * position.quantity * sign, dayChangePct: (quote?.changePercent ?? NaN) * sign };
  });
  const [closeFeedback, setCloseFeedback] = useState<{ error: boolean; message: string }>();
  const [pendingClose, setPendingClose] = useState<typeof positions[0] | null>(null);

  const totalMtm = positions.reduce((sum, p) => sum + p.mtm, 0);
  const totalDayChange = positions.reduce((sum, p) => sum + p.dayChange, 0);
  const totalDayChangePct = positions.length > 0
    ? positions.reduce((sum, p) => sum + (p.dayChange / (p.entryPrice * p.quantity)) * 100, 0) / positions.length
    : 0;

  const handleClose = (position: typeof positions[0]) => {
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

  const columns: Column<typeof positions[0]>[] = [
    { key: 'symbol', header: 'Symbol', width: 100, render: (pos) => <span className="font-semibold font-mono text-foreground">{formatStockSymbol(pos.symbol)}</span> },
    { key: 'name', header: 'Name', width: 180, render: (pos) => <span className="text-sm truncate max-w-[160px] text-muted-foreground">{pos.name}</span> },
    { key: 'type', header: 'Type', width: 70, render: (pos) => (
      <Badge variant={pos.type === 'LONG' ? 'success' : 'destructive'} size="sm" dot>{pos.type}</Badge>
    )},
    { key: 'quantity', header: 'Qty', width: 70, align: 'right', render: (pos) => <span className="font-mono text-sm text-foreground">{formatNumber(pos.quantity)}</span> },
    { key: 'entryPrice', header: 'Entry', width: 100, align: 'right', render: (pos) => <span className="font-mono text-sm text-muted-foreground">{formatQuotePrice(pos.entryPrice)}</span> },
    { key: 'currentPrice', header: 'Current', width: 100, align: 'right', render: (pos) => <span className="font-mono text-sm font-semibold text-foreground">{formatQuotePrice(pos.currentPrice)}</span> },
    { key: 'status', header: 'State', width: 90, render: () => <PositionStateBadge status="OPEN" /> },
    { key: 'unrealizedPnl', header: 'Unrealized P&L', width: 120, align: 'right', render: (pos) => <span className={cn('font-mono text-sm', pos.unrealizedPnl >= 0 ? 'text-bullish' : 'text-bearish')}>{formatResearchPriceChange(pos.unrealizedPnl)}</span> },
    { key: 'dayChange', header: 'Day Chg', width: 100, align: 'right', render: (pos) => <span className={cn('font-mono text-sm', pos.dayChange >= 0 ? 'text-bullish' : 'text-bearish')}>{formatResearchPriceChange(pos.dayChange)}</span> },
    { key: 'dayChangePct', header: 'Day %', width: 80, align: 'right', render: (pos) => <span className={cn('font-mono text-sm', pos.dayChangePct >= 0 ? 'text-bullish' : 'text-bearish')}>{formatQuoteChange(pos.dayChangePct)}</span> },
    { key: 'actions', header: 'Actions', width: 112, render: (pos) => (
      <div className="flex items-center gap-1">
        <Button asChild size="icon" variant="ghost" className="h-8 w-8">
          <Link to={`/chart?${new URLSearchParams({ symbol: pos.symbol, paperRisk: pos.id })}`} aria-label={`Measure risk and reward for ${formatStockSymbol(pos.symbol)}`}>
            <Activity className="h-4 w-4" aria-hidden="true" />
          </Link>
        </Button>
        <Button variant="ghost" size="icon" className="h-7 w-7 text-destructive hover:bg-destructive/10" disabled={quotes.isError || !Number.isFinite(pos.currentPrice)} onClick={() => handleClose(pos)} aria-label={`Close ${formatStockSymbol(pos.symbol)} position`}>
          <X className="h-3.5 w-3.5" />
        </Button>
      </div>
    )},
  ];

  return (
    <Card className="h-full flex flex-col card-base">
      <CardHeader className="p-4 pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base font-semibold flex items-center gap-2">
            <span>Paper positions</span>
            <Badge variant="default" size="sm">{positions.length}</Badge>
          </CardTitle>
          <div className="flex flex-wrap items-center gap-3 text-sm tabular-nums">
            <div className={cn('flex items-center gap-1', totalMtm >= 0 ? 'text-bullish' : 'text-bearish')}>
              {totalMtm >= 0 ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
              <span>Unrealized: {formatResearchPriceChange(totalMtm)}</span>
            </div>
            <div className={cn('flex items-center gap-1', totalDayChange >= 0 ? 'text-bullish' : 'text-bearish')}>
              <span>Day: {formatResearchPriceChange(totalDayChange)} ({formatQuoteChange(totalDayChangePct)})</span>
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <TradeModeBadge mode="paper" />
          <span className="text-xs text-muted-foreground">P&L before brokerage and taxes</span>
        </div>
        {closeFeedback && <p role={closeFeedback.error ? 'alert' : 'status'} className={cn('text-sm', closeFeedback.error ? 'text-destructive' : 'text-muted-foreground')}>{closeFeedback.message}</p>}
        {quotes.isError && <div className="flex flex-wrap items-center gap-2">
          <span role="status" className="text-sm text-warning">Position quotes unavailable.</span>
          <Button variant="outline" size="sm" onClick={() => void quotes.refetch()}>Retry quotes</Button>
        </div>}
      </CardHeader>
      <CardBody className="p-0 flex-1 min-h-0">
        {positions.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-muted-foreground p-8">
            <div className="h-12 w-12 rounded-full bg-muted flex items-center justify-center mb-3">
              <Inbox className="h-6 w-6 text-muted-foreground" />
            </div>
            <p className="text-sm font-medium text-foreground">No open positions</p>
            <p className="text-xs text-muted-foreground mt-1">Place an order from the Orders tab to begin simulation</p>
          </div>
        ) : (
          <VirtualizedTable
            items={positions}
            columns={columns}
            rowHeight={44}
            height={500}
            overscan={5}
          />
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