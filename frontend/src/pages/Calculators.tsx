'use client';

import { useState, useCallback } from 'react';
import { Calculator, Target, DollarSign, TrendingUp, TrendingDown, RefreshCw, AlertTriangle, CheckCircle, Settings } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';

type CalculatorType = 'position_size' | 'risk_per_trade' | 'margin_required' | 'pnl_calculator';

interface CalculatorResult {
  label: string;
  value: string;
  color?: string;
  description?: string;
}

interface PositionSizeInput {
  accountSize: number;
  riskPercent: number;
  entryPrice: number;
  stopLossPrice: number;
}

interface RiskPerTradeInput {
  accountSize: number;
  positionSize: number;
  entryPrice: number;
  stopLossPrice: number;
}

interface MarginRequiredInput {
  price: number;
  quantity: number;
  leverage: number;
  marginPercent: number;
}

interface PnLInput {
  entryPrice: number;
  exitPrice: number;
  quantity: number;
  side: 'long' | 'short';
  brokerage: number;
  stt: number;
  exchangeTxn: number;
  gst: number;
  sebi: number;
  stampDuty: number;
}

const formatCurrency = (value: number): string => {
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(value);
};

const formatNumber = (value: number): string => {
  return value.toLocaleString('en-IN', { maximumFractionDigits: 2 });
};

const formatPercent = (value: number): string => {
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
};

export function Calculators() {
  const [activeCalculator, setActiveCalculator] = useState<CalculatorType>('position_size');
  const [results, setResults] = useState<CalculatorResult[]>([]);

  // Position Size Calculator State
  const [positionSizeInput, setPositionSizeInput] = useState<PositionSizeInput>({
    accountSize: 1000000,
    riskPercent: 2,
    entryPrice: 2500,
    stopLossPrice: 2400,
  });

  // Risk Per Trade Calculator State
  const [riskPerTradeInput, setRiskPerTradeInput] = useState<RiskPerTradeInput>({
    accountSize: 1000000,
    positionSize: 100,
    entryPrice: 2500,
    stopLossPrice: 2400,
  });

  // Margin Required Calculator State
  const [marginRequiredInput, setMarginRequiredInput] = useState<MarginRequiredInput>({
    price: 2500,
    quantity: 100,
    leverage: 5,
    marginPercent: 20,
  });

  // P&L Calculator State
  const [pnlInput, setPnlInput] = useState<PnLInput>({
    entryPrice: 2500,
    exitPrice: 2600,
    quantity: 100,
    side: 'long',
    brokerage: 20,
    stt: 0.1,
    exchangeTxn: 0.00345,
    gst: 18,
    sebi: 0.0001,
    stampDuty: 0.015,
  });

  const calculatePositionSize = useCallback(() => {
    const { accountSize, riskPercent, entryPrice, stopLossPrice } = positionSizeInput;
    const riskAmount = accountSize * (riskPercent / 100);
    const riskPerShare = Math.abs(entryPrice - stopLossPrice);
    const positionSize = riskPerShare > 0 ? Math.floor(riskAmount / riskPerShare) : 0;
    const capitalRequired = positionSize * entryPrice;
    const actualRiskPercent = capitalRequired > 0 ? (riskAmount / capitalRequired) * 100 : 0;

    setResults([
      { label: 'Position Size (Shares)', value: formatNumber(positionSize), color: 'text-primary', description: 'Maximum shares based on risk' },
      { label: 'Capital Required', value: formatCurrency(capitalRequired), color: 'text-info', description: 'Total capital deployed' },
      { label: 'Risk Amount', value: formatCurrency(riskAmount), color: 'text-warning', description: `(${riskPercent}% of account)` },
      { label: 'Risk per Share', value: formatCurrency(riskPerShare), color: 'text-muted-foreground', description: 'Distance from entry to stop' },
      { label: '% of Account at Risk', value: formatPercent(actualRiskPercent), color: 'text-bullish', description: 'Actual risk on this trade' },
    ]);
  }, [positionSizeInput]);

  const calculateRiskPerTrade = useCallback(() => {
    const { accountSize, positionSize, entryPrice, stopLossPrice } = riskPerTradeInput;
    const riskPerShare = Math.abs(entryPrice - stopLossPrice);
    const totalRisk = positionSize * riskPerShare;
    const riskPercent = (totalRisk / accountSize) * 100;
    const capitalDeployed = positionSize * entryPrice;
    const capitalPercent = (capitalDeployed / accountSize) * 100;

    setResults([
      { label: 'Total Risk Amount', value: formatCurrency(totalRisk), color: totalRisk > accountSize * 0.05 ? 'text-destructive' : 'text-warning', description: 'Money at risk if stop hit' },
      { label: 'Risk % of Account', value: formatPercent(riskPercent), color: riskPercent > 5 ? 'text-destructive' : riskPercent > 2 ? 'text-warning' : 'text-bullish', description: 'Position risk as % of capital' },
      { label: 'Capital Deployed', value: formatCurrency(capitalDeployed), color: 'text-info', description: 'Total position value' },
      { label: 'Capital % of Account', value: formatPercent(capitalPercent), color: capitalPercent > 50 ? 'text-warning' : 'text-muted-foreground', description: 'Portfolio concentration' },
      { label: 'Risk per Share', value: formatCurrency(riskPerShare), color: 'text-muted-foreground', description: 'Distance from entry to stop' },
    ]);
  }, [riskPerTradeInput]);

  const calculateMarginRequired = useCallback(() => {
    const { price, quantity, leverage, marginPercent } = marginRequiredInput;
    const contractValue = price * quantity;
    const marginRequired = contractValue * (marginPercent / 100);
    const effectiveLeverage = contractValue / marginRequired;
    const availableMargin = marginRequired * leverage;
    const maxQuantity = Math.floor(availableMargin / price);

    setResults([
      { label: 'Contract Value', value: formatCurrency(contractValue), color: 'text-info', description: 'Total position value' },
      { label: 'Margin Required', value: formatCurrency(marginRequired), color: 'text-primary', description: `${marginPercent}% of contract value` },
      { label: 'Available Leverage', value: `${effectiveLeverage.toFixed(1)}x`, color: 'text-warning', description: 'Effective leverage used' },
      { label: 'Buying Power', value: formatCurrency(availableMargin), color: 'text-bullish', description: `With ${leverage}x leverage` },
      { label: 'Max Quantity', value: formatNumber(maxQuantity), color: 'text-muted-foreground', description: 'Max shares with available margin' },
    ]);
  }, [marginRequiredInput]);

  const calculatePnL = useCallback(() => {
    const { entryPrice, exitPrice, quantity, side, brokerage = 20, stt = 0.1, exchangeTxn = 0.00345, gst = 18, sebi = 0.0001, stampDuty = 0.015 } = pnlInput;

    const grossPnL = side === 'long'
      ? (exitPrice - entryPrice) * quantity
      : (entryPrice - exitPrice) * quantity;

    const turnover = (entryPrice + exitPrice) * quantity;
    const brokerageFee = brokerage * 2; // Both sides
    const sttFee = turnover * (stt / 100);
    const exchangeFee = turnover * (exchangeTxn / 100);
    const gstFee = (brokerageFee + exchangeFee) * (gst / 100);
    const sebiFee = turnover * (sebi / 100);
    const stampDutyFee = entryPrice * quantity * (stampDuty / 100); // Only on buy side

    const totalCharges = brokerageFee + sttFee + exchangeFee + gstFee + sebiFee + stampDutyFee;
    const netPnL = grossPnL - totalCharges;
    const pnlPercent = (netPnL / (entryPrice * quantity)) * 100;
    const breakevenExit = side === 'long'
      ? entryPrice + (totalCharges / quantity)
      : entryPrice - (totalCharges / quantity);

    setResults([
      { label: 'Gross P&L', value: formatCurrency(grossPnL), color: grossPnL >= 0 ? 'text-bullish' : 'text-destructive', description: 'Before charges' },
      { label: 'Net P&L', value: formatCurrency(netPnL), color: netPnL >= 0 ? 'text-bullish' : 'text-destructive', description: 'After all charges' },
      { label: 'P&L %', value: formatPercent(pnlPercent), color: netPnL >= 0 ? 'text-bullish' : 'text-destructive', description: 'Return on capital' },
      { label: 'Total Charges', value: formatCurrency(totalCharges), color: 'text-warning', description: 'Sum of all fees' },
      { label: 'Breakeven Exit', value: formatCurrency(breakevenExit), color: 'text-info', description: 'Exit price for zero P&L' },
      { label: 'Brokerage', value: formatCurrency(brokerageFee), color: 'text-muted-foreground', description: 'Both sides' },
      { label: 'STT', value: formatCurrency(sttFee), color: 'text-muted-foreground', description: 'Securities Transaction Tax' },
      { label: 'Exchange + GST', value: formatCurrency(exchangeFee + gstFee), color: 'text-muted-foreground', description: 'Transaction + GST' },
      { label: 'SEBI + Stamp Duty', value: formatCurrency(sebiFee + stampDutyFee), color: 'text-muted-foreground', description: 'Regulatory charges' },
    ]);
  }, [pnlInput]);

  const handleCalculate = useCallback((type: CalculatorType) => {
    switch (type) {
      case 'position_size':
        calculatePositionSize();
        break;
      case 'risk_per_trade':
        calculateRiskPerTrade();
        break;
      case 'margin_required':
        calculateMarginRequired();
        break;
      case 'pnl_calculator':
        calculatePnL();
        break;
    }
  }, [calculatePositionSize, calculateRiskPerTrade, calculateMarginRequired, calculatePnL]);

  const calculators: { type: CalculatorType; title: string; description: string; icon: typeof Calculator; color: string }[] = [
    { type: 'position_size', title: 'Position Size Calculator', description: 'Calculate optimal position size based on account risk', icon: Target, color: 'text-bullish' },
    { type: 'risk_per_trade', title: 'Risk Per Trade', description: 'Determine risk amount for a given position size', icon: AlertTriangle, color: 'text-warning' },
    { type: 'margin_required', title: 'Margin Required', description: 'Calculate margin needed for leveraged positions', icon: DollarSign, color: 'text-info' },
    { type: 'pnl_calculator', title: 'P&L Calculator', description: 'Complete P&L with all charges (brokerage, STT, taxes)', icon: TrendingUp, color: 'text-primary' },
  ];

  const renderCalculatorForm = () => {
    switch (activeCalculator) {
      case 'position_size':
        return (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-md">
            <CalculatorInput
              label="Account Size (₹)"
              type="number"
              value={positionSizeInput.accountSize}
              onChange={e => setPositionSizeInput(prev => ({ ...prev, accountSize: parseFloat(e.target.value) || 0 }))}
              step="10000"
              min="10000"
              placeholder="1000000"
              Icon={DollarSign}
            />
            <CalculatorInput
              label="Risk per Trade (%)"
              type="number"
              value={positionSizeInput.riskPercent}
              onChange={e => setPositionSizeInput(prev => ({ ...prev, riskPercent: parseFloat(e.target.value) || 0 }))}
              step="0.5"
              min="0.1"
              max="10"
              placeholder="2"
              Icon={Target}
            />
            <CalculatorInput
              label="Entry Price (₹)"
              type="number"
              value={positionSizeInput.entryPrice}
              onChange={e => setPositionSizeInput(prev => ({ ...prev, entryPrice: parseFloat(e.target.value) || 0 }))}
              step="0.05"
              min="0.01"
              placeholder="2500"
              Icon={TrendingUp}
            />
            <CalculatorInput
              label="Stop Loss Price (₹)"
              type="number"
              value={positionSizeInput.stopLossPrice}
              onChange={e => setPositionSizeInput(prev => ({ ...prev, stopLossPrice: parseFloat(e.target.value) || 0 }))}
              step="0.05"
              min="0.01"
              placeholder="2400"
              Icon={TrendingDown}
            />
          </div>
        );

      case 'risk_per_trade':
        return (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-md">
            <CalculatorInput
              label="Account Size (₹)"
              type="number"
              value={riskPerTradeInput.accountSize}
              onChange={e => setRiskPerTradeInput(prev => ({ ...prev, accountSize: parseFloat(e.target.value) || 0 }))}
              step="10000"
              min="10000"
              placeholder="1000000"
              Icon={DollarSign}
            />
            <CalculatorInput
              label="Position Size (Shares)"
              type="number"
              value={riskPerTradeInput.positionSize}
              onChange={e => setRiskPerTradeInput(prev => ({ ...prev, positionSize: parseInt(e.target.value) || 0 }))}
              step="1"
              min="1"
              placeholder="100"
              Icon={Target}
            />
            <CalculatorInput
              label="Entry Price (₹)"
              type="number"
              value={riskPerTradeInput.entryPrice}
              onChange={e => setRiskPerTradeInput(prev => ({ ...prev, entryPrice: parseFloat(e.target.value) || 0 }))}
              step="0.05"
              min="0.01"
              placeholder="2500"
              Icon={TrendingUp}
            />
            <CalculatorInput
              label="Stop Loss Price (₹)"
              type="number"
              value={riskPerTradeInput.stopLossPrice}
              onChange={e => setRiskPerTradeInput(prev => ({ ...prev, stopLossPrice: parseFloat(e.target.value) || 0 }))}
              step="0.05"
              min="0.01"
              placeholder="2400"
              Icon={TrendingDown}
            />
          </div>
        );

      case 'margin_required':
        return (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-md">
            <CalculatorInput
              label="Price (₹)"
              type="number"
              value={marginRequiredInput.price}
              onChange={e => setMarginRequiredInput(prev => ({ ...prev, price: parseFloat(e.target.value) || 0 }))}
              step="0.05"
              min="0.01"
              placeholder="2500"
              Icon={DollarSign}
            />
            <CalculatorInput
              label="Quantity"
              type="number"
              value={marginRequiredInput.quantity}
              onChange={e => setMarginRequiredInput(prev => ({ ...prev, quantity: parseInt(e.target.value) || 0 }))}
              step="1"
              min="1"
              placeholder="100"
              Icon={Target}
            />
            <CalculatorInput
              label="Leverage (x)"
              type="number"
              value={marginRequiredInput.leverage}
              onChange={e => setMarginRequiredInput(prev => ({ ...prev, leverage: parseFloat(e.target.value) || 0 }))}
              step="1"
              min="1"
              max="20"
              placeholder="5"
              Icon={Settings}
            />
            <CalculatorInput
              label="Margin %"
              type="number"
              value={marginRequiredInput.marginPercent}
              onChange={e => setMarginRequiredInput(prev => ({ ...prev, marginPercent: parseFloat(e.target.value) || 0 }))}
              step="1"
              min="5"
              max="100"
              placeholder="20"
              Icon={AlertTriangle}
            />
          </div>
        );

      case 'pnl_calculator':
        return (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-md">
            <CalculatorInput
              label="Entry Price (₹)"
              type="number"
              value={pnlInput.entryPrice}
              onChange={e => setPnlInput(prev => ({ ...prev, entryPrice: parseFloat(e.target.value) || 0 }))}
              step="0.05"
              min="0.01"
              placeholder="2500"
              Icon={TrendingUp}
            />
            <CalculatorInput
              label="Exit Price (₹)"
              type="number"
              value={pnlInput.exitPrice}
              onChange={e => setPnlInput(prev => ({ ...prev, exitPrice: parseFloat(e.target.value) || 0 }))}
              step="0.05"
              min="0.01"
              placeholder="2600"
              Icon={TrendingUp}
            />
            <div className="space-y-sm">
              <label className="text-xs font-medium text-muted-foreground uppercase tracking-wide">Position Side</label>
              <Select
                value={pnlInput.side}
                onChange={e => setPnlInput(prev => ({ ...prev, side: e.target.value as 'long' | 'short' }))}
                options={[{ value: 'long', label: 'Long (Buy)' }, { value: 'short', label: 'Short (Sell)' }]}
                placeholder="Select side"
                size="sm"
              />
            </div>
            <CalculatorInput
              label="Quantity"
              type="number"
              value={pnlInput.quantity}
              onChange={e => setPnlInput(prev => ({ ...prev, quantity: parseInt(e.target.value) || 0 }))}
              step="1"
              min="1"
              placeholder="100"
              Icon={Target}
            />
            <CalculatorInput
              label="Brokerage per Order (₹)"
              type="number"
              value={pnlInput.brokerage}
              onChange={e => setPnlInput(prev => ({ ...prev, brokerage: parseFloat(e.target.value) || 0 }))}
              step="1"
              min="0"
              placeholder="20"
              Icon={DollarSign}
            />
            <CalculatorInput
              label="STT (%)"
              type="number"
              value={pnlInput.stt}
              onChange={e => setPnlInput(prev => ({ ...prev, stt: parseFloat(e.target.value) || 0 }))}
              step="0.01"
              min="0"
              placeholder="0.1"
              Icon={Settings}
            />
            <CalculatorInput
              label="Exchange Txn (%)"
              type="number"
              value={pnlInput.exchangeTxn}
              onChange={e => setPnlInput(prev => ({ ...prev, exchangeTxn: parseFloat(e.target.value) || 0 }))}
              step="0.0001"
              min="0"
              placeholder="0.00345"
              Icon={Settings}
            />
            <CalculatorInput
              label="GST (%)"
              type="number"
              value={pnlInput.gst}
              onChange={e => setPnlInput(prev => ({ ...prev, gst: parseFloat(e.target.value) || 0 }))}
              step="1"
              min="0"
              placeholder="18"
              Icon={Settings}
            />
            <CalculatorInput
              label="SEBI Fee (%)"
              type="number"
              value={pnlInput.sebi}
              onChange={e => setPnlInput(prev => ({ ...prev, sebi: parseFloat(e.target.value) || 0 }))}
              step="0.0001"
              min="0"
              placeholder="0.0001"
              Icon={Settings}
            />
            <CalculatorInput
              label="Stamp Duty (%)"
              type="number"
              value={pnlInput.stampDuty}
              onChange={e => setPnlInput(prev => ({ ...prev, stampDuty: parseFloat(e.target.value) || 0 }))}
              step="0.001"
              min="0"
              placeholder="0.015"
              Icon={Settings}
            />
          </div>
        );

      default:
        return null;
    }
  };

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Calculator className="h-6 w-6 text-primary" aria-hidden="true" />
            Trading Calculators
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Essential calculators for position sizing, risk management, margin, and P&L analysis
          </p>
        </div>
      </div>

      {/* Calculator Selector */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-wrap gap-sm">
            {calculators.map((calc) => (
              <Button
                key={calc.type}
                variant={activeCalculator === calc.type ? 'primary' : 'outline'}
                size="sm"
                onClick={() => setActiveCalculator(calc.type)}
                className="transition-colors flex items-center gap-sm"
              >
                <calc.icon className={cn('h-4 w-4', calc.color)} aria-hidden="true" />
                {calc.title}
              </Button>
            ))}
          </div>
        </CardBody>
      </Card>

      {/* Calculator Form */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
            <div>
              <CardTitle className="text-base font-semibold flex items-center gap-sm">
                {(() => {
                  const calc = calculators.find(c => c.type === activeCalculator);
                  if (!calc) return null;
                  const Icon = calc.icon;
                  return <Icon className={cn('h-4 w-4', calc.color)} aria-hidden="true" />;
                })()}
                {calculators.find(c => c.type === activeCalculator)?.title}
              </CardTitle>
              <p className="text-sm text-muted-foreground mt-xs">
                {calculators.find(c => c.type === activeCalculator)?.description}
              </p>
            </div>
            <Button variant="outline" size="sm" onClick={() => handleCalculate(activeCalculator)}>
              <RefreshCw className="h-4 w-4 mr-1" />
              Calculate
            </Button>
          </div>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          {renderCalculatorForm()}
        </CardBody>
      </Card>

      {/* Results */}
      {results.length > 0 && (
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <CheckCircle className="h-4 w-4 text-bullish" />
              Results
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 px-lg pb-lg">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-md">
              {results.map((result, index) => (
                <div key={index} className="p-md bg-muted/30 rounded-lg border border-border/50">
                  <p className="text-xs text-muted-foreground uppercase tracking-wide mb-xs">{result.label}</p>
                  <p className={cn('font-bold font-mono text-lg', result.color)}>{result.value}</p>
                  {result.description && <p className="text-[10px] text-muted-foreground mt-xs">{result.description}</p>}
                </div>
              ))}
            </div>
          </CardBody>
        </Card>
      )}

      {/* Info Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-md">
        <InfoCard title="Position Sizing Rule" description="Never risk more than 1-2% of your account on a single trade. This ensures survival during drawdowns." icon={Target} color="text-bullish" />
        <InfoCard title="Risk-Reward Ratio" description="Aim for minimum 1:2 risk-reward. Even with 40% win rate, you stay profitable." icon={TrendingUp} color="text-primary" />
        <InfoCard title="Margin Safety" description="Maintain 30%+ buffer above maintenance margin. Avoid forced liquidations during volatility." icon={AlertTriangle} color="text-warning" />
        <InfoCard title="All-in Costs" description="Factor in all charges: brokerage, STT, exchange fees, GST, SEBI, stamp duty. They add up." icon={DollarSign} color="text-info" />
      </div>
    </div>
  );
}

function CalculatorInput({ label, type, value, onChange, step, min, max, placeholder, Icon }: {
  label: string;
  type: string;
  value: string | number;
  onChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
  step?: string;
  min?: string | number;
  max?: string | number;
  placeholder?: string;
  Icon?: typeof DollarSign;
}) {
  return (
    <div className="space-y-sm">
      <label className="text-xs font-medium text-muted-foreground uppercase tracking-wide">{label}</label>
      <div className="relative">
        {Icon && <Icon className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />}
        <Input
          type={type}
          value={value}
          onChange={onChange}
          step={step}
          min={min}
          max={max}
          placeholder={placeholder}
          className={Icon ? 'pl-10 h-9' : 'h-9'}
        />
      </div>
    </div>
  );
}

function InfoCard({ title, description, icon: IconComponent, color }: { title: string; description: string; icon: typeof Target; color: string }) {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg">
        <div className="flex items-start gap-sm">
          <div className={cn('w-10 h-10 rounded-lg flex items-center justify-center flex-shrink-0', `bg-${color.replace('text-', '')}/10`)}>
            <IconComponent className={cn('h-5 w-5', color)} aria-hidden="true" />
          </div>
          <div>
            <h4 className="font-semibold text-foreground">{title}</h4>
            <p className="text-sm text-muted-foreground mt-xs">{description}</p>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}

export default Calculators;