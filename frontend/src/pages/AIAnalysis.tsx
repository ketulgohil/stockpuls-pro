import { FeedEntry, FeedStatus, FeedTime, formatFeedTime } from '@/features/feeds/FeedEntry';
import '@/features/feeds/feeds.css';
import { ResearchTableRegion } from '@/features/research/researchTable';
import '@/features/research/research.css';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useState, useMemo } from 'react';
import { Sparkles, Brain, TrendingUp, Target, RefreshCw, Zap, Lightbulb, BarChart2, FileText, Search, Filter } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn, formatPercent } from '@/components/ui/cn';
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
  upside?: number;
  keyDrivers: string[];
  risks: string[];
  generatedAt: string;
  model: string;
}

interface Prediction {
  symbol: string;
  name: string;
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
    upside: 7.6,
    keyDrivers: ['Cup & Handle Pattern', 'Volume Breakout', 'EMA Support', 'Relative Strength'],
    risks: ['NBFC Sector Risk', 'Interest Rate Cycle', 'Asset Quality'],
    generatedAt: '2024-11-26T16:45:00Z',
    model: 'Pattern Recognition AI v1.5',
  },
];

const MOCK_PREDICTIONS: Prediction[] = [
  { symbol: 'TATAMOTORS', name: 'Tata Motors', predictedPrice: 1025, changePercent: 4.0, confidence: 85, horizon: 'intraday', direction: 'UP', factors: [{ factor: 'ORB Breakout', impact: 'positive', weight: 0.35 }, { factor: 'Volume Surge', impact: 'positive', weight: 0.25 }, { factor: 'Auto Sector Momentum', impact: 'positive', weight: 0.20 }, { factor: 'Market Beta', impact: 'neutral', weight: 0.20 }] },
  { symbol: 'RELIANCE', name: 'Reliance', predictedPrice: 3150, changePercent: 5.7, confidence: 82, horizon: 'swing', direction: 'UP', factors: [{ factor: 'O2C Margin', impact: 'positive', weight: 0.30 }, { factor: 'Retail Growth', impact: 'positive', weight: 0.25 }, { factor: 'Jio Monetization', impact: 'positive', weight: 0.20 }, { factor: 'Crude Price', impact: 'negative', weight: 0.25 }] },
  { symbol: 'SBIN', name: 'SBI', predictedPrice: 890, changePercent: 7.8, confidence: 78, horizon: 'positional', direction: 'UP', factors: [{ factor: 'Asset Quality', impact: 'positive', weight: 0.35 }, { factor: 'Credit Growth', impact: 'positive', weight: 0.25 }, { factor: 'Valuation', impact: 'positive', weight: 0.20 }, { factor: 'PSU Risk', impact: 'negative', weight: 0.20 }] },
  { symbol: 'INFY', name: 'Infosys', predictedPrice: 1780, changePercent: -3.5, confidence: 75, horizon: 'swing', direction: 'DOWN', factors: [{ factor: 'Guidance Cut', impact: 'negative', weight: 0.40 }, { factor: 'Deal Slowdown', impact: 'negative', weight: 0.30 }, { factor: 'Margin Pressure', impact: 'negative', weight: 0.20 }, { factor: 'Buyback Hope', impact: 'positive', weight: 0.10 }] },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', predictedPrice: 1920, changePercent: 10.2, confidence: 80, horizon: 'positional', direction: 'UP', factors: [{ factor: 'Merger Synergy', impact: 'positive', weight: 0.30 }, { factor: 'Deposit Franchise', impact: 'positive', weight: 0.25 }, { factor: 'Cross-sell', impact: 'positive', weight: 0.20 }, { factor: 'Liquidity', impact: 'negative', weight: 0.25 }] },
];

const MODEL_PERFORMANCE = [
  { model: 'Technical Confluence v3.2', accuracy: 72.4, sharpe: 1.85, totalCalls: 1247, winRate: 68.2, avgReturn: 3.2 },
  { model: 'Fundamental Valuation v2.1', accuracy: 68.9, sharpe: 1.42, totalCalls: 892, winRate: 64.5, avgReturn: 4.8 },
  { model: 'Sentiment Analysis v2.0', accuracy: 65.1, sharpe: 1.18, totalCalls: 2156, winRate: 61.8, avgReturn: 2.1 },
  { model: 'Predictive ML Ensemble v4.0', accuracy: 74.8, sharpe: 2.15, totalCalls: 567, winRate: 71.3, avgReturn: 5.6 },
  { model: 'Pattern Recognition v1.5', accuracy: 69.3, sharpe: 1.56, totalCalls: 432, winRate: 66.7, avgReturn: 3.8 },
];

export function AIAnalysis() {
  const quotes = useLiveQuotes([...MOCK_INSIGHTS, ...MOCK_PREDICTIONS].map(row => row.symbol));
  const [typeFilter, setTypeFilter] = useState<AnalysisType>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [activeTab, setActiveTab] = useState<'insights' | 'predictions' | 'models'>('insights');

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

    return result.sort((a, b) => b.generatedAt.localeCompare(a.generatedAt) || a.id.localeCompare(b.id));
  }, [typeFilter, searchQuery]);

  const typeCounts = useMemo(() => ({
    fundamental: MOCK_INSIGHTS.filter(i => i.type === 'fundamental').length,
    technical: MOCK_INSIGHTS.filter(i => i.type === 'technical').length,
    sentiment: MOCK_INSIGHTS.filter(i => i.type === 'sentiment').length,
    predictive: MOCK_INSIGHTS.filter(i => i.type === 'predictive').length,
    all: MOCK_INSIGHTS.length,
  }), []);

  return (
    <div className="feed-workspace space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Sparkles className="h-6 w-6 text-warning" aria-hidden="true" />
            AI Analysis & Predictions
          </h1>
          <p className="text-sm text-muted-foreground">Sample AI-generated insights and forecasts alongside market quotes.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <FeedStatus variant="info">Sample AI analysis</FeedStatus>
          <Button variant="outline" size="sm" onClick={() => { if (!quotes.isFetching) void quotes.refetch(); }} aria-disabled={quotes.isFetching}>
            <RefreshCw className={cn('h-4 w-4', quotes.isFetching && 'animate-spin')} aria-hidden="true" />
            Refresh quotes
          </Button>
        </div>
      </div>
      <p role="status" className="min-h-5 text-xs text-muted-foreground">
        {quotes.isError ? 'Market quotes unavailable.' : quotes.dataUpdatedAt
          ? `Quotes received ${formatFeedTime(quotes.dataUpdatedAt)}` : 'Waiting for market quotes.'}
      </p>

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
                aria-pressed={typeFilter === type.value}
                className="transition-colors flex items-center gap-1"
              >
                <type.icon className="h-3.5 w-3.5" aria-hidden="true" />
                {type.label}
                <Badge variant="default" size="sm" className="text-[10px]">{type.count}</Badge>
              </Button>
            ))}
            <div className="flex-1 min-w-[200px] max-w-md ml-auto">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
                <Input
                  type="text"
                  aria-label="Search AI insights"
                  placeholder="Search symbols, headlines, or drivers…"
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
      <Tabs value={activeTab} onValueChange={value => setActiveTab(value as typeof activeTab)} className="space-y-md">
        <TabList className="w-full" aria-label="AI analysis sections">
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
          {filteredInsights.length === 0 ? (
            <Card className="card-dashboard">
              <CardBody className="p-lg text-center">
                <Filter className="h-12 w-12 text-muted-foreground/50 mx-auto mb-md" />
                <p className="text-muted-foreground">No insights match your filters</p>
              </CardBody>
            </Card>
          ) : (
            filteredInsights.map(insight => (
              <InsightCard key={insight.id} insight={insight} quotePrice={quotes.data?.[insight.symbol]?.price} />
            ))
          )}
        </TabContent>

        <TabContent value="predictions" className="space-y-md">
          {MOCK_PREDICTIONS.map(prediction => (
            <PredictionCard key={prediction.symbol} prediction={prediction} quotePrice={quotes.data?.[prediction.symbol]?.price} />
          ))}
        </TabContent>

        <TabContent value="models" className="space-y-md">
          <Card className="card-dashboard">
            <CardHeader className="p-0 pb-lg px-lg">
              <CardTitle className="text-base font-semibold">Sample model metrics</CardTitle>
            </CardHeader>
            <CardBody className="p-0">
              <ResearchTableRegion label="Sample model performance, scroll for more columns">
                <table className="w-full text-sm" aria-label="Sample model metrics">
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
                        <td className="px-4 py-3 text-right font-semibold tabular-nums text-primary">{model.accuracy.toFixed(1)}%</td>
                        <td className="px-4 py-3 text-right font-semibold tabular-nums text-primary">{model.sharpe.toFixed(2)}</td>
                        <td className="px-4 py-3 text-right tabular-nums text-sm text-muted-foreground">{model.totalCalls.toLocaleString('en-IN')}</td>
                        <td className="px-4 py-3 text-right font-semibold tabular-nums text-bullish">{model.winRate.toFixed(1)}%</td>
                        <td className="px-4 py-3 text-right font-semibold tabular-nums text-bullish">{formatPercent(model.avgReturn)}</td>
                        <td className="px-4 py-3 text-center">
                          <FeedStatus>Sample</FeedStatus>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ResearchTableRegion>
            </CardBody>
          </Card>
        </TabContent>
      </Tabs>
    </div>
  );
}

function InsightCard({ insight, quotePrice }: { insight: AIInsight; quotePrice?: number }) {
  return <FeedEntry instrument={insight.symbol} title={insight.headline} reason={insight.summary}
    metadata={<><span>{insight.name}</span><span>Sample generated <FeedTime value={insight.generatedAt} /></span><span>{insight.model}</span></>}
    status={<><FeedStatus variant="info">Sample AI insight</FeedStatus><FeedStatus>{insight.type} · {insight.timeHorizon}</FeedStatus></>}>
    <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-2 text-xs text-muted-foreground">
      <span>Market quote <strong className="text-foreground">{formatQuotePrice(quotePrice)}</strong></span>
      {insight.targetPrice !== undefined && <span>Sample target <strong className="text-foreground">{formatQuotePrice(insight.targetPrice)}</strong></span>}
      {insight.upside !== undefined && <span>Sample upside {formatQuoteChange(insight.upside)}</span>}
      <span>Sample confidence {insight.confidence}%</span>
    </div>
    <details className="text-sm">
      <summary className="w-fit cursor-pointer text-primary">Drivers and risks</summary>
      <div className="mt-2 grid gap-2 text-muted-foreground sm:grid-cols-2">
        <div><h3 className="font-medium text-foreground">Drivers</h3><ul className="list-disc pl-4">
          {insight.keyDrivers.map(driver => <li key={driver}>{driver}</li>)}
        </ul></div>
        <div><h3 className="font-medium text-foreground">Risks</h3><ul className="list-disc pl-4">
          {insight.risks.map(risk => <li key={risk}>{risk}</li>)}
        </ul></div>
      </div>
    </details>
  </FeedEntry>;
}

function PredictionCard({ prediction, quotePrice }: { prediction: Prediction; quotePrice?: number }) {
  return <FeedEntry instrument={prediction.symbol} title={prediction.name}
    reason={prediction.factors.map(factor => factor.factor).join(' · ')}
    metadata={<><span>Sample forecast · generation time unavailable</span><span>Sample confidence {prediction.confidence}%</span></>}
    status={<><FeedStatus variant="info">{prediction.horizon}</FeedStatus><FeedStatus>{prediction.direction.toLowerCase()}</FeedStatus></>}>
    <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-2 text-xs text-muted-foreground">
      <span>Market quote <strong className="text-foreground">{formatQuotePrice(quotePrice)}</strong></span>
      <span>Sample target <strong className="text-foreground">{formatQuotePrice(prediction.predictedPrice)}</strong></span>
      <span>Sample move {formatQuoteChange(prediction.changePercent)}</span>
    </div>
    <ul className="flex flex-wrap gap-2 text-xs text-muted-foreground" aria-label="Sample factor weights">
      {prediction.factors.map(factor => <li key={factor.factor}>
        <FeedStatus variant={factor.impact === 'positive' ? 'success' : factor.impact === 'negative' ? 'destructive' : 'default'}>
          {factor.factor} ({(factor.weight * 100).toFixed(0)}%)
        </FeedStatus>
      </li>)}
    </ul>
  </FeedEntry>;
}

export default AIAnalysis;
