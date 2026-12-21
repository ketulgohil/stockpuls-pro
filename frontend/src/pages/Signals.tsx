import { FeedEntry, FeedStatus, formatFeedTime } from '@/features/feeds/FeedEntry';
import '@/features/feeds/feeds.css';
import { api } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Zap, ArrowUp, ArrowDown, Filter, X, RefreshCw } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { cn } from '@/components/ui/cn';

type SignalType = 'BUY' | 'SELL';
type FilterType = 'all' | SignalType;

interface Signal {
  symbol: string;
  type: SignalType;
  indicator: string;
  strength: string;
  message: string;
  price: number;
}

interface SessionFeed {
  session_date: string;
  symbols_scanned: number;
  symbols_total: number;
  signals: Signal[];
}

const EMPTY_SIGNALS: Signal[] = [];

const SIGNAL_TYPES: { value: FilterType; label: string; icon: typeof ArrowUp }[] = [
  { value: 'all', label: 'All', icon: Zap },
  { value: 'BUY', label: 'Buy', icon: ArrowUp },
  { value: 'SELL', label: 'Sell', icon: ArrowDown },
];

export function Signals() {
  const [activeFilter, setActiveFilter] = useState<FilterType>('all');
  const feed = useQuery({
    queryKey: ['signals', 'daily'],
    queryFn: ({ signal }) => api.get<SessionFeed>('/signals/daily', { signal, timeout: 45_000 }),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    retry: false,
  });
  const signals = feed.data?.signals ?? EMPTY_SIGNALS;
  const filteredSignals = activeFilter === 'all' ? signals : signals.filter(signal => signal.type === activeFilter);
  const quotes = useLiveQuotes(signals.map(signal => signal.symbol));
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
            Technical signals from the latest completed NSE session.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {feed.data && <FeedStatus variant="info">
            <time dateTime={feed.data.session_date}>{feed.data.session_date}</time>
          </FeedStatus>}
          <Button variant="outline" size="sm" onClick={() => void feed.refetch()} disabled={feed.isFetching}>
            <RefreshCw className={cn('h-4 w-4', feed.isFetching && 'animate-spin')} aria-hidden="true" />
            Refresh signals
          </Button>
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

      <div className="flex min-h-10 flex-wrap items-center gap-2 text-xs text-muted-foreground" role="status">
        {feed.isPending && 'Loading daily signals…'}
        {feed.isError && 'Could not refresh daily signals.'}
        {feed.data && `${feed.data.symbols_scanned} of ${feed.data.symbols_total} stocks have candles for this session.`}
        {signals.length > 0 && (quotes.isError ? 'Market quotes unavailable.' : quotes.dataUpdatedAt
          ? `Quotes received ${formatFeedTime(quotes.dataUpdatedAt)}` : 'Waiting for market quotes.')}
      </div>

      <section aria-label="Daily trading signals" className="space-y-2">
        {feed.data && !filteredSignals.length && <p className="text-sm text-muted-foreground">
          {feed.data.symbols_scanned === 0 ? 'Waiting for completed session candles.' : 'No signals match this filter.'}
        </p>}
        {filteredSignals.map(signal => {
          const quote = quotes.data?.[signal.symbol];
          return <FeedEntry key={`${signal.symbol}-${signal.indicator}-${signal.type}`}
            instrument={signal.symbol.replace(/\.NS$/, '')} title={signal.indicator} reason={signal.message}
            status={<><FeedStatus variant={signal.type === 'BUY' ? 'success' : 'destructive'}>{signal.type}</FeedStatus>
              <span>{signal.strength}</span></>}>
            <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-2 text-xs text-muted-foreground">
              <span>Signal close <strong className="text-foreground">{formatQuotePrice(signal.price)}</strong></span>
              <span>Market quote <strong className="text-foreground">{formatQuotePrice(quote?.price)}</strong></span>
              {quote && <span>Quote change {formatQuoteChange(quote.changePercent)}</span>}
            </div>
          </FeedEntry>;
        })}
      </section>
    </div>
  );
}

export default Signals;
