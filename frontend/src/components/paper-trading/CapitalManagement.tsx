
import * as React from 'react';
import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { Plus, Minus, RotateCcw, Shield, Target, AlertTriangle, Wallet } from 'lucide-react';
import { cn, formatCurrency, formatPercent } from '@/components/ui/cn';

const capitalSchema = z.object({
  initialCapital: z.number().min(10000, 'Minimum ₹10,000'),
  maxPositions: z.number().min(1).max(50),
  maxPositionSizePct: z.number().min(1).max(100),
  maxDailyLossPct: z.number().min(0.1).max(100),
  maxDrawdownPct: z.number().min(1).max(100),
  riskPerTradePct: z.number().min(0.1).max(20),
});

type CapitalFormData = z.infer<typeof capitalSchema>;

export function CapitalManagement() {
  const {
    cash,
    initialCapital,
    capitalConfig,
    setCapitalConfig,
    deposit,
    withdraw,
    resetAccount,
    getTotalPnl,
    getTotalPnlPct,
    getMaxDrawdown,
  } = usePaperTradingStore();

  const [showDepositModal, setShowDepositModal] = React.useState(false);
  const [showWithdrawModal, setShowWithdrawModal] = React.useState(false);
  const [modalAmount, setModalAmount] = React.useState('');
  const [isEditing, setIsEditing] = React.useState(false);
  const [showResetDialog, setShowResetDialog] = React.useState(false);

  const form = useForm<CapitalFormData>({
    resolver: zodResolver(capitalSchema),
    defaultValues: capitalConfig,
    mode: 'onChange',
  });

  const totalPnl = getTotalPnl();
  const totalPnlPct = getTotalPnlPct();
  const currentEquity = initialCapital + totalPnl;
  const maxDrawdown = getMaxDrawdown();
  const deployedCapital = Math.max(0, currentEquity - cash);
  const usedMargin = deployedCapital;
  const freeMargin = cash;
  const marginUsedPct = currentEquity > 0 ? (usedMargin / currentEquity) * 100 : 0;

  const handleSaveConfig = (data: CapitalFormData) => {
    setCapitalConfig(data);
    setIsEditing(false);
  };

  const handleDeposit = () => {
    const amount = parseFloat(modalAmount);
    if (!isNaN(amount) && amount > 0) {
      deposit(amount);
      setShowDepositModal(false);
      setModalAmount('');
    }
  };

  const handleWithdraw = () => {
    const amount = parseFloat(modalAmount);
    if (!isNaN(amount) && amount > 0 && amount <= cash) {
      withdraw(amount);
      setShowWithdrawModal(false);
      setModalAmount('');
    }
  };

  const handleReset = () => {
    setShowResetDialog(true);
  };

  return (
    <Card className="h-full flex flex-col">
      <CardHeader className="p-4 pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base font-semibold flex items-center gap-2">
            <Wallet className="h-5 w-5 text-primary" />
            <span>Capital Management</span>
          </CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" size="sm" className="min-h-[44px] sm:min-h-0" onClick={() => { setShowDepositModal(true); setModalAmount(''); }}>
              <Plus className="h-3.5 w-3.5 mr-1" />
              Deposit
            </Button>
            <Button variant="outline" size="sm" className="min-h-[44px] sm:min-h-0" onClick={() => { setShowWithdrawModal(true); setModalAmount(''); }} disabled={cash <= 0}>
              <Minus className="h-3.5 w-3.5 mr-1" />
              Withdraw
            </Button>
            <Button variant="ghost" size="icon" className="h-11 w-11 sm:h-8 sm:w-8 text-destructive" onClick={handleReset} aria-label="Reset account">
              <RotateCcw className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardBody className="p-4 pt-0 space-y-6 flex-1 overflow-y-auto">
        {/* Account Summary */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="p-4 bg-muted/50 border border-border rounded-lg">
            <p className="text-xs text-muted-foreground">Initial Capital</p>
            <p className="text-xl font-bold font-mono text-foreground mt-1">{formatCurrency(initialCapital)}</p>
          </div>
          <div className="p-4 bg-muted/50 border border-border rounded-lg">
            <p className="text-xs text-muted-foreground">Current Equity</p>
            <p className={cn('text-xl font-bold font-mono mt-1', totalPnl >= 0 ? 'text-bullish' : 'text-bearish')}>
              {formatCurrency(currentEquity)}
            </p>
            <p className={cn('text-xs font-mono mt-1', totalPnl >= 0 ? 'text-bullish' : 'text-bearish')}>
              {totalPnl >= 0 ? '+' : ''}{formatCurrency(totalPnl)} ({totalPnlPct >= 0 ? '+' : ''}{totalPnlPct.toFixed(2)}%)
            </p>
          </div>
          <div className="p-4 bg-muted/50 border border-border rounded-lg">
            <p className="text-xs text-muted-foreground">Available Cash</p>
            <p className="text-xl font-bold font-mono text-info mt-1">{formatCurrency(cash)}</p>
          </div>
          <div className="p-4 bg-muted/50 border border-border rounded-lg">
            <p className="text-xs text-muted-foreground">Max Drawdown</p>
            <p className="text-xl font-bold font-mono text-warning mt-1">{formatPercent(maxDrawdown)}</p>
          </div>
        </div>

        {/* Margin Analysis */}
        <div className="p-4 bg-muted/50 border border-border rounded-lg">
          <div className="flex items-center justify-between mb-3">
            <p className="text-sm font-semibold text-foreground flex items-center gap-2">
              <Shield className="h-4 w-4 text-primary" />
              Margin Analysis
            </p>
            <Badge variant={marginUsedPct > 80 ? 'destructive' : marginUsedPct > 50 ? 'warning' : 'success'} size="sm">
              {marginUsedPct.toFixed(1)}% Used
            </Badge>
          </div>

          <div className="grid grid-cols-3 gap-4 mb-4">
            <div>
              <p className="text-xs text-muted-foreground">Total Margin</p>
              <p className="font-mono text-foreground">{formatCurrency(cash)}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Used Margin</p>
              <p className="font-mono text-bearish">{formatCurrency(usedMargin)}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Free Margin</p>
              <p className={cn('font-mono', freeMargin >= 0 ? 'text-bullish' : 'text-destructive')}>
                {formatCurrency(freeMargin)}
              </p>
            </div>
          </div>

          {/* Margin Bar */}
          <div className="h-3 bg-muted rounded-full overflow-hidden">
            <div
              className={cn(
                'h-full rounded-full transition-[width] duration-base',
                marginUsedPct > 80 ? 'bg-destructive' : marginUsedPct > 50 ? 'bg-warning' : 'bg-bullish'
              )}
              style={{ width: `${Math.min(marginUsedPct, 100)}%` }}
            />
          </div>
          <div className="flex justify-between text-xs text-muted-foreground mt-1">
            <span>0%</span>
            <span>50%</span>
            <span>80%</span>
            <span>100%</span>
          </div>
        </div>

        {/* Risk Configuration */}
        <div>
          <div className="flex items-center justify-between mb-3">
            <p className="text-sm font-semibold text-foreground flex items-center gap-2">
              <Target className="h-4 w-4 text-primary" />
              Risk Configuration
            </p>
            <Button
              variant={isEditing ? 'primary' : 'outline'}
              size="sm"
              onClick={() => setIsEditing(!isEditing)}
            >
              {isEditing ? 'Save' : 'Edit'}
            </Button>
          </div>

          <form onSubmit={form.handleSubmit(handleSaveConfig)} className="space-y-4">
            <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Initial Capital</label>
                <Controller
                  name="initialCapital"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="10000"
                      step="1000"
                    />
                  )}
                />
                <p className="text-xs text-muted-foreground mt-1">Starting capital for this session</p>
              </div>

              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Max Positions</label>
                <Controller
                  name="maxPositions"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseInt(e.target.value, 10) : undefined)}
                      className="text-sm font-mono"
                      min="1"
                      max="50"
                    />
                  )}
                />
                <p className="text-xs text-muted-foreground mt-1">Maximum concurrent open positions</p>
              </div>

              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Max Position Size %</label>
                <Controller
                  name="maxPositionSizePct"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="1"
                      max="100"
                      step="1"
                    />
                  )}
                />
                <p className="text-xs text-muted-foreground mt-1">Max % of capital per position</p>
              </div>

              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Max Daily Loss %</label>
                <Controller
                  name="maxDailyLossPct"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="0.1"
                      max="100"
                      step="0.1"
                    />
                  )}
                />
                <p className="text-xs text-muted-foreground mt-1">Stop trading if daily loss exceeds this</p>
              </div>

              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Max Drawdown %</label>
                <Controller
                  name="maxDrawdownPct"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="1"
                      max="100"
                      step="1"
                    />
                  )}
                />
                <p className="text-xs text-muted-foreground mt-1">Maximum peak-to-trough drawdown allowed</p>
              </div>

              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Risk Per Trade %</label>
                <Controller
                  name="riskPerTradePct"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      type="number"
                      disabled={!isEditing}
                      value={field.value?.toString() || ''}
                      onChange={e => field.onChange(e.target.value ? parseFloat(e.target.value) : undefined)}
                      className="text-sm font-mono"
                      min="0.1"
                      max="20"
                      step="0.1"
                    />
                  )}
                />
                <p className="text-xs text-muted-foreground mt-1">Risk per trade as % of capital</p>
              </div>
            </div>

            {isEditing && (
              <div className="flex justify-end gap-2 pt-2 border-t border-border">
                <Button type="button" variant="ghost" size="sm" onClick={() => { form.reset(capitalConfig); setIsEditing(false); }}>
                  Cancel
                </Button>
                <Button type="submit" size="sm">
                  Save Configuration
                </Button>
              </div>
            )}
          </form>
        </div>

        {/* Risk Limits Status */}
        <div className="p-4 bg-muted/50 border border-border rounded-lg">
          <p className="text-sm font-semibold text-foreground flex items-center gap-2 mb-3">
            <AlertTriangle className="h-4 w-4 text-warning" />
            Risk Limits Status
          </p>

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="h-2 w-2 rounded-full bg-bullish" />
                <span className="text-sm text-muted-foreground">Daily Loss Limit</span>
              </div>
              <span className="text-sm font-mono text-bullish">
                {formatPercent(Math.abs(totalPnlPct))} / {formatPercent(capitalConfig.maxDailyLossPct)}
              </span>
            </div>

            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className={cn('h-2 w-2 rounded-full', maxDrawdown > capitalConfig.maxDrawdownPct ? 'bg-destructive' : 'bg-bullish')} />
                <span className="text-sm text-muted-foreground">Max Drawdown Limit</span>
              </div>
              <span className={cn('text-sm font-mono', maxDrawdown > capitalConfig.maxDrawdownPct ? 'text-destructive' : 'text-bullish')}>
                {formatPercent(maxDrawdown)} / {formatPercent(capitalConfig.maxDrawdownPct)}
              </span>
            </div>

            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className={cn('h-2 w-2 rounded-full', marginUsedPct > 80 ? 'bg-destructive' : marginUsedPct > 50 ? 'bg-warning' : 'bg-bullish')} />
                <span className="text-sm text-muted-foreground">Margin Utilization</span>
              </div>
              <span className={cn('text-sm font-mono', marginUsedPct > 80 ? 'text-destructive' : marginUsedPct > 50 ? 'text-warning' : 'text-bullish')}>
                {marginUsedPct.toFixed(1)}% / 80%
              </span>
            </div>

            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="h-2 w-2 rounded-full bg-bullish" />
                <span className="text-sm text-muted-foreground">Positions Count</span>
              </div>
              <span className="text-sm font-mono text-bullish">
                {capitalConfig.maxPositions} max (configurable)
              </span>
            </div>
          </div>
        </div>

        {/* Deposit/Withdraw Modals */}
        {showDepositModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 animate-in fade-in duration-fast">
            <div className="bg-card border border-border rounded-lg p-6 w-full max-w-md animate-in slide-in-from-top-2 duration-fast">
              <h3 className="text-lg font-semibold mb-4">Deposit Funds</h3>
              <Input
                type="number"
                value={modalAmount}
                onChange={e => setModalAmount(e.target.value)}
                placeholder="Amount (₹)"
                className="text-lg font-mono mb-4"
                autoFocus
              />
              <div className="flex justify-end gap-2">
                <Button variant="ghost" onClick={() => setShowDepositModal(false)}>Cancel</Button>
                <Button onClick={handleDeposit}>Deposit ₹{modalAmount}</Button>
              </div>
            </div>
          </div>
        )}

        {showWithdrawModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 animate-in fade-in duration-fast">
            <div className="bg-card border border-border rounded-lg p-6 w-full max-w-md animate-in slide-in-from-top-2 duration-fast">
              <h3 className="text-lg font-semibold mb-4">Withdraw Funds</h3>
              <p className="text-sm text-muted-foreground mb-4">Available: {formatCurrency(cash)}</p>
              <Input
                type="number"
                value={modalAmount}
                onChange={e => setModalAmount(e.target.value)}
                placeholder="Amount (₹)"
                className="text-lg font-mono mb-4"
                autoFocus
                max={cash}
              />
              <div className="flex justify-end gap-2">
                <Button variant="ghost" onClick={() => setShowWithdrawModal(false)}>Cancel</Button>
                <Button variant="destructive" onClick={handleWithdraw}>Withdraw ₹{modalAmount}</Button>
              </div>
            </div>
          </div>
        )}
      </CardBody>
      <ConfirmDialog
        open={showResetDialog}
        title="Reset paper trading account?"
        description="This clears all positions, orders, trades, journal entries and the equity curve, then restores the account to its initial capital."
        confirmLabel="Reset account"
        destructive
        onConfirm={() => {
          resetAccount();
          setShowResetDialog(false);
        }}
        onCancel={() => setShowResetDialog(false)}
      />
    </Card>
  );
}