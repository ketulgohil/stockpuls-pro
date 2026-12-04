
import * as React from 'react';
import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, type SelectOption } from '@/components/ui/select';
import { Card, CardHeader, CardTitle, CardBody, CardFooter } from '@/components/ui/card';
import { Separator } from '@/components/ui/separator';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { Search, Loader2, TrendingUp, TrendingDown } from 'lucide-react';
import { cn } from '@/components/ui/cn';

const ORDER_SYMBOLS = [
  { symbol: 'RELIANCE', name: 'Reliance Industries', ltp: 2980.40, change: 2.15 },
  { symbol: 'TCS', name: 'Tata Consultancy', ltp: 4120.10, change: 1.85 },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', ltp: 1742.60, change: 0.95 },
  { symbol: 'INFY', name: 'Infosys', ltp: 1845.00, change: -0.75 },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', ltp: 1089.30, change: 1.25 },
  { symbol: 'SBIN', name: 'State Bank of India', ltp: 825.40, change: 0.45 },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel', ltp: 1456.70, change: -0.32 },
  { symbol: 'ITC', name: 'ITC Ltd', ltp: 468.25, change: 0.18 },
  { symbol: 'LT', name: 'Larsen & Toubro', ltp: 3456.80, change: 1.67 },
  { symbol: 'AXISBANK', name: 'Axis Bank', ltp: 1156.90, change: -0.28 },
  { symbol: 'KOTAKBANK', name: 'Kotak Mahindra Bank', ltp: 1845.30, change: 0.67 },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance', ltp: 7456.90, change: 2.34 },
  { symbol: 'ASIANPAINT', name: 'Asian Paints', ltp: 3120.45, change: -0.45 },
  { symbol: 'MARUTI', name: 'Maruti Suzuki', ltp: 11245.60, change: 1.23 },
  { symbol: 'SUNPHARMA', name: 'Sun Pharma', ltp: 1567.80, change: 0.89 },
];

const orderSchema = z.object({
  symbol: z.string().min(1, 'Select a symbol'),
  side: z.enum(['BUY', 'SELL']),
  type: z.enum(['MARKET', 'LIMIT', 'SL', 'SL-M']),
  quantity: z.number().min(1, 'Quantity must be at least 1'),
  price: z.number().min(0.01, 'Price required for LIMIT/SL orders').optional(),
  triggerPrice: z.number().min(0.01, 'Trigger price required for SL/SL-M orders').optional(),
  tag: z.string().optional(),
});

type OrderFormData = z.infer<typeof orderSchema>;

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
  const [searchQuery, setSearchQuery] = React.useState('');
  const [selectedSymbol, setSelectedSymbol] = React.useState(ORDER_SYMBOLS[0]);
  const [showDropdown, setShowDropdown] = React.useState(false);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [lastOrderId, setLastOrderId] = React.useState<string | null>(null);

  const { cash, addOrder, capitalConfig } = usePaperTradingStore();
  const filteredSymbols = ORDER_SYMBOLS.filter((s) =>
    s.symbol.toLowerCase().includes(searchQuery.toLowerCase()) ||
    s.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  const form = useForm<OrderFormData>({
    resolver: zodResolver(orderSchema),
    defaultValues: {
      symbol: selectedSymbol.symbol,
      side: 'BUY',
      type: 'MARKET',
      quantity: 1,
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

  const symbolData = ORDER_SYMBOLS.find((s) => s.symbol === form.watch('symbol')) || selectedSymbol;
  const estimatedValue = form.watch('quantity') * (needsPrice ? (form.watch('price') || symbolData.ltp) : symbolData.ltp);
  const canAfford = selectedSide === 'BUY' ? estimatedValue <= cash : true;

  const handleSubmit = async (data: OrderFormData) => {
    setIsSubmitting(true);
    try {
      const price = needsPrice ? (data.price || symbolData.ltp) : symbolData.ltp;
      const triggerPrice = needsTrigger ? data.triggerPrice : undefined;

      const orderId = addOrder({
        symbol: data.symbol,
        name: symbolData.name,
        type: data.type,
        side: data.side,
        quantity: data.quantity,
        price,
        triggerPrice,
        tag: data.tag,
      });

      setLastOrderId(orderId);
      form.reset({ symbol: data.symbol, side: data.side, type: data.type, quantity: 1, tag: '' });

      setTimeout(() => setLastOrderId(null), 3000);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSymbolSelect = (symbol: typeof ORDER_SYMBOLS[0]) => {
    setSelectedSymbol(symbol);
    form.setValue('symbol', symbol.symbol, { shouldValidate: true });
    setShowDropdown(false);
    setSearchQuery('');
  };

  return (
    <Card className="h-full flex flex-col">
      <CardHeader className="p-4 pb-2">
        <CardTitle className="text-base font-semibold flex items-center justify-between">
          <span>Order Terminal</span>
          <Badge variant="info" size="sm">PAPER</Badge>
        </CardTitle>
      </CardHeader>
      <form onSubmit={form.handleSubmit(handleSubmit)} className="flex flex-col flex-1 overflow-hidden">
        <CardBody className="flex-1 p-4 space-y-4 overflow-y-auto">
          {/* Symbol Search */}
          <div>
            <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Symbol</label>
            <div className="relative">
              <Controller
                name="symbol"
                control={form.control}
                render={({ field: { onChange, value } }) => (
                  <Input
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
                        <p className="font-semibold font-mono">{sym.symbol}</p>
                        <p className="text-xs text-muted-foreground">{sym.name}</p>
                      </div>
                      <div className="text-right">
                        <p className="font-mono">₹{sym.ltp.toLocaleString()}</p>
                        <p className={cn('text-xs font-mono', sym.change >= 0 ? 'text-bullish' : 'text-bearish')}>
                          {sym.change >= 0 ? '+' : ''}{sym.change.toFixed(2)}%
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
            <div>
              <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Side</label>
              <Controller
                name="side"
                control={form.control}
                render={({ field }) => (
                  <Select
                    options={SIDE_OPTIONS}
                    placeholder="Select side"
                    value={field.value}
                    onChange={(e) => field.onChange(e.target.value as 'BUY' | 'SELL')}
                  />
                )}
              />
            </div>
            <div>
              <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Order Type</label>
              <Controller
                name="type"
                control={form.control}
                render={({ field }) => (
                  <Select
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
              <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Quantity</label>
              <Controller
                name="quantity"
                control={form.control}
                render={({ field: { onChange, value } }) => (
                  <Input
                    type="number"
                    value={value?.toString() || ''}
                    onChange={(e) => onChange(e.target.value ? parseInt(e.target.value, 10) : undefined)}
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
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">
                  {needsPrice ? 'Limit Price' : 'Trigger Price'}
                </label>
                <Controller
                  name={needsPrice ? 'price' : 'triggerPrice'}
                  control={form.control}
                  render={({ field: { onChange, value } }) => (
                    <Input
                      type="number"
                      value={value?.toString() || ''}
                      onChange={(e) => onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      placeholder={symbolData.ltp.toFixed(2)}
                      className="text-sm font-mono"
                      min="0.01"
                      step="0.05"
                    />
                  )}
                />
                {(needsPrice && form.formState.errors.price) || (needsTrigger && form.formState.errors.triggerPrice) ? (
                  <p className="text-xs text-destructive mt-1">
                    {needsPrice ? form.formState.errors.price?.message : form.formState.errors.triggerPrice?.message}
                  </p>
                ) : null}
              </div>
            )}
          </div>

          {needsPrice && needsTrigger && (
            <div>
              <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Limit Price</label>
              <Controller
                name="price"
                control={form.control}
                render={({ field: { onChange, value } }) => (
                  <Input
                    type="number"
                    value={value?.toString() || ''}
                    onChange={(e) => onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                    placeholder={symbolData.ltp.toFixed(2)}
                    className="text-sm font-mono"
                    min="0.01"
                    step="0.05"
                  />
                )}
              />
              {form.formState.errors.price && (
                <p className="text-xs text-destructive mt-1">{form.formState.errors.price.message}</p>
              )}
            </div>
          )}

          {/* Tag */}
          <div>
            <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Tag (Optional)</label>
            <Controller
              name="tag"
              control={form.control}
              render={({ field: { onChange, value } }) => (
                <Input
                  value={value || ''}
                  onChange={(e) => onChange(e.target.value)}
                  placeholder="e.g., ORB, VWAP, EMA_Cross"
                  className="text-sm"
                />
              )}
            />
          </div>

          {/* Estimated Value */}
          <Separator />
          <div className="p-3 bg-muted/50 rounded-lg space-y-2">
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">Estimated Value</span>
              <span className="font-semibold font-mono text-foreground">₹{estimatedValue.toLocaleString(undefined, { minimumFractionDigits: 2 })}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">Available Cash</span>
              <span className="font-semibold font-mono text-foreground">₹{cash.toLocaleString(undefined, { minimumFractionDigits: 2 })}</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-muted-foreground">Margin Required</span>
              <span className="font-semibold font-mono text-foreground">
                ₹{(estimatedValue * (capitalConfig.maxPositionSizePct / 100)).toLocaleString(undefined, { minimumFractionDigits: 2 })}
              </span>
            </div>
            {!canAfford && selectedSide === 'BUY' && (
              <div className="text-xs text-destructive flex items-center gap-1">
                <TrendingDown className="h-3 w-3" />
                Insufficient cash for this order
              </div>
            )}
          </div>
        </CardBody>
        <CardFooter className="p-4 pt-2 border-t border-border">
          <Button
            type="submit"
            className="w-full"
            size="lg"
            disabled={!canAfford || isSubmitting || form.formState.isSubmitting}
          >
            {isSubmitting || form.formState.isSubmitting ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Placing Order...
              </>
            ) : (
              <>
                {selectedSide === 'BUY' ? <TrendingUp className="mr-2 h-4 w-4" /> : <TrendingDown className="mr-2 h-4 w-4" />}
                {selectedSide} {form.watch('quantity')} {form.watch('symbol')} @ {selectedType}
              </>
            )}
          </Button>
          {lastOrderId && (
            <div className="mt-2 text-center text-xs text-bullish animate-in fade-in duration-fast">
              Order placed: {lastOrderId.slice(-8)}
            </div>
          )}
        </CardFooter>
      </form>
    </Card>
  );
}
