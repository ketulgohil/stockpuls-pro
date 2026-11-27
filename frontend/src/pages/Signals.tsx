'use client';

import { useState, useCallback, useMemo, useEffect } from 'react';
import { Zap, ArrowUp, ArrowDown, Minus, Filter, X, Loader2 } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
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
  price: number;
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
    price: 2980.40,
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
    price: 4120.10,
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
    price: 1845.00,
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
    price: 1742.60,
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
    price: 1245.80,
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
    price: 2580.30,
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
    price: 468.20,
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
    price: 785.50,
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
    price: 1180.75,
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
    price: 1945.30,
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

const getSignalTextColor = (signal: SignalType): string => {
  switch (signal) {
    case 'BUY':
      return 'text-bullish';
    case 'SELL':
      return 'text-bearish';
    default:
      return 'text-warning';
  }
};

const formatTimestamp = (timestamp: string): string => {
  const date = new Date(timestamp);
  return date.toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
};

export function Signals() {
  const [activeFilter, setActiveFilter] = useState<FilterType>('all');
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [signals, setSignals] = useState<Signal[]>([]);

  const fetchSignals = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise((resolve) => setTimeout(resolve, 600));
      setSignals(MOCK_SIGNALS);
    } catch {
      setError('Failed to load AI signals. Please try again.');
      setSignals([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSignals();
  }, [fetchSignals]);

  const filteredSignals = useMemo(() => {
    if (activeFilter === 'all') return signals;
    return signals.filter((s) => s.signal === activeFilter);
  }, [signals, activeFilter]);

  const hasActiveFilter = activeFilter !== 'all';

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header with Title and Clear Filter */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Zap className="h-6 w-6 text-warning" aria-hidden="true" />
            AI Signals
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            AI-generated trading signals with confidence scores and rationale
          </p>
        </div>
        {hasActiveFilter && (
          <Button variant="ghost" size="sm" onClick={() => setActiveFilter('all')} className="mt-sm sm:mt-0">
            <X className="h-4 w-4 mr-1" />
            Clear Filter
          </Button>
        )}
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

      {/* Signals List */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Zap className="h-4 w-4 text-warning" />
            Signals ({filteredSignals.length})
          </CardTitle>
          {isLoading && (
            <span className="flex items-center gap-xs text-xs text-muted-foreground">
              <Loader2 className="animate-spin h-4 w-4" aria-hidden="true" />
              Loading...
            </span>
          )}
        </CardHeader>
        <CardBody className="p-0">
          {error ? (
            <div className="flex flex-col items-center justify-center py-12 px-lg text-center">
              <div className="text-destructive mb-sm" role="alert">
                <svg className="h-10 w-10 mx-auto" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                </svg>
              </div>
              <p className="text-foreground mb-md">{error}</p>
              <Button variant="outline" size="sm" onClick={fetchSignals}>
                Retry
              </Button>
            </div>
          ) : isLoading ? (
            <div className="space-y-md" role="status" aria-label="Loading signals">
              {[...Array(5)].map((_, i) => (
                <div key={i} className="p-lg border border-border/50 rounded-lg animate-pulse space-y-sm">
                  <div className="flex items-center justify-between">
                    <div className="h-5 w-24 skeleton rounded" />
                    <div className="h-6 w-20 skeleton rounded-full" />
                  </div>
                  <div className="h-4 w-3/4 skeleton rounded" />
                  <div className="h-4 w-1/2 skeleton rounded" />
                </div>
              ))}
            </div>
          ) : filteredSignals.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-12 px-lg text-center">
              <Zap className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
              <p className="text-muted-foreground">No signals match your filter</p>
              <p className="text-xs text-muted-foreground/70 mt-xs">Try selecting a different signal type</p>
            </div>
          ) : (
            <div className="space-y-md" role="list" aria-label="AI trading signals">
              {filteredSignals.map((signal, index) => (
                <article
                  key={signal.id}
                  className="p-lg border border-border/50 rounded-lg transition-all duration-base hover:border-primary/30 hover:bg-muted/30"
                  role="listitem"
                  style={{ animationDelay: `${index * 60}ms` }}
                >
                  <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-md mb-md">
                    <div className="flex items-center gap-md">
                      <div className="w-10 h-10 rounded-lg bg-warning/10 text-warning flex items-center justify-center flex-shrink-0">
                        <Zap className="h-5 w-5" aria-hidden="true" />
                      </div>
                      <div>
                        <div className="flex items-center gap-sm">
                          <span className="font-semibold text-foreground font-mono text-lg">{signal.symbol}</span>
                          <Badge variant={getSignalVariant(signal.signal)} size="sm" dot className={cn('text-xs', getSignalTextColor(signal.signal))}>
                            {signal.signal}
                          </Badge>
                        </div>
                        <p className="text-sm text-muted-foreground mt-xs">{signal.name}</p>
                      </div>
                    </div>
                    <div className="flex flex-col items-end sm:items-end gap-xs text-right">
                      <span className="font-mono font-semibold text-lg" style={{ color: `var(--color-${signal.changePercent >= 0 ? 'bullish' : 'bearish'})` }}>
                        {signal.changePercent >= 0 ? '+' : ''}{signal.changePercent.toFixed(2)}%
                      </span>
                      <span className="font-mono text-foreground">₹{signal.price.toFixed(2)}</span>
                      <span className="text-[10px] text-muted-foreground font-mono">{formatTimestamp(signal.timestamp)}</span>
                    </div>
                  </div>

                  {/* Confidence Bar */}
                  <div className="mb-md">
                    <div className="flex items-center justify-between text-xs mb-xs">
                      <span className="text-muted-foreground">Confidence</span>
                      <span className="font-semibold font-mono text-foreground">{signal.confidence}%</span>
                    </div>
                    <div className="h-2 bg-muted rounded-full overflow-hidden">
                      <div
                        className="h-full rounded-full transition-all duration-500"
                        style={{
                          width: `${signal.confidence}%`,
                          backgroundColor: signal.confidence >= 80 ? 'var(--color-bullish)' : signal.confidence >= 60 ? 'var(--color-warning)' : 'var(--color-info)',
                        }}
                        role="progressbar"
                        aria-valuenow={signal.confidence}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-label={`Confidence ${signal.confidence}%`}
                      />
                    </div>
                  </div>

                  {/* Rationale */}
                  <p className="text-sm text-muted-foreground leading-relaxed">
                    {signal.rationale}
                  </p>
                </article>
              ))}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

export default Signals;