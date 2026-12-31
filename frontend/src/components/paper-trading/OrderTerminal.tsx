import { formatStockSymbol } from '@/lib/stockSymbol';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { OrderStateBadge, TradeModeBadge } from '@/features/trading/tradeLabels';
import { useOrdersStore } from '@/stores/paper-trading/useOrdersStore';
import { useCapitalStore } from '@/stores/paper-trading/useCapitalStore';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { paperAutoTrialOptions } from '@/features/trading/paperAutoTrial';

import * as React from 'react';
import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, type SelectOption } from '@/components/ui/select';
import { Card, CardHeader, CardTitle, CardBody, CardFooter } from '@/components/ui/card';
import { Separator } from '@/components/ui/separator';
import { Search, TrendingDown } from 'lucide-react';
import { cn } from '@/components/ui/cn';

const FALLBACK_ORDER_SYMBOLS = [
  { symbol: 'RELIANCE', name: 'Reliance Industries' },
  { symbol: 'TCS', name: 'Tata Consultancy' },
  { symbol: 'HDFCBANK', name: 'HDFC Bank' },
  { symbol: 'INFY', name: 'Infosys' },
  { symbol: 'ICICIBANK', name: 'ICICI Bank' },
  { symbol: 'SBIN', name: 'State Bank of India' },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel' },
  { symbol: 'ITC', name: 'ITC Ltd' },
  { symbol: 'LT', name: 'Larsen & Toubro' },
  { symbol: 'AXISBANK', name: 'Axis Bank' },
  { symbol: 'KOTAKBANK', name: 'Kotak Mahindra Bank' },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance' },
  { symbol: 'ASIANPAINT', name: 'Asian Paints' },
  { symbol: 'MARUTI', name: 'Maruti Suzuki' },
  { symbol: 'SUNPHARMA', name: 'Sun Pharma' },
];

const orderSchema = z.object({
  symbol: z.string().trim().min(1, 'Select a supported symbol'),
  side: z.enum(['BUY', 'SELL']),
  type: z.enum(['MARKET', 'LIMIT', 'SL', 'SL-M']),
  quantity: z.number({ invalid_type_error: 'Enter a valid quantity', required_error: 'Enter quantity' }).int().min(1, 'Quantity must be at least 1'),
  price: z.number().optional(),
  triggerPrice: z.number().optional(),
  stopLoss: z.number().optional(),
  target: z.number().optional(),
  tag: z.string().optional(),
}).superRefine((data, context) => {
  if ((data.type === 'LIMIT' || data.type === 'SL') && (data.price === undefined || data.price < 0.01)) {
    context.addIssue({ code: 'custom', path: ['price'], message: 'Enter a limit price.' });
  }
  if ((data.type === 'SL' || data.type === 'SL-M') && (data.triggerPrice === undefined || data.triggerPrice < 0.01)) {
    context.addIssue({ code: 'custom', path: ['triggerPrice'], message: 'Enter a trigger price.' });
  }
  if (data.stopLoss !== undefined && data.stopLoss <= 0) {
    context.addIssue({ code: 'custom', path: ['stopLoss'], message: 'Stop loss must be positive.' });
  }
  if (data.target !== undefined && data.target <= 0) {
    context.addIssue({ code: 'custom', path: ['target'], message: 'Target must be positive.' });
  }
});

type OrderFormData = z.infer<typeof orderSchema>;
type ReviewedOrder = Parameters<ReturnType<typeof useOrdersStore.getState>['addOrder']>[0] & {
  stopLoss?: number;
  target?: number;
};

function createOrderIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  const random = Math.random().toString(36).slice(2, 12);
  return `paper-order-${Date.now().toString(36)}-${random}`;
}

function orderRequestSignature(order: ReviewedOrder): string {
  return JSON.stringify({
    symbol: order.symbol,
    side: order.side,
    type: order.type,
    quantity: order.quantity,
    price: order.price,
    triggerPrice: order.triggerPrice ?? null,
    stopLoss: order.side === 'BUY' ? (order.stopLoss ?? order.triggerPrice) ?? null : null,
    target: order.side === 'BUY' ? order.target ?? null : null,
    tag: order.tag ?? null,
  });
}

const SIDE_OPTIONS: SelectOption[] = [
  { value: 'BUY', label: 'Buy' },
  { value: 'SELL', label: 'Sell' },
];

const TYPE_OPTIONS: SelectOption[] = [
  { value: 'MARKET', label: 'Market' },
  { value: 'LIMIT', label: 'Limit' },
  { value: 'SL', label: 'Stop Loss' },
  { value: 'SL-M', label: 'Stop Loss Market' },
];

export function OrderTerminal() {
  const { data: apiStocks } = useQuery({
    queryKey: ['order-terminal-symbols'],
    queryFn: async () => {
      const rows = await api.get<Array<{ symbol: string; name?: string }>>('/api/stocks');
      return (Array.isArray(rows) ? rows : []).map(item => {
        const clean = formatStockSymbol(item.symbol);
        return { symbol: clean, name: item.name || clean };
      });
    },
    staleTime: 5 * 60 * 1000,
  });
  const ORDER_SYMBOLS = React.useMemo(
    () => (apiStocks && apiStocks.length > 0 ? apiStocks : FALLBACK_ORDER_SYMBOLS),
    [apiStocks],
  );
  const [searchQuery, setSearchQuery] = React.useState('');
  const [selectedSymbol, setSelectedSymbol] = React.useState(FALLBACK_ORDER_SYMBOLS[0]);
  const [showDropdown, setShowDropdown] = React.useState(false);
  const [reviewedOrder, setReviewedOrder] = React.useState<ReviewedOrder | null>(null);
  const [pendingCancel, setPendingCancel] = React.useState<string | null>(null);
  const [lastOrderId, setLastOrderId] = React.useState<string | null>(null);

  const trimmedQuery = searchQuery.trim();
  const { data: remoteSearchSymbols } = useQuery({
    queryKey: ['order-terminal-search', trimmedQuery.toUpperCase()],
    enabled: showDropdown && trimmedQuery.length >= 2,
    queryFn: async ({ signal }) => {
      const rows = await api.get<Array<{ symbol: string; name?: string }>>('/api/stocks/search', {
        params: { query: trimmedQuery },
        signal,
      });
      return (Array.isArray(rows) ? rows : []).map(item => {
        const clean = formatStockSymbol(item.symbol);
        return { symbol: clean, name: item.name || clean };
      });
    },
    staleTime: 60 * 1000,
    retry: false,
  });

  const queryClient = useQueryClient();
  const autoTrial = useQuery({
    ...paperAutoTrialOptions,
    refetchInterval: query => query.state.error instanceof ApiError && query.state.error.status === 401 ? false : 15000,
  });
  const localCash = useCapitalStore(state => state.cash);
  const cash = autoTrial.data ? autoTrial.data.cash : localCash;
  const maxPositionSizePct = useCapitalStore(state => state.capitalConfig.maxPositionSizePct);
  const orders = useOrdersStore(state => state.orders);
  const lastOrder = orders.find(order => order.id === lastOrderId);
  const [unifiedFeedback, setUnifiedFeedback] = React.useState<string>('');
  const idempotencyAttemptRef = React.useRef<{ signature: string; key: string } | null>(null);
  const orderIdempotencyKey = (order: ReviewedOrder) => {
    const signature = orderRequestSignature(order);
    const attempt = idempotencyAttemptRef.current;
    if (attempt && attempt.signature === signature) return attempt.key;
    const key = createOrderIdempotencyKey();
    idempotencyAttemptRef.current = { signature, key };
    return key;
  };
  const placeUnifiedOrder = useMutation({
    mutationFn: (order: ReviewedOrder) => api.post<{ status: string; position: { id: string; symbol: string; entry_price?: number; exit_price?: number }; account: typeof autoTrial.data }>(
      '/paper/auto-trial/order',
      {
        symbol: order.symbol,
        side: order.side,
        quantity: order.quantity,
        price: order.price,
        stop_loss: order.side === 'BUY' ? (order.stopLoss ?? order.triggerPrice) : undefined,
        target: order.side === 'BUY' ? order.target : undefined,
        tag: order.tag,
        idempotency_key: orderIdempotencyKey(order),
      },
    ),
    onSuccess: (result, order) => {
      idempotencyAttemptRef.current = null;
      if (result.account) {
        queryClient.setQueryData(paperAutoTrialOptions.queryKey, result.account);
      }
      void queryClient.invalidateQueries({ queryKey: paperAutoTrialOptions.queryKey });
      setUnifiedFeedback(`${order.side} ${order.quantity} ${order.symbol} @ ${formatQuotePrice(order.price)} — unified balance updated.`);
      form.reset({ symbol: order.symbol, side: order.side, type: order.type, quantity: undefined, tag: '' });
    },
    onError: (err) => {
      const detail = err instanceof ApiError && err.details && typeof err.details === 'object' && 'detail' in err.details && typeof err.details.detail === 'string'
        ? err.details.detail
        : 'Could not place order on unified paper account.';
      form.setError('root', { message: detail });
    },
  });
  const filteredSymbols = React.useMemo(() => {
    const q = trimmedQuery.toLowerCase();
    const localMatches = ORDER_SYMBOLS.filter((s) =>
      s.symbol.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)
    );
    const merged = new Map<string, { symbol: string; name: string }>();
    for (const item of localMatches) merged.set(item.symbol, item);
    for (const item of remoteSearchSymbols ?? []) {
      if (!merged.has(item.symbol)) merged.set(item.symbol, item);
    }
    return Array.from(merged.values());
  }, [ORDER_SYMBOLS, remoteSearchSymbols, trimmedQuery]);

  const form = useForm<OrderFormData>({
    resolver: zodResolver(orderSchema),
    defaultValues: {
      symbol: selectedSymbol.symbol,
      side: 'BUY',
      type: 'MARKET',
      quantity: undefined,
      price: undefined,
      triggerPrice: undefined,
      tag: '',
    },
    mode: 'onChange',
  });

  const selectedSide = form.watch('side');
  const selectedType = form.watch('type');
  const needsPrice = selectedType === 'LIMIT' || selectedType === 'SL';
  const needsTrigger = selectedType === 'SL' || selectedType === 'SL-M';

  const watchedSymbol = form.watch('symbol').toUpperCase();
  const symbolData =
    (selectedSymbol.symbol === watchedSymbol ? selectedSymbol : undefined) ??
    ORDER_SYMBOLS.find((s) => s.symbol === watchedSymbol) ??
    filteredSymbols.find((s) => s.symbol === watchedSymbol);
  const dropdownSymbols = showDropdown ? filteredSymbols.slice(0, 30).map(row => row.symbol) : [];
  const quoteSymbols = symbolData ? Array.from(new Set([symbolData.symbol, ...dropdownSymbols])) : dropdownSymbols;
  const quotes = useLiveQuotes(quoteSymbols, true);
  const quote = quotes.isError || !symbolData ? undefined : quotes.data?.[symbolData.symbol];
  const executionPrice = needsPrice ? form.watch('price') : quote?.price;
  const watchedQuantity = form.watch('quantity');
  const estimatedValue = executionPrice && executionPrice > 0 && watchedQuantity && watchedQuantity > 0
    ? watchedQuantity * executionPrice
    : undefined;
  const canAfford = estimatedValue !== undefined && (selectedSide !== 'BUY' || estimatedValue <= cash);

  const reviewOrder = (data: OrderFormData) => {
    const upper = data.symbol.toUpperCase();
    const instrument =
      (selectedSymbol.symbol === upper ? selectedSymbol : undefined) ??
      ORDER_SYMBOLS.find(item => item.symbol === upper) ??
      filteredSymbols.find(item => item.symbol === upper);
    if (!instrument) return;
    const requiresPrice = data.type === 'LIMIT' || data.type === 'SL';
    const price = requiresPrice ? data.price : quote?.price;
    if (!price || price <= 0) {
      form.setError('root', { message: requiresPrice ? 'Enter an order price.' : 'A current quote is required.' });
      return;
    }
    setLastOrderId(null);
    setShowDropdown(false);
    form.clearErrors('root');
    setReviewedOrder({
      symbol: instrument.symbol,
      name: instrument.name,
      type: data.type,
      side: data.side,
      quantity: data.quantity,
      price,
      triggerPrice: data.type === 'SL' || data.type === 'SL-M' ? data.triggerPrice : undefined,
      stopLoss: data.side === 'BUY' ? data.stopLoss : undefined,
      target: data.side === 'BUY' ? data.target : undefined,
      tag: data.tag,
    });
  };

  const confirmOrder = () => {
    if (!reviewedOrder) return;
    setReviewedOrder(null);
    setUnifiedFeedback('');
    const requiresQuote = reviewedOrder.type === 'MARKET' || reviewedOrder.type === 'SL-M';
    if (requiresQuote && (!quote || quote.price !== reviewedOrder.price)) {
      form.setError('root', { message: 'The quote changed or became unavailable. Review the updated order.' });
      return;
    }
    if (reviewedOrder.side === 'BUY' && reviewedOrder.price * reviewedOrder.quantity > cash) {
      form.setError('root', { message: 'Insufficient unified paper balance. Review a smaller order.' });
      return;
    }
    placeUnifiedOrder.mutate(reviewedOrder);
  };

  const handleSymbolSelect = (symbol: typeof ORDER_SYMBOLS[0]) => {
    setSelectedSymbol(symbol);
    form.setValue('symbol', symbol.symbol, { shouldValidate: true });
    setShowDropdown(false);
    setSearchQuery('');
  };

  return (
    <div className="space-y-4">
    <Card className="h-full flex flex-col">
      <CardHeader className="p-4 pb-2">
        <CardTitle className="text-base font-semibold flex items-center justify-between">
          <span>Paper order ticket</span>
          <TradeModeBadge mode="paper" />
        </CardTitle>
      </CardHeader>
      <form onSubmit={form.handleSubmit(reviewOrder)} className="flex flex-col flex-1">
        <CardBody className="flex-1 p-4 space-y-4">
          {/* Symbol Search */}
          <div className="relative">
            <label htmlFor="paper-symbol" className="text-xs font-medium text-muted-foreground mb-1.5 block">Symbol</label>
            <div className="relative">
              <Controller
                name="symbol"
                control={form.control}
                render={({ field: { onChange, value } }) => (
                  <Input
                    id="paper-symbol"
                    value={value}
                    onChange={(e) => {
                      onChange(e.target.value);
                      setSearchQuery(e.target.value);
                      setShowDropdown(true);
                    }}
                    placeholder="Search symbol..."
                    className="pl-9 pr-2 py-2 text-sm font-mono"
                    autoComplete="off"
                  />
                )}
              />
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
            </div>
            {showDropdown && searchQuery && (
              <div className="absolute top-full left-0 right-0 z-50 mt-1 bg-card border border-border rounded-lg shadow-4 max-h-60 overflow-y-auto animate-in fade-in slide-in-from-top-2 duration-fast">
                {filteredSymbols.length === 0 ? (
                  <div className="p-3 text-center text-sm text-muted-foreground">No symbols found</div>
                ) : (
                  filteredSymbols.map((sym) => (
                    <button
                      key={sym.symbol}
                      type="button"
                      onClick={() => handleSymbolSelect(sym)}
                      className={cn(
                        'w-full px-3 py-2 text-left text-sm hover:bg-accent transition-colors flex items-center justify-between',
                        selectedSymbol.symbol === sym.symbol ? 'bg-primary/10 text-primary' : ''
                      )}
                    >
                      <div>
                        <p className="font-semibold font-mono">{formatStockSymbol(sym.symbol)}</p>
                        <p className="text-xs text-muted-foreground">{sym.name}</p>
                      </div>
                      <div className="text-right">
                        <p className="font-mono">{formatQuotePrice(quotes.data?.[sym.symbol]?.price)}</p>
                        <p className={cn('text-xs font-mono', (quotes.data?.[sym.symbol]?.change ?? 0) >= 0 ? 'text-bullish' : 'text-bearish')}>
                          {formatQuoteChange(quotes.data?.[sym.symbol]?.changePercent)}
                        </p>
                      </div>
                    </button>
                  ))
                )}
              </div>
            )}
            {form.formState.errors.symbol && (
              <p className="text-xs text-destructive mt-1">{form.formState.errors.symbol.message}</p>
            )}
          </div>

          {/* Side & Type Row */}
          <div className="grid grid-cols-2 gap-3">
            <div className="min-w-0">
              <label htmlFor="paper-side" className="text-xs font-medium text-muted-foreground mb-1.5 block">Side</label>
              <Controller
                name="side"
                control={form.control}
                render={({ field }) => (
                  <Select
                    id="paper-side"
                    options={SIDE_OPTIONS}
                    placeholder="Select side"
                    value={field.value}
                    onChange={(e) => field.onChange(e.target.value as 'BUY' | 'SELL')}
                  />
                )}
              />
            </div>
            <div>
              <label htmlFor="paper-type" className="text-xs font-medium text-muted-foreground mb-1.5 block">Order type</label>
              <Controller
                name="type"
                control={form.control}
                render={({ field }) => (
                  <Select
                    id="paper-type"
                    options={TYPE_OPTIONS}
                    placeholder="Select type"
                    value={field.value}
                    onChange={(e) => field.onChange(e.target.value as OrderFormData['type'])}
                  />
                )}
              />
            </div>
          </div>

          {/* Quantity & Price Row */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="paper-quantity" className="text-xs font-medium text-muted-foreground mb-1.5 block">Quantity</label>
              <Controller
                name="quantity"
                control={form.control}
                render={({ field: { onChange, value } }) => (
                  <Input
                    id="paper-quantity"
                    type="number"
                    value={value?.toString() || ''}
                    onChange={(e) => onChange(e.target.value ? Number(e.target.value) : undefined)}
                    placeholder="Qty"
                    className="text-sm font-mono"
                    min="1"
                    step="1"
                  />
                )}
              />
              {form.formState.errors.quantity && (
                <p className="text-xs text-destructive mt-1">{form.formState.errors.quantity.message}</p>
              )}
            </div>
            {(needsPrice || needsTrigger) && (
              <div>
                <label htmlFor="paper-level" className="text-xs font-medium text-muted-foreground mb-1.5 block">
                  {needsTrigger ? 'Trigger price (₹)' : 'Limit price (₹)'}
                </label>
                <Controller
                  name={needsTrigger ? 'triggerPrice' : 'price'}
                  control={form.control}
                  render={({ field: { onChange, value } }) => (
                    <Input
                      id="paper-level"
                      type="number"
                      value={value?.toString() || ''}
                      onChange={(e) => onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      placeholder={quote?.price.toFixed(2) ?? '—'}
                      className="text-sm font-mono"
                      min="0.01"
                      step="0.01"
                    />
                  )}
                />
                {(needsTrigger ? form.formState.errors.triggerPrice : form.formState.errors.price) ? (
                  <p className="text-xs text-destructive mt-1">
                    {needsTrigger ? form.formState.errors.triggerPrice?.message : form.formState.errors.price?.message}
                  </p>
                ) : null}
              </div>
            )}
          </div>

          {needsPrice && needsTrigger && (
            <div>
              <label htmlFor="paper-limit" className="text-xs font-medium text-muted-foreground mb-1.5 block">Limit price (₹)</label>
              <Controller
                name="price"
                control={form.control}
                render={({ field: { onChange, value } }) => (
                  <Input
                    id="paper-limit"
                    type="number"
                    value={value?.toString() || ''}
                    onChange={(e) => onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                    placeholder={quote?.price.toFixed(2) ?? '—'}
                    className="text-sm font-mono"
                    min="0.01"
                    step="0.01"
                  />
                )}
              />
              {form.formState.errors.price && (
                <p className="text-xs text-destructive mt-1">{form.formState.errors.price.message}</p>
              )}
            </div>
          )}

          {/* Stop Loss & Target (for BUY auto-exit) */}
          {selectedSide === 'BUY' && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="paper-stop-loss" className="text-xs font-medium text-muted-foreground mb-1.5 block">Stop Loss (optional)</label>
                <Controller
                  name="stopLoss"
                  control={form.control}
                  render={({ field: { onChange, value } }) => (
                    <Input
                      id="paper-stop-loss"
                      type="number"
                      value={value ?? ''}
                      onChange={(e) => onChange(e.target.value ? Number(e.target.value) : undefined)}
                      placeholder={executionPrice ? (executionPrice * 0.95).toFixed(2) : 'Auto -5%'}
                      className="text-sm font-mono"
                      min="0.01"
                      step="0.01"
                    />
                  )}
                />
                {form.formState.errors.stopLoss && (
                  <p className="text-xs text-destructive mt-1">{form.formState.errors.stopLoss.message}</p>
                )}
              </div>
              <div>
                <label htmlFor="paper-target" className="text-xs font-medium text-muted-foreground mb-1.5 block">Target (optional)</label>
                <Controller
                  name="target"
                  control={form.control}
                  render={({ field: { onChange, value } }) => (
                    <Input
                      id="paper-target"
                      type="number"
                      value={value ?? ''}
                      onChange={(e) => onChange(e.target.value ? Number(e.target.value) : undefined)}
                      placeholder={executionPrice ? (executionPrice * 1.10).toFixed(2) : 'Auto +10%'}
                      className="text-sm font-mono"
                      min="0.01"
                      step="0.01"
                    />
                  )}
                />
                {form.formState.errors.target && (
                  <p className="text-xs text-destructive mt-1">{form.formState.errors.target.message}</p>
                )}
              </div>
            </div>
          )}

          {/* Tag */}
          <div>
            <label htmlFor="paper-tag" className="text-xs font-medium text-muted-foreground mb-1.5 block">Tag (optional)</label>
            <Controller
              name="tag"
              control={form.control}
              render={({ field: { onChange, value } }) => (
                <Input
                  id="paper-tag"
                  value={value || ''}
                  onChange={(e) => onChange(e.target.value)}
                  placeholder="e.g., ORB, VWAP, EMA_Cross"
                  className="text-sm"
                />
              )}
            />
          </div>

          {/* Gross order value */}
          <Separator />
          <div className="p-3 bg-muted/50 rounded-lg space-y-2">
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">Gross order value</span>
              <span className="font-semibold font-mono text-foreground">{formatQuotePrice(estimatedValue)}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">{autoTrial.data ? 'Unified paper cash' : 'Available paper cash'}</span>
              <span className="font-semibold font-mono text-foreground">{formatQuotePrice(cash)}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">Configured position limit</span>
              <span className="font-semibold font-mono text-foreground">
                {maxPositionSizePct}% of capital
              </span>
            </div>
            {estimatedValue === undefined && <p className="text-xs text-muted-foreground">{needsPrice ? 'Enter an order price.' : quotes.isError ? 'Quotes unavailable. Refresh to retry.' : 'Waiting for a current quote.'}</p>}
            {!canAfford && estimatedValue !== undefined && selectedSide === 'BUY' && (
              <div className="text-xs text-destructive flex items-center gap-1">
                <TrendingDown className="h-3 w-3" />
                Insufficient cash for this order
              </div>
            )}
          </div>
        </CardBody>
        <CardFooter className="flex flex-col items-stretch gap-2 border-t border-border p-4">
          <p className="text-xs text-muted-foreground">Paper fills use simulated prices. Brokerage and taxes are excluded.</p>
          {quotes.isError && !needsPrice && <Button type="button" variant="outline" size="sm" onClick={() => void quotes.refetch()}>Retry quote</Button>}
          {form.formState.errors.root && <p className="text-sm text-destructive" role="alert">{form.formState.errors.root.message}</p>}
          <Button type="submit" size="lg" disabled={!canAfford || !symbolData || reviewedOrder !== null || placeUnifiedOrder.isPending}>
            {placeUnifiedOrder.isPending ? 'Placing order…' : 'Review paper order'}
          </Button>
          {unifiedFeedback && <p className="text-sm text-bullish" role="status">{unifiedFeedback}</p>}
          {lastOrder && <p className="flex flex-wrap items-center gap-2 text-sm" role="status">
            Paper order {lastOrder.id.slice(-8)} · {formatStockSymbol(lastOrder.symbol)} <OrderStateBadge status={lastOrder.status} />
          </p>}
        </CardFooter>
      </form>
    </Card>
    <Card>
      <CardHeader className="p-4 pb-2"><CardTitle className="text-base font-semibold">Paper order history</CardTitle></CardHeader>
      <CardBody className="p-4 pt-2">
        {orders.length === 0 ? <p className="text-sm text-muted-foreground">No paper orders yet.</p> : (
          <div className="trading-table" role="region" aria-label="Paper orders" tabIndex={0}>
            <table className="w-full text-sm">
              <thead><tr className="border-b border-border text-muted-foreground">
                <th scope="col" className="p-2 text-left">Symbol</th><th scope="col" className="p-2 text-left">Order</th>
                <th scope="col" className="p-2 text-right">Filled / Qty</th><th scope="col" className="p-2 text-right">Order price</th>
                <th scope="col" className="p-2 text-left">State</th><th scope="col" className="p-2" aria-label="Actions" />
              </tr></thead>
              <tbody>{orders.map(order => <tr className="border-b border-border" key={order.id}>
                <th scope="row" className="p-2 text-left font-mono">{formatStockSymbol(order.symbol)}</th>
                <td className="p-2">{order.side} · {order.type}</td>
                <td className="p-2 text-right">{order.filledQuantity} / {order.quantity}</td>
                <td className="p-2 text-right">{formatQuotePrice(order.price)}</td>
                <td className="p-2"><OrderStateBadge status={order.status} /></td>
                <td className="p-2 text-right">{(order.status === 'PENDING' || order.status === 'OPEN') &&
                  <Button type="button" variant="outline" size="sm" aria-label={`Cancel ${formatStockSymbol(order.symbol)} paper order`} onClick={() => setPendingCancel(order.id)}>Cancel</Button>}</td>
              </tr>)}</tbody>
            </table>
          </div>
        )}
      </CardBody>
    </Card>
    <ConfirmDialog
      open={reviewedOrder !== null} title="Confirm paper order" confirmLabel="Place paper order"
      description={reviewedOrder && <>
        <p>{reviewedOrder.side} {reviewedOrder.quantity} {formatStockSymbol(reviewedOrder.symbol)} · {reviewedOrder.type}</p>
        <p>Review price {formatQuotePrice(reviewedOrder.price)} · Gross value {formatQuotePrice(reviewedOrder.quantity * reviewedOrder.price)}</p>
        {reviewedOrder.triggerPrice !== undefined && <p>Trigger price {formatQuotePrice(reviewedOrder.triggerPrice)}</p>}
        {reviewedOrder.stopLoss !== undefined && <p>Stop loss {formatQuotePrice(reviewedOrder.stopLoss)}</p>}
        {reviewedOrder.target !== undefined && <p>Target {formatQuotePrice(reviewedOrder.target)}</p>}
        <p className="mt-2">This order uses the paper simulator.</p>
      </>}
      onCancel={() => setReviewedOrder(null)} onConfirm={confirmOrder}
    />
    <ConfirmDialog open={pendingCancel !== null} title="Cancel paper order?" confirmLabel="Cancel order" cancelLabel="Keep order"
      onCancel={() => setPendingCancel(null)} onConfirm={() => {
        if (pendingCancel) useOrdersStore.getState().cancelOrder(pendingCancel);
        setPendingCancel(null);
      }} />
    </div>
  );
}
