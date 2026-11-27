'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Sparkles, Brain, TrendingUp, TrendingDown, Target, RefreshCw, ExternalLink, Zap, Lightbulb, BarChart2, FileText, Search, Filter, ChevronRight, AlertTriangle } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';
import { Tabs, TabList, TabTrigger, TabContent } from '@/components/ui/tabs';

type AnalysisType = 'fundamental' | 'technical' | 'sentiment' | 'predictive' | 'all';
type TimeHorizon = 'intraday' | 'swing' | 'positional' | 'longterm';

interface AIInsight {
  id: string;
  symbol: string;
  name: string;
  type: AnalysisType;
  headline: string;
  summary: string;
  confidence: number;
  timeHorizon: TimeHorizon;
  targetPrice?: number;
  currentPrice: number;
  upside?: number;
  keyDrivers: string[];
  risks: string[];
  generatedAt: string;
  model: string;
}

interface Prediction {
  symbol: string;
  name: string;
  currentPrice: number;
  predictedPrice: number;
  changePercent: number;
  confidence: number;
  horizon: TimeHorizon;
  direction: 'UP' | 'DOWN' | 'NEUTRAL';
  factors: { factor: string; impact: 'positive' | 'negative' | 'neutral'; weight: number }[];
}

const MOCK_INSIGHTS: AIInsight[] = [
  {
    id: '1',
    symbol: 'TATAMOTORS',
    name: 'Tata Motors Ltd',
    type: 'technical',
    headline: 'ORB Breakout with Volume Confirmation - High Probability Long',
    summary: 'Stock broke 15-min opening range high at ₹982.50 with 3.4x average volume. Supertrend flipped bullish on daily. RSI at 68.5 showing momentum without overbought.',
    confidence: 92,
    timeHorizon: 'intraday',
    targetPrice: 1015,
    currentPrice: 985.40,
    upside: 3.0,
    keyDrivers: ['ORB 15m Breakout', 'Volume 3.4x Avg', 'Supertrend Bullish', 'RSI Momentum'],
    risks: ['Market-wide profit taking', 'Auto sector rotation'],
    generatedAt: '2024-11-27T11:15:00Z',
    model: 'Technical Confluence Engine v3.2',
  },
  {
    id: '2',
    symbol: 'RELIANCE',
    name: 'Reliance Industries Ltd',
    type: 'fundamental',
    headline: 'Q3 Beat Driven by O2C Margin Expansion - Raising Target to ₹3,200',
    summary: 'Q3 EBITDA beat 4% on refining margin improvement. Retail revenue growth 19% YoY. Jio ARPU expansion visible. FCF generation strong at ₹12,400 cr.',
    confidence: 88,
    timeHorizon: 'positional',
    targetPrice: 3200,
    currentPrice: 2980.40,
    upside: 7.4,
    keyDrivers: ['O2C Margin Expansion', 'Retail Growth 19%', 'Jio ARPU Upside', 'FCF Strength'],
    risks: ['Crude Oil Volatility', 'Regulatory Changes', 'Global Recession Risk'],
    generatedAt: '2024-11-27T09:45:00Z',
    model: 'Fundamental Valuation Model v2.1',
  },
  {
    id: '3',
    symbol: 'SBIN',
    name: 'State Bank of India',
    type: 'fundamental',
    headline: 'Asset Quality Improvement Accelerates - Target ₹950',
    summary: 'Gross NPA at 2.12% (vs 2.45% YoY). Credit cost at 0.45%. NIM stable at 3.4%. RoA at 1.02%. Valuation at 0.9x P/ABV attractive.',
    confidence: 85,
    timeHorizon: 'longterm',
    targetPrice: 950,
    currentPrice: 825.40,
    upside: 15.1,
    keyDrivers: ['NPA Improvement', 'Low Credit Cost', 'Stable NIM', 'Cheap Valuation'],
    risks: ['PSU Bank Governance', 'Election Cycle', 'Agri Loan Waivers'],
    generatedAt: '2024-11-27T08:50:00Z',
    model: 'Banking Sector Model v1.8',
  },
  {
    id: '4',
    symbol: 'INFY',
    name: 'Infosys Ltd',
    type: 'sentiment',
    headline: 'Guidance Cut Triggers Negative Sentiment - Avoid Near Term',
    summary: 'FY25 revenue guidance cut to 4-7% from 4-7.5%. Deal TCV declining. Margin pressure from wage hikes. Analyst downgrades likely.',
    confidence: 78,
    timeHorizon: 'swing',
    targetPrice: 1750,
    currentPrice: 1845.00,
    upside: -5.1,
    keyDrivers: ['Guidance Reduction', 'Deal Wins Slowdown', 'Margin Headwinds'],
    risks: ['Potential Buyback', 'Rupee Depreciation Benefit', 'AI Deal Pipeline'],
    generatedAt: '2024-11-27T08:30:00Z',
    model: 'Sentiment Analysis Engine v2.0',
  },
  {
    id: '5',
    symbol: 'HDFCBANK',
    name: 'HDFC Bank Ltd',
    type: 'predictive',
    headline: 'Merger Integration Ahead of Schedule - ML Model Predicts 12% Upside',
    summary: 'Ensemble model (XGBoost + LSTM) predicts 12% return over 6 months. Key features: deposit growth, NIM stability, cross-sell revenue. Probability weighted.',
    confidence: 82,
    timeHorizon: 'positional',
    targetPrice: 1950,
    currentPrice: 1742.60,
    upside: 11.9,
    keyDrivers: ['Deposit Growth', 'Cross-sell Revenue', 'Merger Synergies', 'NIM Defense'],
    risks: ['Liquidity Tightening', 'Competition Intensifying', 'Tech Spend'],
    generatedAt: '2024-11-27T07:30:00Z',
    model: 'Predictive ML Ensemble v4.0',
  },
  {
    id: '6',
    symbol: 'BAJFINANCE',
    name: 'Bajaj Finance Ltd',
    type: 'technical',
    headline: 'Cup & Handle Breakout - Target ₹7,800',
    summary: 'Weekly chart shows cup & handle pattern completing. Breakout above ₹7,250 with volume. RSI 69.1. 20-week EMA support holding.',
    confidence: 87,
    timeHorizon: 'swing',
    targetPrice: 7800,
    currentPrice: 7245.60,
    upside: 7.6,
    keyDrivers: ['Cup & Handle Pattern', 'Volume Breakout', 'EMA Support', 'Relative Strength'],
    risks: ['NBFC Sector Risk', 'Interest Rate Cycle', 'Asset Quality'],
    generatedAt: '2024-11-26T16:45:00Z',
    model: 'Pattern Recognition AI v1.5',
  },
];

const MOCK_PREDICTIONS: Prediction[] = [
  { symbol: 'TATAMOTORS', name: 'Tata Motors', currentPrice: 985.40, predictedPrice: 1025, changePercent: 4.0, confidence: 85, horizon: 'intraday', direction: 'UP', factors: [{ factor: 'ORB Breakout', impact: 'positive', weight: 0.35 }, { factor: 'Volume Surge', impact: 'positive', weight: 0.25 }, { factor: 'Auto Sector Momentum', impact: 'positive', weight: 0.20 }, { factor: 'Market Beta', impact: 'neutral', weight: 0.20 }] },
  { symbol: 'RELIANCE', name: 'Reliance', currentPrice: 2980.40, predictedPrice: 3150, changePercent: 5.7, confidence: 82, horizon: 'swing', direction: 'UP', factors: [{ factor: 'O2C Margin', impact: 'positive', weight: 0.30 }, { factor: 'Retail Growth', impact: 'positive', weight: 0.25 }, { factor: 'Jio Monetization', impact: 'positive', weight: 0.20 }, { factor: 'Crude Price', impact: 'negative', weight: 0.25 }] },
  { symbol: 'SBIN', name: 'SBI', currentPrice: 825.40, predictedPrice: 890, changePercent: 7.8, confidence: 78, horizon: 'positional', direction: 'UP', factors: [{ factor: 'Asset Quality', impact: 'positive', weight: 0.35 }, { factor: 'Credit Growth', impact: 'positive', weight: 0.25 }, { factor: 'Valuation', impact: 'positive', weight: 0.20 }, { factor: 'PSU Risk', impact: 'negative', weight: 0.20 }] },
  { symbol: 'INFY', name: 'Infosys', currentPrice: 1845.00, predictedPrice: 1780, changePercent: -3.5, confidence: 75, horizon: 'swing', direction: 'DOWN', factors: [{ factor: 'Guidance Cut', impact: 'negative', weight: 0.40 }, { factor: 'Deal Slowdown', impact: 'negative', weight: 0.30 }, { factor: 'Margin Pressure', impact: 'negative', weight: 0.20 }, { factor: 'Buyback Hope', impact: 'positive', weight: 0.10 }] },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', currentPrice: 1742.60, predictedPrice: 1920, changePercent: 10.2, confidence: 80, horizon: 'positional', direction: 'UP', factors: [{ factor: 'Merger Synergy', impact: 'positive', weight: 0.30 }, { factor: 'Deposit Franchise', impact: 'positive', weight: 0.25 }, { factor: 'Cross-sell', impact: 'positive', weight: 0.20 }, { factor: 'Liquidity', impact: 'negative', weight: 0.25 }] },
];

const MODEL_PERFORMANCE = [
  { model: 'Technical Confluence v3.2', accuracy: 72.4, sharpe: 1.85, totalCalls: 1247, winRate: 68.2, avgReturn: 3.2 },
  { model: 'Fundamental Valuation v2.1', accuracy: 68.9, sharpe: 1.42, totalCalls: 892, winRate: 64.5, avgReturn: 4.8 },
  { model: 'Sentiment Analysis v2.0', accuracy: 65.1, sharpe: 1.18, totalCalls: 2156, winRate: 61.8, avgReturn: 2.1 },
  { model: 'Predictive ML Ensemble v4.0', accuracy: 74.8, sharpe: 2.15, totalCalls: 567, winRate: 71.3, avgReturn: 5.6 },
  { model: 'Pattern Recognition v1.5', accuracy: 69.3, sharpe: 1.56, totalCalls: 432, winRate: 66.7, avgReturn: 3.8 },
];

const formatCurrency = (value: number): string => {
  if (value >= 1_00_00_000) return `₹${(value / 1_00_00_000).toFixed(2)} Cr`;
  if (value >= 1_00_000) return `₹${(value / 1_00_000).toFixed(2)} L`;
  if (value >= 1_000) return `₹${(value / 1_000).toFixed(1)} K`;
  return `₹${value.toLocaleString('en-IN')}`;
};

const formatPercent = (value: number): string => {
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
};

const formatDate = (dateStr: string): string => {
  const date = new Date(dateStr);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);

  if (diffMins < 1) return 'Just now';
  if (diffMins < 60) return `${diffMins}m ago`;
  if (diffHours < 24) return `${diffHours}h ago`;
  return date.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
};

const TYPE_COLORS: Record<AnalysisType, string> = {
  fundamental: 'text-blue-400',
  technical: 'text-green-400',
  sentiment: 'text-purple-400',
  predictive: 'text-orange-400',
  all: 'text-muted-foreground',
};

const TYPE_ICONS: Record<AnalysisType, typeof Brain | typeof TrendingUp | typeof Lightbulb | typeof Zap> = {
  fundamental: Brain,
  technical: TrendingUp,
  sentiment: Lightbulb,
  predictive: Zap,
  all: Brain,
};

export function AIAnalysis() {
  const [isLoading, setIsLoading] = useState(true);
  const [typeFilter, setTypeFilter] = useState<AnalysisType>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [activeTab, setActiveTab] = useState<'insights' | 'predictions' | 'models'>('insights');

  const handleTabChange = useCallback((value: string) => {
    setActiveTab(value as 'insights' | 'predictions' | 'models');
  }, []);
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setLastUpdated(new Date());
    } catch {
      // Error handling
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const filteredInsights = useMemo(() => {
    let result = [...MOCK_INSIGHTS];

    if (typeFilter !== 'all') {
      result = result.filter(i => i.type === typeFilter);
    }

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(i =>
        i.symbol.toLowerCase().includes(query) ||
        i.name.toLowerCase().includes(query) ||
        i.headline.toLowerCase().includes(query) ||
        i.keyDrivers.some(d => d.toLowerCase().includes(query))
      );
    }

    return result.sort((a, b) => b.confidence - a.confidence);
  }, [typeFilter, searchQuery]);

  const typeCounts = useMemo(() => ({
    fundamental: MOCK_INSIGHTS.filter(i => i.type === 'fundamental').length,
    technical: MOCK_INSIGHTS.filter(i => i.type === 'technical').length,
    sentiment: MOCK_INSIGHTS.filter(i => i.type === 'sentiment').length,
    predictive: MOCK_INSIGHTS.filter(i => i.type === 'predictive').length,
    all: MOCK_INSIGHTS.length,
  }), []);

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Sparkles className="h-6 w-6 text-warning" aria-hidden="true" />
            AI Analysis & Predictions
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            LLM-powered fundamental analysis, technical patterns, sentiment scoring, and ML predictions
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
          </span>
        </div>
      </div>

      {/* Type Filter Pills */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-wrap gap-sm">
            {[
              { value: 'all', label: 'All', icon: Sparkles, count: typeCounts.all },
              { value: 'fundamental', label: 'Fundamental', icon: Brain, count: typeCounts.fundamental },
              { value: 'technical', label: 'Technical', icon: TrendingUp, count: typeCounts.technical },
              { value: 'sentiment', label: 'Sentiment', icon: Lightbulb, count: typeCounts.sentiment },
              { value: 'predictive', label: 'Predictive', icon: Zap, count: typeCounts.predictive },
            ].map((type) => (
              <Button
                key={type.value}
                variant={typeFilter === type.value ? 'primary' : 'outline'}
                size="sm"
                onClick={() => setTypeFilter(type.value as AnalysisType)}
                className="transition-colors flex items-center gap-1"
              >
                <type.icon className="h-3.5 w-3.5" style={{ color: TYPE_COLORS[type.value as AnalysisType] }} />
                {type.label}
                <Badge variant="default" size="sm" className="text-[10px]">{type.count}</Badge>
              </Button>
            ))}
            <div className="flex-1 min-w-[200px] max-w-md ml-auto">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
                <Input
                  type="text"
                  placeholder="Search symbols, headlines, drivers..."
                  value={searchQuery}
                  onChange={e => setSearchQuery(e.target.value)}
                  className="pl-9 h-9"
                />
              </div>
            </div>
          </div>
        </CardBody>
      </Card>

      {/* Tabs */}
      <Tabs value={activeTab} onValueChange={handleTabChange} className="space-y-md">
        <TabList className="grid grid-cols-3">
          <TabTrigger value="insights" className="flex items-center gap-1">
            <FileText className="h-3.5 w-3.5" />
            AI Insights
          </TabTrigger>
          <TabTrigger value="predictions" className="flex items-center gap-1">
            <Target className="h-3.5 w-3.5" />
            Price Predictions
          </TabTrigger>
          <TabTrigger value="models" className="flex items-center gap-1">
            <BarChart2 className="h-3.5 w-3.5" />
            Model Performance
          </TabTrigger>
        </TabList>

        <TabContent value="insights" className="space-y-md">
          {isLoading ? (
            <div className="space-y-md">
              {[1, 2, 3].map(i => <InsightSkeleton key={i} />)}
            </div>
          ) : filteredInsights.length === 0 ? (
            <Card className="card-dashboard">
              <CardBody className="p-lg text-center">
                <Filter className="h-12 w-12 text-muted-foreground/50 mx-auto mb-md" />
                <p className="text-muted-foreground">No insights match your filters</p>
              </CardBody>
            </Card>
          ) : (
            filteredInsights.map((insight, index) => (
              <InsightCard key={insight.id} insight={insight} index={index} />
            ))
          )}
        </TabContent>

        <TabContent value="predictions" className="space-y-md">
          {isLoading ? (
            <div className="space-y-md">
              {[1, 2, 3].map(i => <PredictionSkeleton key={i} />)}
            </div>
          ) : (
            MOCK_PREDICTIONS.map((pred, index) => (
              <PredictionCard key={pred.symbol} prediction={pred} index={index} />
            ))
          )}
        </TabContent>

        <TabContent value="models" className="space-y-md">
          <Card className="card-dashboard">
            <CardHeader className="p-0 pb-lg px-lg">
              <CardTitle className="text-base font-semibold">AI Model Performance Tracker</CardTitle>
            </CardHeader>
            <CardBody className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full" role="table">
                  <thead>
                    <tr className="border-b border-border bg-muted/30">
                      <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Model</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Accuracy</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Sharpe</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Total Calls</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Win Rate</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Avg Return</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {MODEL_PERFORMANCE.map((model, index) => (
                      <tr key={model.model} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                        <td className="px-4 py-3 font-medium text-foreground">{model.model}</td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-primary">{model.accuracy.toFixed(1)}%</td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-primary">{model.sharpe.toFixed(2)}</td>
                        <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">{model.totalCalls.toLocaleString()}</td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-bullish">{model.winRate.toFixed(1)}%</td>
                        <td className="px-4 py-3 text-center font-bold font-mono text-bullish">{formatPercent(model.avgReturn)}</td>
                        <td className="px-4 py-3 text-center">
                          <Badge variant="success" size="sm" dot>ACTIVE</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardBody>
          </Card>
        </TabContent>
      </Tabs>
    </div>
  );
}

function InsightCard({ insight, index }: { insight: AIInsight; index: number }) {
  const TypeIcon = TYPE_ICONS[insight.type];
  const typeColor = TYPE_COLORS[insight.type];
  const isPositive = insight.upside && insight.upside > 0;
  const DirectionIcon = isPositive ? TrendingUp : TrendingDown;
  const directionColor = isPositive ? 'text-bullish' : 'text-bearish';

  return (
    <Card className={cn('card-dashboard hover:shadow-2 transition-shadow', index % 2 === 0 ? 'bg-muted/20' : '')}>
      <CardBody className="p-lg">
        <div className="flex flex-col lg:flex-row lg:items-start gap-md">
          <div className="flex-1 min-w-0">
            <div className="flex items-start justify-between gap-md mb-sm">
              <div className="flex items-center gap-sm flex-wrap">
                <TypeIcon className="h-4 w-4" style={{ color: typeColor }} />
                <Badge variant="default" size="sm" className="text-[10px]" style={{ color: typeColor }}>
                  {insight.type.charAt(0).toUpperCase() + insight.type.slice(1)}
                </Badge>
                <Badge variant="default" size="sm" className="text-[10px] text-muted-foreground">
                  {insight.timeHorizon.charAt(0).toUpperCase() + insight.timeHorizon.slice(1)}
                </Badge>
              </div>
              <div className="flex items-center gap-sm shrink-0">
                <div className="text-right">
                  <p className="font-bold font-mono text-lg text-primary">{insight.confidence}%</p>
                  <p className="text-xs text-muted-foreground">Confidence</p>
                </div>
              </div>
            </div>

            <h3 className="text-lg font-semibold text-foreground mb-sm flex items-center gap-sm">
              <span className="font-mono text-primary">{insight.symbol}</span>
              <span className="text-muted-foreground">{insight.name}</span>
            </h3>
            <p className="text-sm text-muted-foreground mb-md line-clamp-2">{insight.summary}</p>

            <div className="flex flex-wrap gap-sm mb-md">
              {insight.keyDrivers.slice(0, 4).map((driver, i) => (
                <Badge key={i} variant="default" size="sm" className="text-[10px] bg-bullish/10 text-bullish">
                  {driver}
                </Badge>
              ))}
              {insight.keyDrivers.length > 4 && (
                <Badge variant="default" size="sm" className="text-[10px] text-muted-foreground">
                  +{insight.keyDrivers.length - 4} more
                </Badge>
              )}
            </div>

            <div className="flex items-center gap-md text-xs text-muted-foreground">
              <span className="flex items-center gap-1">
                <Sparkles className="h-3 w-3" />
                {insight.model}
              </span>
              <span className="flex items-center gap-1">
                <ChevronRight className="h-3 w-3" />
                {formatDate(insight.generatedAt)}
              </span>
            </div>
          </div>

          <div className="lg:w-64 shrink-0 space-y-md">
            {insight.targetPrice && insight.upside !== undefined && (
              <div className="p-md bg-muted/50 rounded-lg text-center">
                <p className="text-xs text-muted-foreground">Current</p>
                <p className="font-bold font-mono text-lg text-foreground">{formatCurrency(insight.currentPrice)}</p>
                <p className="text-xs text-muted-foreground mt-1">Target</p>
                <p className="font-bold font-mono text-lg text-primary">{formatCurrency(insight.targetPrice)}</p>
                <div className="mt-sm flex items-center justify-center gap-1">
                  <DirectionIcon className={cn('h-4 w-4', directionColor)} />
                  <span className={cn('font-bold font-mono', directionColor)}>{formatPercent(insight.upside)}</span>
                </div>
              </div>
            )}

            {insight.risks.length > 0 && (
              <div className="p-md bg-muted/50 rounded-lg">
                <p className="text-xs font-medium text-destructive mb-sm flex items-center gap-1">
                  <AlertTriangle className="h-3 w-3" />
                  Key Risks
                </p>
                <ul className="space-y-1 text-xs text-muted-foreground">
                  {insight.risks.slice(0, 2).map((risk, i) => (
                    <li key={i} className="flex items-center gap-1">
                      <span className="h-1 w-1 rounded-full bg-destructive" />
                      {risk}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <Button variant="outline" size="sm" className="w-full">
              <ExternalLink className="h-3.5 w-3.5 mr-1" />
              View Full Analysis
            </Button>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}

function InsightSkeleton() {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg">
        <div className="space-y-sm">
          <div className="h-6 bg-muted animate-pulse rounded w-1/4" />
          <div className="h-5 bg-muted animate-pulse rounded w-1/2" />
          <div className="h-4 bg-muted animate-pulse rounded w-3/4" />
          <div className="h-4 bg-muted animate-pulse rounded w-1/2" />
        </div>
      </CardBody>
    </Card>
  );
}

function PredictionCard({ prediction, index }: { prediction: Prediction; index: number }) {
  const directionColor = prediction.direction === 'UP' ? 'text-bullish' : prediction.direction === 'DOWN' ? 'text-bearish' : 'text-warning';
  const DirectionIcon = prediction.direction === 'UP' ? TrendingUp : prediction.direction === 'DOWN' ? TrendingDown : AlertTriangle;

  return (
    <Card className={cn('card-dashboard hover:shadow-2 transition-shadow', index % 2 === 0 ? 'bg-muted/20' : '')}>
      <CardBody className="p-lg">
        <div className="flex flex-col lg:flex-row lg:items-center gap-md">
          <div className="flex items-center gap-md flex-1">
            <div className={cn('h-10 w-10 rounded-full flex items-center justify-center', directionColor === 'text-bullish' ? 'bg-bullish/10' : directionColor === 'text-bearish' ? 'bg-bearish/10' : 'bg-warning/10')}>
              <DirectionIcon className={cn('h-5 w-5', directionColor)} />
            </div>
            <div>
              <p className="font-bold text-foreground flex items-center gap-sm">
                <span className="font-mono">{prediction.symbol}</span>
                <Badge variant="default" size="sm" className="text-[10px] text-muted-foreground">
                  {prediction.horizon.charAt(0).toUpperCase() + prediction.horizon.slice(1)}
                </Badge>
              </p>
              <p className="text-sm text-muted-foreground">{prediction.name}</p>
            </div>
          </div>

          <div className="flex items-center gap-md lg:w-64">
            <div className="text-center flex-1">
              <p className="text-xs text-muted-foreground">Current</p>
              <p className="font-bold font-mono text-lg text-foreground">{formatCurrency(prediction.currentPrice)}</p>
            </div>
            <div className="text-center flex-1">
              <p className="text-xs text-muted-foreground">Predicted</p>
              <p className="font-bold font-mono text-lg text-primary">{formatCurrency(prediction.predictedPrice)}</p>
            </div>
            <div className="text-center flex-1">
              <p className="text-xs text-muted-foreground">Change</p>
              <p className={cn('font-bold font-mono text-lg', directionColor)}>
                {formatPercent(prediction.changePercent)}
              </p>
            </div>
            <div className="text-center flex-1 shrink-0">
              <p className="text-xs text-muted-foreground">Confidence</p>
              <p className="font-bold font-mono text-lg text-primary">{prediction.confidence}%</p>
            </div>
          </div>
        </div>

        <div className="mt-md pt-md border-t border-border/50">
          <div className="flex flex-wrap gap-sm">
            {prediction.factors.map((factor, i) => (
              <Badge
                key={i}
                variant={factor.impact === 'positive' ? 'success' : factor.impact === 'negative' ? 'destructive' : 'default'}
                size="sm"
                className="text-[10px]"
                dot
              >
                {factor.factor} ({(factor.weight * 100).toFixed(0)}%)
              </Badge>
            ))}
          </div>
        </div>
      </CardBody>
    </Card>
  );
}

function PredictionSkeleton() {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg">
        <div className="flex items-center gap-md">
          <div className="h-10 w-10 rounded-full bg-muted animate-pulse" />
          <div className="flex-1 space-y-sm">
            <div className="h-5 bg-muted animate-pulse rounded w-1/4" />
            <div className="h-4 bg-muted animate-pulse rounded w-1/3" />
          </div>
          <div className="h-8 w-20 bg-muted animate-pulse rounded" />
          <div className="h-8 w-20 bg-muted animate-pulse rounded" />
          <div className="h-8 w-20 bg-muted animate-pulse rounded" />
        </div>
      </CardBody>
    </Card>
  );
}


export default AIAnalysis;