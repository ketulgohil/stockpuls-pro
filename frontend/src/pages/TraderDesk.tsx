import { formatStockSymbol } from '@/lib/stockSymbol';
import '@/features/trading/trading.css';
import { TradeModeBadge, OrderStateBadge } from '@/features/trading/tradeLabels';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useState, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Compass, Search, Target, Flag, Zap, Scale, FileText, Clock, Building2, Users, Bell, ChevronLeft, ChevronRight, CheckCircle, AlertCircle, TrendingUp, Shield } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { cn, formatCompactCurrency, formatPercent } from '@/components/ui/cn';
import { useAppStore } from '@/stores/useAppStore';

const STEPS = [
  { id: 'step-1', num: 1, title: 'Scanner', desc: 'Identify high-probability setups', icon: Search, color: 'var(--color-primary)' },
  { id: 'step-2', num: 2, title: 'Entry Trigger', desc: 'Confluence validation & timing', icon: Target, color: 'var(--color-primary)' },
  { id: 'step-3', num: 3, title: 'Exit Strategy', desc: 'Target levels & trailing rules', icon: Flag, color: 'var(--color-primary)' },
  { id: 'step-4', num: 4, title: 'Position Size', desc: 'Capital allocation & risk sizing', icon: Scale, color: 'var(--color-primary)' },
  { id: 'step-5', num: 5, title: 'Risk Check', desc: 'Max risk per trade validation', icon: Shield, color: 'var(--color-primary)' },
  { id: 'step-6', num: 6, title: 'Order Review', desc: 'Review sample order states', icon: FileText, color: 'var(--color-primary)' },
  { id: 'step-7', num: 7, title: 'Time Machine', desc: 'Historical trade replay', icon: Clock, color: 'var(--color-primary)' },
  { id: 'step-8', num: 8, title: 'Institutional Flow', desc: 'FII/DII block trades analysis', icon: Building2, color: 'var(--color-primary)' },
  { id: 'step-9', num: 9, title: 'Example Analyst Targets', desc: 'Price targets & ratings', icon: Users, color: 'var(--color-primary)' },
  { id: 'step-10', num: 10, title: 'Alerts & Guard', desc: 'Automated trade monitor', icon: Bell, color: 'var(--color-primary)' },
];

// Mock data for each step
const SCANNER_RESULTS = [
  { symbol: 'TATAMOTORS', name: 'Tata Motors', signal: 'ORB Breakout', score: 92, volume: '4.8M', timeframe: '15m' },
  { symbol: 'RELIANCE', name: 'Reliance Industries', signal: 'VWAP Reclaim', score: 88, volume: '3.2M', timeframe: '15m' },
  { symbol: 'SBIN', name: 'State Bank of India', signal: 'Supertrend Flip', score: 85, volume: '5.1M', timeframe: '30m' },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', signal: 'RSI 60 Cross', score: 82, volume: '2.8M', timeframe: '15m' },
  { symbol: 'BAJFINANCE', name: 'Bajaj Finance', signal: 'Volume Surge', score: 79, volume: '890K', timeframe: '5m' },
];

const ENTRY_TRIGGERS = [
  { symbol: 'TATAMOTORS', condition: 'Price > 15m High (982.50)', status: 'TRIGGERED', confluence: 4, time: '11:15:22' },
  { symbol: 'RELIANCE', condition: 'VWAP Reclaim + Volume > 2x Avg', status: 'WATCHING', confluence: 3, time: '11:18:45' },
  { symbol: 'SBIN', condition: 'Supertrend Buy + RSI > 60', status: 'TRIGGERED', confluence: 4, time: '11:12:10' },
  { symbol: 'ICICIBANK', condition: 'ORB 30m Breakout', status: 'PENDING', confluence: 2, time: '11:25:00' },
];

const EXIT_LEVELS = [
  { symbol: 'TATAMOTORS', entry: 985.40, target1: 1015.00, target2: 1045.00, target3: 1075.00, stopLoss: 955.00, trailing: 'ATR 2x', rrRatio: '1:3.2' },
  { symbol: 'RELIANCE', entry: 2980.40, target1: 3050.00, target2: 3120.00, target3: 3190.00, stopLoss: 2910.00, trailing: 'EMA 20', rrRatio: '1:2.8' },
  { symbol: 'SBIN', entry: 825.40, target1: 855.00, target2: 885.00, target3: 915.00, stopLoss: 795.00, trailing: 'Supertrend', rrRatio: '1:3.5' },
];

const POSITION_SIZING = [
  { symbol: 'TATAMOTORS', capital: 5_00_000, riskPerTrade: 2, riskAmount: 10000, shares: 335, positionValue: 3_30_109, portfolioPct: 8.2, leverage: 1 },
  { symbol: 'RELIANCE', capital: 5_00_000, riskPerTrade: 2, riskAmount: 10000, shares: 145, positionValue: 4_32_158, portfolioPct: 10.7, leverage: 1 },
  { symbol: 'SBIN', capital: 5_00_000, riskPerTrade: 2, riskAmount: 10000, shares: 520, positionValue: 4_29_208, portfolioPct: 10.6, leverage: 1 },
];

const RISK_CHECKS = [
  { check: 'Max Risk Per Trade (2%)', status: 'PASS', detail: '₹10,000 ≤ ₹10,000 limit' },
  { check: 'Max Open Positions (5)', status: 'PASS', detail: '3 active positions' },
  { check: 'Sector Concentration (25%)', status: 'PASS', detail: 'Auto: 18%, Banking: 22%' },
  { check: 'Correlation Check', status: 'WARN', detail: 'ICICI & HDFC correlation: 0.72' },
  { check: 'Drawdown Limit (5%)', status: 'PASS', detail: 'Current DD: 1.2%' },
  { check: 'Margin Availability', status: 'PASS', detail: '₹12.5L available' },
];

const PENDING_ORDERS = [
  { id: 'ORD-001', symbol: 'TATAMOTORS', type: 'BUY', qty: 335, price: 985.40, orderType: 'LIMIT', status: 'PENDING', time: '11:15:23' },
  { id: 'ORD-002', symbol: 'RELIANCE', type: 'BUY', qty: 145, price: 2980.00, orderType: 'LIMIT', status: 'PARTIAL', filled: 72, time: '11:19:12' },
  { id: 'ORD-003', symbol: 'SBIN', type: 'BUY', qty: 520, price: 825.40, orderType: 'MARKET', status: 'FILLED', time: '11:12:15' },
];

const HISTORICAL_TRADES = [
  { date: '2024-11-20', symbol: 'TATAMOTORS', side: 'LONG', entry: 945.20, exit: 985.40, pnl: 13_332, pnlPct: 4.24, duration: '2D', setup: 'ORB' },
  { date: '2024-11-18', symbol: 'RELIANCE', side: 'LONG', entry: 2910.00, exit: 2980.40, pnl: 9_250, pnlPct: 2.42, duration: '1D', setup: 'VWAP' },
  { date: '2024-11-15', symbol: 'SBIN', side: 'LONG', entry: 798.50, exit: 825.40, pnl: 13_440, pnlPct: 3.37, duration: '3D', setup: 'Supertrend' },
  { date: '2024-11-12', symbol: 'ICICIBANK', side: 'LONG', entry: 1055.00, exit: 1089.30, pnl: 6_480, pnlPct: 3.25, duration: '2D', setup: 'RSI' },
];

const INSTITUTIONAL_FLOWS = [
  { date: '2024-11-27', symbol: 'HDFCBANK', type: 'FII BUY', qty: '45.2L', price: 1742.60, value: '₹787 Cr', impact: 'HIGH' },
  { date: '2024-11-27', symbol: 'ICICIBANK', type: 'FII BUY', qty: '32.8L', price: 1089.30, value: '₹357 Cr', impact: 'HIGH' },
  { date: '2024-11-26', symbol: 'RELIANCE', type: 'DII SELL', qty: '18.5L', price: 2965.00, value: '₹549 Cr', impact: 'MEDIUM' },
  { date: '2024-11-26', symbol: 'TCS', type: 'FII BUY', qty: '12.4L', price: 4120.10, value: '₹511 Cr', impact: 'HIGH' },
  { date: '2024-11-25', symbol: 'INFY', type: 'DII BUY', qty: '25.6L', price: 1835.00, value: '₹470 Cr', impact: 'MEDIUM' },
];

const ANALYST_CONSENSUS = [
  { symbol: 'TATAMOTORS', rating: 'BUY', target: 1150, analysts: 28, strongBuy: 12, buy: 10, hold: 6 },
  { symbol: 'RELIANCE', rating: 'BUY', target: 3200, analysts: 32, strongBuy: 15, buy: 12, hold: 5 },
  { symbol: 'SBIN', rating: 'BUY', target: 950, analysts: 25, strongBuy: 10, buy: 11, hold: 4 },
  { symbol: 'ICICIBANK', rating: 'BUY', target: 1250, analysts: 30, strongBuy: 14, buy: 12, hold: 4 },
];

const ALERTS = [
  { id: 'ALT-001', symbol: 'TATAMOTORS', type: 'TARGET 1 HIT', message: '₹1015 target reached - Trail SL to breakeven', severity: 'info', time: '11:28:45', acknowledged: false },
  { id: 'ALT-002', symbol: 'RELIANCE', type: 'STOP LOSS NEAR', message: 'Price approaching ₹2910 SL (2.3% away)', severity: 'warning', time: '11:30:12', acknowledged: false },
  { id: 'ALT-003', symbol: 'SBIN', type: 'VOLUME SPIKE', message: 'Unusual volume: 3.4x avg in last 5 min', severity: 'info', time: '11:25:30', acknowledged: true },
  { id: 'ALT-004', symbol: 'ICICIBANK', type: 'ENTRY TRIGGERED', message: 'ORB 30m breakout confirmed at ₹1092', severity: 'success', time: '11:25:00', acknowledged: false },
];

const formatNumber = (value: number): string => {
  return value.toLocaleString('en-IN');
};

export function TraderDesk() {
  const { subTab } = useParams<{ subTab?: string }>();
  const navigate = useNavigate();
  const { setActiveSubTab } = useAppStore();
  const currentStepId = subTab || 'step-1';
  const currentStep = STEPS.find((s) => s.id === currentStepId) || STEPS[0];
  const quotes = useLiveQuotes(currentStepId === 'step-1' ? SCANNER_RESULTS.map(row => row.symbol)
    : currentStepId === 'step-9' ? ANALYST_CONSENSUS.map(row => row.symbol) : []);
  const currentStepIndex = STEPS.findIndex(s => s.id === currentStepId);
  const [isLoading, setIsLoading] = useState(false);

  const handleStepChange = useCallback((stepId: string) => {
    setActiveSubTab('traderdesk', stepId);
    navigate(`/traderdesk/${stepId}`);
  }, [setActiveSubTab, navigate]);

  const handleNext = useCallback(() => {
    if (currentStepIndex < STEPS.length - 1) {
      handleStepChange(STEPS[currentStepIndex + 1].id);
    }
  }, [currentStepIndex, handleStepChange]);

  const handlePrev = useCallback(() => {
    if (currentStepIndex > 0) {
      handleStepChange(STEPS[currentStepIndex - 1].id);
    }
  }, [currentStepIndex, handleStepChange]);

  const runStep = useCallback(async () => {
    setIsLoading(true);
    await new Promise(resolve => setTimeout(resolve, 500));
    setIsLoading(false);
  }, []);

  const stepContent = {
    'step-1': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Scanner Results</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label={`${currentStep.title} details`} tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Name</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Price</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Change</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Signal</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Score</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Volume</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">TF</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {SCANNER_RESULTS.map((stock, index) => (
                    <tr key={stock.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(stock.symbol)}</td>
                      <td className="px-4 py-3 text-sm text-foreground">{stock.name}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatQuotePrice(quotes.data?.[stock.symbol]?.price)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm" style={{ color: (quotes.data?.[stock.symbol]?.change ?? 0) >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>{formatQuoteChange(quotes.data?.[stock.symbol]?.changePercent)}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="default" size="sm" className="text-[10px]">{stock.signal}</Badge>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <div className="flex items-center justify-center gap-1">
                          <div className="w-16 h-2 bg-muted rounded-full overflow-hidden">
                            <div className="h-full bg-primary rounded-full" style={{ width: `${stock.score}%` }} />
                          </div>
                          <span className="font-bold font-mono text-sm">{stock.score}</span>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{quotes.data?.[stock.symbol]?.volume?.toLocaleString() ?? '—'}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="default" size="sm" className="text-[10px]">{stock.timeframe}</Badge>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <Button size="sm" variant="outline" onClick={() => handleStepChange('step-2')}>Analyze</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-2': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Entry Triggers & Confluence</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label={`${currentStep.title} details`} tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Condition</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Status</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Confluence</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Time</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {ENTRY_TRIGGERS.map((trigger, index) => (
                    <tr key={trigger.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(trigger.symbol)}</td>
                      <td className="px-4 py-3 text-sm text-foreground">{trigger.condition}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge
                          variant={trigger.status === 'TRIGGERED' ? 'success' : trigger.status === 'WATCHING' ? 'warning' : 'default'}
                          size="sm"
                          dot
                        >
                          {trigger.status}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <div className="flex items-center justify-center gap-1">
                          <span className="font-bold font-mono">{trigger.confluence}/5</span>
                          {[...Array(trigger.confluence)].map((_, i) => (
                            <TrendingUp key={i} className="h-3 w-3 text-bullish" />
                          ))}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{trigger.time}</td>
                      <td className="px-4 py-3 text-center">
                        <Button size="sm" variant={trigger.status === 'TRIGGERED' ? 'primary' : 'outline'} onClick={() => handleStepChange('step-3')}>
                          {trigger.status === 'TRIGGERED' ? 'Proceed to Exit' : 'Monitor'}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-3': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Exit Strategy & Targets</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label={`${currentStep.title} details`} tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Entry</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Target 1</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Target 2</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Target 3</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Stop Loss</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Trailing</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">R:R</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {EXIT_LEVELS.map((exit, index) => (
                    <tr key={exit.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(exit.symbol)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatCompactCurrency(exit.entry)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatCompactCurrency(exit.target1)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatCompactCurrency(exit.target2)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{formatCompactCurrency(exit.target3)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-destructive">{formatCompactCurrency(exit.stopLoss)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{exit.trailing}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-primary">{exit.rrRatio}</td>
                      <td className="px-4 py-3 text-center">
                        <Button size="sm" variant="outline" onClick={() => handleStepChange('step-4')}>Next</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-4': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Position Sizing Calculator</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label={`${currentStep.title} details`} tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Capital</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Risk %</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Risk ₹</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Shares</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Pos Value</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Portfolio %</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Leverage</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {POSITION_SIZING.map((pos, index) => (
                    <tr key={pos.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(pos.symbol)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatCompactCurrency(pos.capital)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm">{pos.riskPerTrade}%</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-warning">{formatCompactCurrency(pos.riskAmount)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatNumber(pos.shares)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm font-semibold text-foreground">{formatCompactCurrency(pos.positionValue)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm font-bold text-primary">{pos.portfolioPct}%</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm">{pos.leverage}x</td>
                      <td className="px-4 py-3 text-center">
                        <Button size="sm" variant="outline" onClick={() => handleStepChange('step-5')}>Validate</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-5': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Example Risk Checks</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="space-y-sm">
              {RISK_CHECKS.map((check) => (
                <div key={check.check} className="flex items-center justify-between p-md bg-muted/30 rounded-lg border border-border/50">
                  <div className="flex items-center gap-md">
                    <div className={cn('h-5 w-5 rounded-full flex items-center justify-center', check.status === 'PASS' ? 'bg-bullish/10 text-bullish' : 'bg-warning/10 text-warning')}>
                      {check.status === 'PASS' ? <CheckCircle className="h-3 w-3" /> : <AlertCircle className="h-3 w-3" />}
                    </div>
                    <div>
                      <p className="font-medium text-foreground">{check.check}</p>
                      <p className="text-xs text-muted-foreground">{check.detail}</p>
                    </div>
                  </div>
                  <Badge variant={check.status === 'PASS' ? 'success' : 'warning'} size="sm">{check.status}</Badge>
                </div>
              ))}
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-6': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Sample orders</CardTitle>
            <p className="text-sm text-muted-foreground">Example order states for the workflow preview.</p>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label={`${currentStep.title} details`} tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Order ID</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Type</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Qty</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Price</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Order Type</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Status</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Time</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {PENDING_ORDERS.map((order, index) => (
                    <tr key={order.id} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-mono text-sm text-muted-foreground">{order.id}</td>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(order.symbol)}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant={order.type === 'BUY' ? 'success' : 'destructive'} size="sm" dot>{order.type}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm">{formatNumber(order.qty)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatCompactCurrency(order.price)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm">{order.orderType}</td>
                      <td className="px-4 py-3 text-center">
                        <OrderStateBadge status={order.status} />
                        {order.filled !== undefined && <span className="ml-2 text-xs text-muted-foreground">{order.filled} of {order.qty}</span>}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{order.time}</td>
                      <td className="px-4 py-3 text-center">
                        <Button size="sm" variant="outline" onClick={() => handleStepChange('step-7')}>Next</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-7': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Time Machine - Historical Trade Replay</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label={`${currentStep.title} details`} tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Date</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Side</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Entry</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Exit</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">P&L</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">P&L %</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Duration</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Setup</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {HISTORICAL_TRADES.map((trade, index) => (
                    <tr key={trade.date} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-mono text-sm text-muted-foreground">{trade.date}</td>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(trade.symbol)}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant={trade.side === 'LONG' ? 'success' : 'destructive'} size="sm" dot>{trade.side}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{formatCompactCurrency(trade.entry)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatCompactCurrency(trade.exit)}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-sm" style={{ color: trade.pnl >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>{formatCompactCurrency(trade.pnl)}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-sm" style={{ color: trade.pnlPct >= 0 ? 'var(--color-bullish)' : 'var(--color-bearish)' }}>{formatPercent(trade.pnlPct)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{trade.duration}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="default" size="sm" className="text-[10px]">{trade.setup}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-8': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Institutional Flow Tracker</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label={`${currentStep.title} details`} tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Date</th>
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Type</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Qty</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Price</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Value</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Impact</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {INSTITUTIONAL_FLOWS.map((flow, index) => (
                    <tr key={index} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-mono text-sm text-muted-foreground">{flow.date}</td>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(flow.symbol)}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant={flow.type.includes('BUY') ? 'success' : 'destructive'} size="sm" dot>{flow.type}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm">{flow.qty}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatCompactCurrency(flow.price)}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-sm text-primary">{flow.value}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant={flow.impact === 'HIGH' ? 'destructive' : 'warning'} size="sm">{flow.impact}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-9': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Example Analyst Targets & Price Targets</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="trading-table" role="region" aria-label={`${currentStep.title} details`} tabIndex={0}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-muted/30">
                    <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Rating</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Target</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Current</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Upside</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Analysts</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Strong Buy</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Buy</th>
                    <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Hold</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {ANALYST_CONSENSUS.map((analyst, index) => (
                    <tr key={analyst.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                      <td className="px-4 py-3 font-semibold text-foreground font-mono">{formatStockSymbol(analyst.symbol)}</td>
                      <td className="px-4 py-3 text-center">
                        <Badge variant="success" size="sm" dot>{analyst.rating}</Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm font-bold text-primary">{formatCompactCurrency(analyst.target)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{formatQuotePrice(quotes.data?.[analyst.symbol]?.price)}</td>
                      <td className="px-4 py-3 text-center font-bold font-mono text-sm text-bullish">{quotes.data?.[analyst.symbol]?.price ? formatQuoteChange((analyst.target / quotes.data[analyst.symbol].price - 1) * 100) : '—'}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm">{analyst.analysts}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-bullish">{analyst.strongBuy}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-foreground">{analyst.buy}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{analyst.hold}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
    'step-10': (
      <div className="space-y-md">
        <Card className="card-dashboard">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold">Alerts & Trade Guard</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <div className="space-y-sm">
              {ALERTS.map((alert) => (
                <div key={alert.id} className="flex items-center justify-between p-md bg-muted/30 rounded-lg border border-border/50">
                  <div className="flex items-center gap-md">
                    <div className={cn('h-8 w-8 rounded-full flex items-center justify-center',
                      alert.severity === 'success' ? 'bg-bullish/10 text-bullish' :
                      alert.severity === 'warning' ? 'bg-warning/10 text-warning' :
                      'bg-info/10 text-info'
                    )}>
                      {alert.severity === 'success' ? <CheckCircle className="h-4 w-4" /> :
                       alert.severity === 'warning' ? <AlertCircle className="h-4 w-4" /> :
                       <Bell className="h-4 w-4" />}
                    </div>
                    <div>
                      <p className="font-medium text-foreground flex items-center gap-sm">
                        <span className="font-mono text-muted-foreground">{formatStockSymbol(alert.symbol)}</span>
                        <Badge variant="default" size="sm" className="text-[10px]">{alert.type}</Badge>
                      </p>
                      <p className="text-sm text-muted-foreground">{alert.message}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-sm">
                    <span className="text-xs font-mono text-muted-foreground">{alert.time}</span>
                    {!alert.acknowledged && (
                      <Button size="sm" variant="ghost" disabled>Sample alert</Button>
                    )}
                    {alert.acknowledged && (
                      <Badge variant="success" size="sm" className="text-[10px]">ACK</Badge>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </CardBody>
        </Card>
        <StepNavigation currentStep={currentStep} onNext={handleNext} onPrev={handlePrev} onRun={runStep} isLoading={isLoading} />
      </div>
    ),
  };

  return (
    <div className="trading-workspace space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Compass className="h-6 w-6 text-primary" aria-hidden="true" />
            Trader Desk - 10 Step Workflow
          </h1>
          <p className="text-xs text-muted-foreground">Live stock quotes alongside sample workflows.</p>
          <p className="text-sm text-muted-foreground mt-xs">
            Review example setups, sizing, risk checks, and order outcomes.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <TradeModeBadge mode="sample" />
        </div>
      </div>

      {/* 10-Step Horizontal Stepper */}
      <div className="overflow-x-auto p-2 rounded-lg bg-card border border-border">
        <div className="flex items-center gap-2 min-w-max">
          {STEPS.map((step) => {
            const isSelected = currentStepId === step.id;
            const isCompleted = STEPS.findIndex(s => s.id === currentStepId) > STEPS.findIndex(s => s.id === step.id);
            return (
              <button
                key={step.id}
                type="button"
                onClick={() => handleStepChange(step.id)}
                className={`flex flex-col items-center gap-1 px-3 py-2 rounded-md text-xs font-medium transition-colors ${
                  isSelected
                    ? 'bg-primary text-on-primary font-bold shadow-1'
                    : isCompleted
                    ? 'bg-bullish/10 text-bullish font-semibold'
                    : 'text-muted-foreground hover:bg-muted hover:text-foreground'
                }`}
                style={{ borderLeftColor: step.color }}
              >
                <div className="flex items-center gap-1">
                  <span className={`h-5 w-5 rounded-full flex items-center justify-center text-[10px] font-bold ${
                    isSelected ? 'bg-black text-white' : isCompleted ? 'bg-bullish text-white' : 'bg-muted-foreground/20 text-foreground'
                  }`}>
                    {isCompleted ? <CheckCircle className="h-3 w-3" /> : step.num}
                  </span>
                </div>
                <span className="whitespace-nowrap">{step.title}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Step Detail View */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
          <div>
            <CardTitle className="text-base font-semibold flex items-center gap-sm">
              <span className="h-6 w-6 rounded-lg flex items-center justify-center text-white font-bold text-sm" style={{ backgroundColor: currentStep.color }}>
                {currentStep.num}
              </span>
              Step {currentStep.num}: {currentStep.title}
            </CardTitle>
            <p className="text-xs text-muted-foreground mt-0.5">{currentStep.desc}</p>
          </div>
          <Badge variant="info" size="sm">STEP {currentStep.num} OF {STEPS.length}</Badge>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg pt-0">
          {stepContent[currentStepId as keyof typeof stepContent]}
        </CardBody>
      </Card>
    </div>
  );
}

function StepNavigation({ currentStep, onNext, onPrev, onRun, isLoading }: {
  currentStep: typeof STEPS[0];
  onNext: () => void;
  onPrev: () => void;
  onRun: () => void;
  isLoading: boolean;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 pt-md border-t border-border/50">
      <div className="flex items-center gap-sm">
        <Button variant="outline" size="sm" onClick={onPrev} disabled={currentStep.num === 1}>
          <ChevronLeft className="h-4 w-4 mr-1" />
          Previous
        </Button>
        <Button variant="primary" size="sm" onClick={onRun} disabled={isLoading} className="ml-2">
          {isLoading ? (
            <>
              <span className="animate-spin h-4 w-4 border-2 border-current border-t-transparent rounded-full mr-1" />
              Running...
            </>
          ) : (
            <>
              <Zap className="h-4 w-4 mr-1" />
              Preview step
            </>
          )}
        </Button>
      </div>
      <div className="flex items-center gap-sm">
        <Button variant="primary" size="sm" onClick={onNext} disabled={currentStep.num === STEPS.length}>
          Next
          <ChevronRight className="h-4 w-4 ml-1" />
        </Button>
      </div>
    </div>
  );
}

export default TraderDesk;