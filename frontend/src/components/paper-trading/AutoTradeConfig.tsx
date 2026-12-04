import { formatStockSymbol } from '@/lib/stockSymbol';

import * as React from 'react';
import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Card, CardHeader, CardTitle, CardBody, CardFooter } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, type SelectOption } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { Badge } from '@/components/ui/badge';
import { Separator } from '@/components/ui/separator';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { Bot, Play, Pause, Shield, Clock, Filter, Zap, TrendingUp, Save, Loader2 } from 'lucide-react';
import { cn, formatCurrency, formatNumber } from '@/components/ui/cn';

const autoTradeSchema = z.object({
  strategy: z.string().min(1),
  capitalAllocation: z.number().min(1000),
  maxOrdersPerDay: z.number().min(1).max(100),
  stopLossPct: z.number().min(0.1).max(20),
  takeProfitPct: z.number().min(0.1).max(50),
  trailingStopPct: z.number().min(0.1).max(20),
  startTime: z.string().regex(/^([01]?[0-9]|2[0-3]):[0-5][0-9]$/),
  endTime: z.string().regex(/^([01]?[0-9]|2[0-3]):[0-5][0-9]$/),
  timezone: z.string().min(1),
  minVolume: z.number().min(0),
  maxSpreadPct: z.number().min(0).max(5),
  requireOrbBreakout: z.boolean(),
  requireVwapAbove: z.boolean(),
});

type AutoTradeFormData = z.infer<typeof autoTradeSchema>;

const STRATEGIES: SelectOption[] = [
  { value: 'ORB_Momentum', label: 'ORB Momentum — Opening Range Breakout with volume confirmation' },
  { value: 'VWAP_Reversion', label: 'VWAP Mean Reversion — Trade pullbacks to VWAP with RSI confirmation' },
  { value: 'EMA_Trend', label: 'EMA Trend Following — EMA 20/50 crossover with Supertrend filter' },
  { value: 'Supertrend_Scalp', label: 'Supertrend Scalping — Quick scalps using Supertrend indicator' },
  { value: 'Gap_Play', label: 'Gap & Go — Pre-market gap continuation strategy' },
];

const SYMBOLS = [
  'RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK',
  'SBIN', 'BHARTIARTL', 'ITC', 'LT', 'AXISBANK',
  'KOTAKBANK', 'BAJFINANCE', 'ASIANPAINT', 'MARUTI', 'SUNPHARMA',
  'TITAN', 'ULTRACEMCO', 'NESTLEIND', 'POWERGRID', 'NTPC',
];

export function AutoTradeConfig() {
  const { autoTradeConfig, setAutoTradeConfig, toggleAutoTrade, capitalConfig } = usePaperTradingStore();
  const [isEditing, setIsEditing] = React.useState(false);
  const [isToggling, setIsToggling] = React.useState(false);
  const [testMode, setTestMode] = React.useState(false);
  const [selectedSymbols, setSelectedSymbols] = React.useState<string[]>(autoTradeConfig.symbols);

  const form = useForm<AutoTradeFormData>({
    resolver: zodResolver(autoTradeSchema),
    defaultValues: {
      strategy: autoTradeConfig.strategy,
      capitalAllocation: autoTradeConfig.capitalAllocation,
      maxOrdersPerDay: autoTradeConfig.maxOrdersPerDay,
      stopLossPct: autoTradeConfig.riskParams.stopLossPct,
      takeProfitPct: autoTradeConfig.riskParams.takeProfitPct,
      trailingStopPct: autoTradeConfig.riskParams.trailingStopPct,
      startTime: autoTradeConfig.schedule.startTime,
      endTime: autoTradeConfig.schedule.endTime,
      timezone: autoTradeConfig.schedule.timezone,
      minVolume: autoTradeConfig.filters.minVolume,
      maxSpreadPct: autoTradeConfig.filters.maxSpreadPct,
      requireOrbBreakout: autoTradeConfig.filters.requireOrbBreakout,
      requireVwapAbove: autoTradeConfig.filters.requireVwapAbove,
    },
    mode: 'onChange',
  });

  const handleSubmit = (data: AutoTradeFormData) => {
    setAutoTradeConfig({
      strategy: data.strategy,
      symbols: selectedSymbols,
      capitalAllocation: data.capitalAllocation,
      maxOrdersPerDay: data.maxOrdersPerDay,
      riskParams: {
        stopLossPct: data.stopLossPct,
        takeProfitPct: data.takeProfitPct,
        trailingStopPct: data.trailingStopPct,
      },
      schedule: {
        startTime: data.startTime,
        endTime: data.endTime,
        timezone: data.timezone,
      },
      filters: {
        minVolume: data.minVolume,
        maxSpreadPct: data.maxSpreadPct,
        requireOrbBreakout: data.requireOrbBreakout,
        requireVwapAbove: data.requireVwapAbove,
      },
    });
    setIsEditing(false);
  };

  const handleToggle = async () => {
    setIsToggling(true);
    try {
      toggleAutoTrade();
    } finally {
      setIsToggling(false);
    }
  };

  const handleSymbolToggle = (sym: string) => {
    setSelectedSymbols(prev =>
      prev.includes(sym)
        ? prev.filter(s => s !== sym)
        : [...prev, sym]
    );
  };

  const maxAllocatable = capitalConfig.initialCapital * 0.5;

  return (
    <Card className="h-full flex flex-col">
      <CardHeader className="p-4 pb-2">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2">
            <CardTitle className="text-base font-semibold flex items-center gap-2">
              <Bot className="h-5 w-5 text-primary" />
              <span>Auto Trade Config</span>
            </CardTitle>
            <Badge variant={autoTradeConfig.enabled ? 'success' : 'default'} size="sm" dot>
              {autoTradeConfig.enabled ? 'ACTIVE' : 'INACTIVE'}
            </Badge>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant={isEditing ? 'primary' : 'outline'}
              size="sm"
              onClick={() => setIsEditing(!isEditing)}
              disabled={autoTradeConfig.enabled}
            >
              {isEditing ? 'Save' : 'Edit'}
            </Button>
            <Button
              variant={autoTradeConfig.enabled ? 'destructive' : 'primary'}
              size="sm"
              onClick={handleToggle}
              disabled={isToggling}
              className="flex items-center gap-1.5"
            >
              {isToggling ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : autoTradeConfig.enabled ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {autoTradeConfig.enabled ? 'Stop' : 'Start'}
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardBody className="p-4 pt-0 space-y-6 flex-1 overflow-y-auto">
        {/* Status Banner */}
        <div className={cn(
          'p-3 rounded-lg border text-sm flex items-center justify-between',
          autoTradeConfig.enabled
            ? 'bg-bullish/10 border-bullish/30 text-bullish'
            : 'bg-muted/50 border-border text-muted-foreground'
        )}>
          <div className="flex items-center gap-2">
            <Bot className={cn('h-4 w-4', autoTradeConfig.enabled ? 'text-bullish' : 'text-muted-foreground')} />
            <span>
              {autoTradeConfig.enabled
                ? `Running: ${autoTradeConfig.strategy} | ${autoTradeConfig.symbols.length} symbols | ₹${formatNumber(autoTradeConfig.capitalAllocation)} allocated`
                : 'Auto-trading is disabled. Configure settings and click Start to enable.'}
            </span>
          </div>
          {autoTradeConfig.enabled && (
            <div className="flex items-center gap-3 text-xs">
              <span className="flex items-center gap-1">
                <Zap className="h-3 w-3" />
                Next: {autoTradeConfig.schedule.startTime}
              </span>
              <span className="flex items-center gap-1">
                <Clock className="h-3 w-3" />
                Ends: {autoTradeConfig.schedule.endTime}
              </span>
            </div>
          )}
        </div>

        <form onSubmit={form.handleSubmit(handleSubmit)} className="space-y-6">
          {/* Strategy Selection */}
          <div>
            <label className="text-xs font-medium text-muted-foreground mb-2 block flex items-center gap-2">
              <Filter className="h-3.5 w-3.5" />
              Strategy
            </label>
            <Controller
              name="strategy"
              control={form.control}
              render={({ field }) => (
                <Select
                  options={STRATEGIES}
                  placeholder="Select strategy"
                  disabled={!isEditing || autoTradeConfig.enabled}
                  value={field.value}
                  onChange={(e) => field.onChange(e.target.value)}
                />
              )}
            />
          </div>

          {/* Symbol Selection */}
          <div>
            <label className="text-xs font-medium text-muted-foreground mb-2 block flex items-center gap-2">
              <Zap className="h-3.5 w-3.5" />
              Trading Universe
            </label>
            <div className="flex flex-wrap gap-1.5">
              {SYMBOLS.map(sym => (
                <button
                  key={sym}
                  type="button"
                  onClick={() => handleSymbolToggle(sym)}
                  disabled={!isEditing || autoTradeConfig.enabled}
                  className={cn(
                    'px-2.5 py-1.5 text-xs font-mono rounded border transition-colors',
                    selectedSymbols.includes(sym)
                      ? 'bg-primary text-on-primary border-primary'
                      : 'bg-muted border-border hover:bg-accent'
                  )}
                >
                  {formatStockSymbol(sym)}
                </button>
              ))}
            </div>
            <p className="text-xs text-muted-foreground mt-1">
              {selectedSymbols.length} symbols selected
            </p>
          </div>

          <Separator />

          {/* Capital Allocation */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Capital Allocation</label>
              <Controller
                name="capitalAllocation"
                control={form.control}
                render={({ field }) => (
                  <Input
                    type="number"
                    disabled={!isEditing || autoTradeConfig.enabled}
                    value={field.value?.toString() || ''}
                    onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                    className="text-sm font-mono"
                    min="1000"
                    max={maxAllocatable}
                    step="1000"
                  />
                )}
              />
              <p className="text-xs text-muted-foreground mt-1">Max: {formatCurrency(maxAllocatable)} (50% of capital)</p>
            </div>
            <div>
              <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Max Orders / Day</label>
              <Controller
                name="maxOrdersPerDay"
                control={form.control}
                render={({ field }) => (
                  <Input
                    type="number"
                    disabled={!isEditing || autoTradeConfig.enabled}
                    value={field.value?.toString() || ''}
                    onChange={e => field.onChange(e.target.value ? parseInt(e.target.value, 10) : undefined)}
                    className="text-sm font-mono"
                    min="1"
                    max="100"
                  />
                )}
              />
              <p className="text-xs text-muted-foreground mt-1">Daily order limit</p>
            </div>
          </div>

          {/* Risk Parameters */}
          <div>
            <label className="text-xs font-medium text-muted-foreground mb-3 block flex items-center gap-2">
              <Shield className="h-3.5 w-3.5" />
              Risk Parameters
            </label>
            <div className="grid grid-cols-3 gap-4">
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Stop Loss %</label>
                <Controller
                  name="stopLossPct"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing || autoTradeConfig.enabled}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="0.1"
                      max="20"
                      step="0.1"
                    />
                  )}
                />
              </div>
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Take Profit %</label>
                <Controller
                  name="takeProfitPct"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing || autoTradeConfig.enabled}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="0.1"
                      max="50"
                      step="0.1"
                    />
                  )}
                />
              </div>
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Trailing Stop %</label>
                <Controller
                  name="trailingStopPct"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing || autoTradeConfig.enabled}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="0.1"
                      max="20"
                      step="0.1"
                    />
                  )}
                />
              </div>
            </div>
            <div className="mt-3 p-3 bg-muted/50 rounded-lg text-xs">
              <p className="font-medium text-foreground mb-1">Risk:Reward Ratio</p>
              <p className="font-mono text-primary">
                1 : {(form.watch('takeProfitPct') || autoTradeConfig.riskParams.takeProfitPct) / (form.watch('stopLossPct') || autoTradeConfig.riskParams.stopLossPct)}
              </p>
            </div>
          </div>

          <Separator />

          {/* Schedule */}
          <div>
            <label className="text-xs font-medium text-muted-foreground mb-3 block flex items-center gap-2">
              <Clock className="h-3.5 w-3.5" />
              Trading Schedule
            </label>
            <div className="grid grid-cols-3 gap-4">
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Start Time</label>
                <Controller
                  name="startTime"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="time"
                      disabled={!isEditing || autoTradeConfig.enabled}
                      value={field.value || ''}
                      onChange={e => field.onChange(e.target.value)}
                      className="text-sm font-mono"
                    />
                  )}
                />
              </div>
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">End Time</label>
                <Controller
                  name="endTime"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="time"
                      disabled={!isEditing || autoTradeConfig.enabled}
                      value={field.value || ''}
                      onChange={e => field.onChange(e.target.value)}
                      className="text-sm font-mono"
                    />
                  )}
                />
              </div>
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Timezone</label>
                <Controller
                  name="timezone"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      disabled={!isEditing || autoTradeConfig.enabled}
                      value={field.value || ''}
                      onChange={e => field.onChange(e.target.value)}
                      className="text-sm font-mono"
                      placeholder="Asia/Kolkata"
                    />
                  )}
                />
              </div>
            </div>
          </div>

          {/* Filters */}
          <div>
            <label className="text-xs font-medium text-muted-foreground mb-3 block flex items-center gap-2">
              <Filter className="h-3.5 w-3.5" />
              Entry Filters
            </label>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Min Volume</label>
                <Controller
                  name="minVolume"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing || autoTradeConfig.enabled}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseInt(e.target.value, 10) : undefined)}
                      className="text-sm font-mono"
                      min="0"
                      step="10000"
                    />
                  )}
                />
              </div>
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Max Spread %</label>
                <Controller
                  name="maxSpreadPct"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing || autoTradeConfig.enabled}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="0"
                      max="5"
                      step="0.01"
                    />
                  )}
                />
              </div>
              <div className="flex items-end">
                <label className="flex items-center gap-2 cursor-pointer">
                  <Controller
                    name="requireOrbBreakout"
                    control={form.control}
                    render={({ field }) => (
                      <Switch
                        disabled={!isEditing || autoTradeConfig.enabled}
                        checked={field.value}
                        onCheckedChange={field.onChange}
                      />
                    )}
                  />
                  <span className="text-sm text-foreground">Require ORB Breakout</span>
                </label>
              </div>
              <div className="flex items-end">
                <label className="flex items-center gap-2 cursor-pointer">
                  <Controller
                    name="requireVwapAbove"
                    control={form.control}
                    render={({ field }) => (
                      <Switch
                        disabled={!isEditing || autoTradeConfig.enabled}
                        checked={field.value}
                        onCheckedChange={field.onChange}
                      />
                    )}
                  />
                  <span className="text-sm text-foreground">Price {">"} VWAP</span>
                </label>
              </div>
            </div>
          </div>

          {/* Action Buttons */}
          {isEditing && (
            <CardFooter className="p-4 pt-0 border-t border-border">
              <div className="flex justify-end gap-2">
                <Button type="button" variant="ghost" size="sm" onClick={() => { form.reset(autoTradeConfig); setSelectedSymbols(autoTradeConfig.symbols); setIsEditing(false); }}>
                  Cancel
                </Button>
                <Button type="submit" size="sm" className="flex items-center gap-2">
                  <Save className="h-3.5 w-3.5" />
                  Save Configuration
                </Button>
              </div>
            </CardFooter>
          )}
        </form>

        {/* Test Mode */}
        {!autoTradeConfig.enabled && (
          <div className="p-4 bg-muted/50 border border-border rounded-lg">
            <div className="flex items-center justify-between mb-3">
              <p className="text-sm font-semibold text-foreground flex items-center gap-2">
                <Bot className="h-4 w-4 text-info" />
                Test Mode
              </p>
              <label className="flex items-center gap-2 cursor-pointer">
                <Switch
                  checked={testMode}
                  onCheckedChange={setTestMode}
                />
                <span className="text-sm text-muted-foreground">Enable Simulation</span>
              </label>
            </div>
            <p className="text-xs text-muted-foreground mb-3">
              Test mode simulates auto-trading without placing real orders. View hypothetical trades in the Orders tab.
            </p>
            {testMode && (
              <Button variant="outline" size="sm" className="w-full">
                <Play className="h-3.5 w-3.5 mr-1" />
                Run Simulation (Next 100 Bars)
              </Button>
            )}
          </div>
        )}

        {/* Performance Preview */}
        <div className="p-4 bg-muted/50 border border-border rounded-lg">
          <p className="text-sm font-semibold text-foreground mb-3 flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-primary" />
            Strategy Performance Preview
          </p>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-sm">
            <div className="p-3 bg-card border border-border rounded-lg">
              <p className="text-xs text-muted-foreground">Est. Trades/Day</p>
              <p className="font-mono text-foreground">{Math.min(autoTradeConfig.maxOrdersPerDay, selectedSymbols.length * 2)}</p>
            </div>
            <div className="p-3 bg-card border border-border rounded-lg">
              <p className="text-xs text-muted-foreground">Max Daily Risk</p>
              <p className="font-mono text-warning">{formatCurrency(autoTradeConfig.capitalAllocation * (autoTradeConfig.riskParams.stopLossPct / 100))}</p>
            </div>
            <div className="p-3 bg-card border border-border rounded-lg">
              <p className="text-xs text-muted-foreground">Max Position Size</p>
              <p className="font-mono text-foreground">{formatCurrency(autoTradeConfig.capitalAllocation / Math.max(selectedSymbols.length, 1))}</p>
            </div>
            <div className="p-3 bg-card border border-border rounded-lg">
              <p className="text-xs text-muted-foreground">Session Hours</p>
              <p className="font-mono text-foreground">
                {Math.abs(new Date(`1970-01-01T${autoTradeConfig.schedule.endTime}`).getTime() - new Date(`1970-01-01T${autoTradeConfig.schedule.startTime}`).getTime()) / 3600000}h
              </p>
            </div>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}