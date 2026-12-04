import { FeedEntry, FeedStatus, FeedTime, formatFeedTime } from '@/features/feeds/FeedEntry';
import '@/features/feeds/feeds.css';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useState } from 'react';
import { Zap, ArrowUp, ArrowDown, Minus, Filter, X, RefreshCw } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { cn } from '@/components/ui/cn';

type SignalType = 'BUY' | 'SELL' | 'HOLD';
type FilterType = 'all' | 'BUY' | 'SELL' | 'HOLD';

interface Signal {
  id: string;
  symbol: string;
  name: string;
  signal: SignalType;
  confidence: number;
  rationale: string;
  timestamp: string;
  changePercent: number;
}

const MOCK_SIGNALS: Signal[] = [
  {
    id: '1',
    symbol: 'RELIANCE',
    name: 'Reliance Industries Ltd',
    signal: 'BUY',
    confidence: 87,
    rationale: 'Strong volume breakout above 20-day EMA with bullish MACD crossover. Sector rotation favoring energy.',
    timestamp: '2024-01-15T09:30:00Z',
    changePercent: 2.15,
  },
  {
    id: '2',
    symbol: 'TCS',
    name: 'Tata Consultancy Services',
    signal: 'BUY',
    confidence: 72,
    rationale: 'Reclaiming 50-day SMA with rising RSI momentum. Large-cap IT sector showing relative strength.',
    timestamp: '2024-01-15T09:25:00Z',
    changePercent: 1.85,
  },
  {
    id: '3',
    symbol: 'INFY',
    name: 'Infosys Ltd',
    signal: 'SELL',
    confidence: 65,
    rationale: 'Bearish divergence on daily RSI. Failed breakout attempt at resistance. Lower highs forming.',
    timestamp: '2024-01-15T09:20:00Z',
    changePercent: -0.75,
  },
  {
    id: '4',
    symbol: 'HDFCBANK',
    name: 'HDFC Bank Ltd',
    signal: 'HOLD',
    confidence: 58,
    rationale: 'Trading in tight range between support and resistance. Awaiting quarterly results for direction.',
    timestamp: '2024-01-15T09:15:00Z',
    changePercent: 0.95,
  },
  {
    id: '5',
    symbol: 'ICICIBANK',
    name: 'ICICI Bank Ltd',
    signal: 'BUY',
    confidence: 81,
    rationale: 'Cup and handle pattern completing. Volume surge on breakout day. Banking sector momentum.',
    timestamp: '2024-01-15T09:10:00Z',
    changePercent: 3.20,
  },
  {
    id: '6',
    symbol: 'HINDUNILVR',
    name: 'Hindustan Unilever Ltd',
    signal: 'SELL',
    confidence: 70,
    rationale: 'Head and shoulders pattern confirmed. MACD bearish crossover. FMCG sector under pressure.',
    timestamp: '2024-01-15T09:05:00Z',
    changePercent: -1.45,
  },
  {
    id: '7',
    symbol: 'ITC',
    name: 'ITC Ltd',
    signal: 'HOLD',
    confidence: 52,
    rationale: 'Consolidating near 52-week high. Mixed signals from oscillators. Cautious stance advised.',
    timestamp: '2024-01-15T09:00:00Z',
    changePercent: 0.12,
  },
  {
    id: '8',
    symbol: 'SBIN',
    name: 'State Bank of India',
    signal: 'BUY',
    confidence: 78,
    rationale: 'Breaking out of multi-month base. PSU bank recapitalization tailwinds. Strong volume confirmation.',
    timestamp: '2024-01-15T08:55:00Z',
    changePercent: 2.80,
  },
  {
    id: '9',
    symbol: 'BHARTIARTL',
    name: 'Bharti Airtel Ltd',
    signal: 'BUY',
    confidence: 84,
    rationale: 'Tariff hike benefits flowing through. 5G capex peaking. Technical breakout with volume.',
    timestamp: '2024-01-15T08:50:00Z',
    changePercent: 2.45,
  },
  {
    id: '10',
    symbol: 'KOTAKBANK',
    name: 'Kotak Mahindra Bank',
    signal: 'HOLD',
    confidence: 60,
    rationale: 'Range-bound between key moving averages. Private bank sector consolidation phase.',
    timestamp: '2024-01-15T08:45:00Z',
    changePercent: -0.30,
  },
];

const SIGNAL_TYPES: { value: FilterType; label: string; icon: typeof ArrowUp }[] = [
  { value: 'all', label: 'All', icon: Zap },
  { value: 'BUY', label: 'Buy', icon: ArrowUp },
  { value: 'SELL', label: 'Sell', icon: ArrowDown },
  { value: 'HOLD', label: 'Hold', icon: Minus },
];

const getSignalVariant = (signal: SignalType): 'success' | 'destructive' | 'warning' => {
  switch (signal) {
    case 'BUY':
      return 'success';
    case 'SELL':
      return 'destructive';
    default:
      return 'warning';
  }
};

export function Signals() {
  const [activeFilter, setActiveFilter] = useState<FilterType>('all');
  const filteredSignals = activeFilter === 'all' ? MOCK_SIGNALS : MOCK_SIGNALS.filter(signal => signal.signal === activeFilter);
  const quotes = useLiveQuotes(MOCK_SIGNALS.map(signal => signal.symbol));
  const hasActiveFilter = activeFilter !== 'all';

  return (
    <div className="feed-workspace space-y-4">
      {/* Header with Title and Clear Filter */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Zap className="h-6 w-6 text-warning" aria-hidden="true" />
            AI Signals
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Sample AI signal scenarios with separate market quotes.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <FeedStatus variant="info">Sample signals</FeedStatus>
          {hasActiveFilter && <Button variant="ghost" size="sm" onClick={() => setActiveFilter('all')}>
            <X className="h-4 w-4" aria-hidden="true" /> Clear filter
          </Button>}
        </div>
      </div>

      {/* Filter Pills */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Filter className="h-4 w-4" />
            Filter Signals
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="flex flex-wrap gap-sm" role="group" aria-label="Signal type filters">
            {SIGNAL_TYPES.map((type) => (
              <Button
                key={type.value}
                variant={activeFilter === type.value ? 'primary' : 'outline'}
                size="sm"
                onClick={() => setActiveFilter(type.value)}
                className="transition-colors gap-1.5"
                aria-pressed={activeFilter === type.value}
              >
                <type.icon className="h-3.5 w-3.5" aria-hidden="true" />
                {type.label}
              </Button>
            ))}
          </div>
        </CardBody>
      </Card>

      <div className="flex min-h-10 flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span role="status">{quotes.isError ? 'Market quotes unavailable.' : quotes.dataUpdatedAt
          ? `Quotes received ${formatFeedTime(quotes.dataUpdatedAt)}` : 'Waiting for market quotes.'}</span>
        <Button variant="outline" size="sm" onClick={() => { if (!quotes.isFetching) void quotes.refetch(); }} aria-disabled={quotes.isFetching}>
          <RefreshCw className={cn('h-4 w-4', quotes.isFetching && 'animate-spin')} aria-hidden="true" /> Refresh quotes
        </Button>
      </div>

      <section aria-label="Sample trading signals" className="space-y-2">
        {filteredSignals.map(signal => {
          const quote = quotes.data?.[signal.symbol];
          return <FeedEntry key={signal.id} instrument={signal.symbol} title={signal.name} reason={signal.rationale}
            metadata={<><span>Sample recorded</span><FeedTime value={signal.timestamp} /></>}
            status={<><FeedStatus variant={getSignalVariant(signal.signal)}>{signal.signal}</FeedStatus><span>Sample confidence {signal.confidence}%</span></>}>
            <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-2 text-xs text-muted-foreground">
              <span>Market quote <strong className="text-foreground">{formatQuotePrice(quote?.price)}</strong></span>
              {quote && <span>Quote change {formatQuoteChange(quote.changePercent)}</span>}
              <span>Sample move {formatQuoteChange(signal.changePercent)}</span>
            </div>
          </FeedEntry>;
        })}
      </section>
    </div>
  );
}

export default Signals;
