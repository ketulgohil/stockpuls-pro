import { useQuery } from '@tanstack/react-query';
import { ArrowUpRight, Coins, RefreshCw } from 'lucide-react';
import { api } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { formatFeedTime } from '@/features/feeds/FeedEntry';
import { formatStockSymbol } from '@/lib/stockSymbol';
import '@/features/research/research.css';

interface MetalQuote {
  symbol: string;
  name: string;
  unit: string | null;
  currency: 'USD';
  price?: number;
  updatedAt?: string;
  available: boolean;
  stale: boolean;
}

const ETFS = ['GOLDBEES', 'SILVERBEES'];
const MCX_LINKS = [
  ['MCX Website', 'https://www.mcxindia.com'],
  ['Market Data', 'https://www.mcxindia.com/market-data'],
  ['Contract Specs', 'https://www.mcxindia.com/contract-specifications'],
  ['Holiday Calendar', 'https://www.mcxindia.com/holiday-calendar'],
];
const dollars = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 4 });
const usable = (metal: MetalQuote) => metal.available && typeof metal.price === 'number' && Number.isFinite(metal.price);

export function Gold() {
  const metals = useQuery({
    queryKey: ['commodity-spot-quotes'],
    queryFn: async ({ signal }) => {
      const result = await api.get<{ metals: MetalQuote[] }>('/gold/prices', { signal });
      if (!Array.isArray(result.metals)) throw new Error('Metals feed unavailable');
      return result.metals;
    },
    refetchInterval: 30_000,
    staleTime: 30_000,
    retry: false,
  });
  const etfs = useLiveQuotes(ETFS);
  const quotes = metals.data ?? [];
  const count = quotes.filter(usable).length;
  const busy = metals.isFetching || etfs.isFetching;

  return <div className="research-workspace space-y-4">
    <header className="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold"><Coins className="h-6 w-6 text-warning" aria-hidden="true" />Commodities &amp; Gold</h1>
        <p className="mt-1 text-sm text-muted-foreground">Global metal quotes in USD and Indian metal ETFs in INR.</p>
      </div>
      <Button variant="outline" size="sm" disabled={busy} onClick={() => {
        void metals.refetch();
        void etfs.refetch();
      }}><RefreshCw className={`h-4 w-4 ${busy ? 'motion-safe:animate-spin' : ''}`} aria-hidden="true" />Refresh</Button>
    </header>

    <section className="space-y-3" aria-labelledby="metal-quotes">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="metal-quotes" className="text-base font-semibold">Global metal quotes</h2>
        <a href="https://gold-api.com/assets/" target="_blank" rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:underline">Source: Gold API <ArrowUpRight size={13} aria-hidden="true" /></a>
      </div>
      {metals.isPending && <p role="status" className="text-sm text-muted-foreground">Loading metal quotes…</p>}
      {(metals.isError || (quotes.length > 0 && count === 0)) && <p className="text-sm text-warning" role="status">
        {count ? 'Refresh failed. Showing previously retrieved quotes.' : 'Metal quotes unavailable from Gold API.'}
      </p>}
      {count > 0 && count < quotes.length && <p role="status" className="text-sm text-muted-foreground">{count} of {quotes.length} metal quotes available.</p>}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
        {quotes.map(metal => {
          const available = usable(metal);
          const previous = metal.stale || metals.isError;
          return <Card key={metal.symbol} className="min-w-0">
            <CardBody className="space-y-2 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">{metal.name}</h3>
                <Badge variant="default" size="sm">{metal.symbol}</Badge>
              </div>
              <div className="font-mono text-2xl font-semibold">{available ? dollars.format(metal.price!) : '—'}</div>
              <p className="text-xs text-muted-foreground">{metal.unit ? `USD per ${metal.unit}` : 'USD · provider quote'}</p>
              {available && metal.updatedAt && <p className="text-xs text-muted-foreground">
                {previous ? 'Last available' : 'Updated'} <time dateTime={metal.updatedAt}>{formatFeedTime(metal.updatedAt)}</time>
              </p>}
              {!available && <p className="text-xs text-warning">Quote unavailable</p>}
            </CardBody>
          </Card>;
        })}
      </div>
    </section>

    <Card className="card-dashboard">
      <CardHeader><CardTitle className="text-base">Exchange-traded metal funds</CardTitle></CardHeader>
      <CardBody className="flex flex-wrap gap-6">
        {etfs.isError && <p role="status" className="basis-full text-sm text-warning">ETF quotes unavailable.</p>}
        {ETFS.map(symbol => <div key={symbol}>
          <p className="text-xs text-muted-foreground">{formatStockSymbol(symbol)} · INR per unit</p>
          <p className="font-mono">{formatQuotePrice(etfs.data?.[symbol]?.price)} {formatQuoteChange(etfs.data?.[symbol]?.changePercent)}</p>
        </div>)}
      </CardBody>
    </Card>

    <nav className="flex flex-wrap gap-x-4 gap-y-2" aria-label="MCX resources">
      {MCX_LINKS.map(([label, url]) => <a key={url} href={url} target="_blank" rel="noopener noreferrer"
        className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:underline">{label}<ArrowUpRight size={14} aria-hidden="true" /></a>)}
    </nav>
  </div>;
}

export default Gold;
