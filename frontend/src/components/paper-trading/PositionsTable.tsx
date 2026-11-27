'use client';

import { VirtualizedTable, type Column } from '@/components/ui/virtualized-table';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { TrendingUp, TrendingDown, X, Inbox } from 'lucide-react';
import { cn, formatCurrency, formatNumber } from '@/components/ui/cn';

export function PositionsTable() {
  const { positions, closePosition } = usePaperTradingStore();

  const totalMtm = positions.reduce((sum, p) => sum + p.mtm, 0);
  const totalDayChange = positions.reduce((sum, p) => sum + p.dayChange, 0);
  const totalDayChangePct = positions.length > 0
    ? positions.reduce((sum, p) => sum + (p.dayChange / (p.entryPrice * p.quantity)) * 100, 0) / positions.length
    : 0;

  const handleClose = (position: typeof positions[0]) => {
    if (confirm(`Close ${position.symbol} position at ₹${position.currentPrice.toFixed(2)}?`)) {
      closePosition(position.symbol, position.currentPrice);
    }
  };

  const columns: Column<typeof positions[0]>[] = [
    { key: 'symbol', header: 'Symbol', width: 100, render: (pos) => <span className="font-semibold font-mono text-foreground">{pos.symbol}</span> },
    { key: 'name', header: 'Name', width: 180, render: (pos) => <span className="text-sm truncate max-w-[160px] text-muted-foreground">{pos.name}</span> },
    { key: 'type', header: 'Type', width: 70, render: (pos) => (
      <Badge variant={pos.type === 'LONG' ? 'success' : 'destructive'} size="sm" dot>{pos.type}</Badge>
    )},
    { key: 'quantity', header: 'Qty', width: 70, render: (pos) => <span className="font-mono text-sm text-foreground">{formatNumber(pos.quantity)}</span> },
    { key: 'entryPrice', header: 'Entry', width: 100, render: (pos) => <span className="font-mono text-sm text-muted-foreground">₹{pos.entryPrice.toFixed(2)}</span> },
    { key: 'currentPrice', header: 'Current', width: 100, render: (pos) => <span className="font-mono text-sm font-semibold text-foreground">₹{pos.currentPrice.toFixed(2)}</span> },
    { key: 'mtm', header: 'MTM', width: 100, render: (pos) => <span className={cn('font-mono text-sm font-semibold', pos.mtm >= 0 ? 'text-bullish' : 'text-bearish')}>{pos.mtm >= 0 ? '+' : ''}{formatCurrency(pos.mtm)}</span> },
    { key: 'unrealizedPnl', header: 'Unrealized P&L', width: 120, render: (pos) => <span className={cn('font-mono text-sm', pos.unrealizedPnl >= 0 ? 'text-bullish' : 'text-bearish')}>{pos.unrealizedPnl >= 0 ? '+' : ''}{formatCurrency(pos.unrealizedPnl)}</span> },
    { key: 'dayChange', header: 'Day Chg', width: 100, render: (pos) => <span className={cn('font-mono text-sm', pos.dayChange >= 0 ? 'text-bullish' : 'text-bearish')}>{pos.dayChange >= 0 ? '+' : ''}{formatCurrency(pos.dayChange)}</span> },
    { key: 'dayChangePct', header: 'Day %', width: 80, render: (pos) => <span className={cn('font-mono text-sm', pos.dayChangePct >= 0 ? 'text-bullish' : 'text-bearish')}>{pos.dayChangePct >= 0 ? '+' : ''}{pos.dayChangePct.toFixed(2)}%</span> },
    { key: 'actions', header: '', width: 60, render: (pos) => (
      <Button variant="ghost" size="icon" className="h-7 w-7 text-destructive hover:bg-destructive/10" onClick={() => handleClose(pos)} aria-label={`Close ${pos.symbol} position`}>
        <X className="h-3.5 w-3.5" />
      </Button>
    )},
  ];

  return (
    <Card className="h-full flex flex-col card-base">
      <CardHeader className="p-4 pb-2">
        <div className="flex items-center justify-between">
          <CardTitle className="text-base font-semibold flex items-center gap-2">
            <span>Positions</span>
            <Badge variant="default" size="sm">{positions.length}</Badge>
          </CardTitle>
          <div className="flex items-center gap-4 text-sm font-mono">
            <div className={cn('flex items-center gap-1', totalMtm >= 0 ? 'text-bullish' : 'text-bearish')}>
              {totalMtm >= 0 ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
              <span>MTM: {formatCurrency(totalMtm)}</span>
            </div>
            <div className={cn('flex items-center gap-1', totalDayChange >= 0 ? 'text-bullish' : 'text-bearish')}>
              <span>Day: {formatCurrency(totalDayChange)} ({totalDayChangePct >= 0 ? '+' : ''}{totalDayChangePct.toFixed(2)}%)</span>
            </div>
          </div>
        </div>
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
    </Card>
  );
}