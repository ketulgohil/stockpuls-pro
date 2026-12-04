import { formatStockSymbol } from '@/lib/stockSymbol';
import { formatFeedTime } from '@/features/feeds/FeedEntry';
import { formatResearchPriceChange } from '@/features/research/format';
import '@/features/research/research.css';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import { useState } from 'react';
import { Coins, RefreshCw, Calendar, BarChart2, AlertTriangle, ExternalLink, Settings, Zap, Filter } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { cn } from '@/components/ui/cn';
import { useQuery } from '@tanstack/react-query';
import { request } from '@/api/client';
import type { GoldPrice } from '@/api/endpoints';

type CommodityType = 'gold' | 'silver' | 'crude' | 'naturalgas' | 'copper' | 'aluminium' | 'zinc' | 'lead' | 'nickel' | 'all';

interface Commodity {
  id: CommodityType;
  symbol: string;
  name: string;
  unit: string;
  price: number;
  change: number;
  changePercent: number;
  description: string;
}

interface GoldPricesResponse {
  gold?: Partial<GoldPrice> & { available?: boolean; error?: string };
  silver?: Partial<GoldPrice> & { available?: boolean; error?: string };
}

const COMMODITY_ID_PATTERNS: Array<[RegExp, CommodityType]> = [
  [/^GOLD/i, 'gold'],
  [/^SILVER/i, 'silver'],
  [/^CRUDE/i, 'crude'],
  [/^NATURALGAS/i, 'naturalgas'],
  [/^COPPER/i, 'copper'],
  [/^ALU(?:MINIUM|MINUM)/i, 'aluminium'],
  [/^ZINC/i, 'zinc'],
  [/^LEAD/i, 'lead'],
  [/^NICKEL/i, 'nickel'],
];

function commodityIdFor(symbol: string): CommodityType {
  return COMMODITY_ID_PATTERNS.find(([pattern]) => pattern.test(symbol))?.[1] ?? 'all';
}

const COMMODITY_FILTERS: { value: CommodityType; label: string; icon: typeof Coins }[] = [
  { value: 'all', label: 'All', icon: Coins },
  { value: 'gold', label: 'Gold', icon: Coins },
  { value: 'silver', label: 'Silver', icon: Coins },
  { value: 'crude', label: 'Crude Oil', icon: Zap },
  { value: 'naturalgas', label: 'Natural Gas', icon: Zap },
  { value: 'copper', label: 'Copper', icon: Settings },
  { value: 'aluminium', label: 'Aluminium', icon: Settings },
  { value: 'zinc', label: 'Zinc', icon: Settings },
  { value: 'lead', label: 'Lead', icon: Settings },
  { value: 'nickel', label: 'Nickel', icon: Settings },
];

const getChangeColor = (change: number): string => {
  if (change > 0) return 'text-bullish';
  if (change < 0) return 'text-destructive';
  return 'text-muted-foreground';
};

export function Gold() {
  const [activeFilter, setActiveFilter] = useState<CommodityType>('all');

  const metals = useQuery({
    queryKey: ['gold-prices'],
    queryFn: async ({ signal }) => {
      const response = await request<GoldPricesResponse>('/gold/prices', { signal });
      return [response.gold, response.silver].filter((metal): metal is GoldPrice & { available: true } =>
        metal?.available === true && typeof metal.price === 'number' && Number.isFinite(metal.price));
    },
    refetchInterval: 60_000,
    retry: false,
  });
  const { isPending: isLoading, refetch } = metals;
  const etfs = useLiveQuotes(['GOLDBEES', 'SILVERBEES']);
  const goldData = metals.data ?? [];
  const spotUnavailable = metals.isError || (!isLoading && !goldData.length);

  // Map API gold prices to local Commodity shape for UI rendering
  const commodities: Commodity[] = goldData.map((p) => ({
    id: commodityIdFor(p.symbol),
    symbol: p.symbol,
    name: p.name,
    unit: p.unit,
    price: p.price,
    change: p.change,
    changePercent: p.changePct,
    description: p.name,
  }));

  const filteredCommodities = activeFilter === 'all'
    ? commodities
    : commodities.filter((c) => c.id === activeFilter);

  const advancers = commodities.filter(c => c.change > 0).length;
  const decliners = commodities.filter(c => c.change < 0).length;
  const unchanged = commodities.filter(c => c.change === 0).length;

  return (
    <div className="research-workspace space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Coins className="h-6 w-6 text-warning" aria-hidden="true" />
            Commodities & Gold
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Gold and silver prices alongside exchange-traded metal funds.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={() => { if (!metals.isFetching) void refetch(); if (!etfs.isFetching) void etfs.refetch(); }} aria-disabled={metals.isFetching || etfs.isFetching}>
            <RefreshCw className={cn('h-4 w-4', (metals.isFetching || etfs.isFetching) && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            {metals.dataUpdatedAt ? `Metals feed received ${formatFeedTime(metals.dataUpdatedAt)}` : 'Waiting for metals feed'}
          </span>
        </div>
      </div>

      {/* Available metal quotes */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-wrap items-center gap-md">
            <div className="flex items-center gap-sm">
              <span className="text-xs text-muted-foreground">Available metal quotes</span>
              <Badge variant="success" className="text-xs">{advancers} ↑</Badge>
              <Badge variant="destructive" className="text-xs">{decliners} ↓</Badge>
              <Badge variant="default" className="text-xs">{unchanged} →</Badge>
            </div>
          </div>
        </CardBody>
      </Card>

      {/* Commodity Filter */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-wrap gap-sm">
            {COMMODITY_FILTERS.map((filter) => (
              <Button
                key={filter.value}
                variant={activeFilter === filter.value ? 'primary' : 'outline'}
                size="sm"
                onClick={() => setActiveFilter(filter.value)}
                aria-pressed={activeFilter === filter.value}
                className="transition-colors flex items-center gap-sm"
              >
                <filter.icon className="h-4 w-4" aria-hidden="true" />
                {filter.label}
              </Button>
            ))}
          </div>
        </CardBody>
      </Card>

      <Card className="card-dashboard">
        <CardHeader><CardTitle className="text-base">Exchange-traded metal funds</CardTitle></CardHeader>
        <CardBody className="flex flex-wrap gap-6">
          {etfs.isError && <p role="status" className="basis-full text-sm text-warning">ETF quotes unavailable.</p>}
          {['GOLDBEES', 'SILVERBEES'].map(symbol => (
            <div key={symbol}>
              <p className="text-xs text-muted-foreground">{formatStockSymbol(symbol)} · per unit</p>
              <p className="font-mono">{formatQuotePrice(etfs.data?.[symbol]?.price)} {formatQuoteChange(etfs.data?.[symbol]?.changePercent)}</p>
            </div>
          ))}
        </CardBody>
      </Card>

      {spotUnavailable && (
        <Card className="card-dashboard border-warning/30">
          <CardBody className="p-lg flex items-center gap-md">
            <AlertTriangle className="h-5 w-5 text-warning flex-shrink-0" />
            <p className="text-sm text-warning" role="status">
              {goldData.length ? 'Latest metals check failed. Showing the previous prices.' : 'Metal prices unavailable from the current provider.'}
            </p>
            <Button variant="ghost" size="sm" onClick={() => refetch()} className="ml-auto">Retry</Button>
          </CardBody>
        </Card>
      )}

      {/* Commodity Grid */}
      {(
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-md">
          {isLoading ? (
            [...Array(8)].map((_, i) => (
              <Card key={i} className="card-dashboard animate-pulse">
                <CardBody className="p-lg space-y-sm">
                  <div className="h-6 w-3/4 skeleton rounded" />
                  <div className="h-8 w-24 skeleton rounded-full" />
                  <div className="h-4 w-1/2 skeleton rounded" />
                </CardBody>
              </Card>
            ))
          ) : filteredCommodities.length === 0 ? (
            <div className="col-span-full">
              <Card className="card-dashboard">
                <CardBody className="p-lg flex flex-col items-center justify-center py-12 text-center">
                  <Filter className="h-12 w-12 text-muted-foreground/50 mb-md" aria-hidden="true" />
                  <p className="text-muted-foreground">No commodities match your filter</p>
                </CardBody>
              </Card>
            </div>
          ) : (
            filteredCommodities.map(commodity => (
              <Card
                key={commodity.symbol}
                className={cn('card-dashboard transition-[box-shadow] duration-base hover:shadow-3', commodity.change > 0 ? 'ring-1 ring-bullish/20' : commodity.change < 0 ? 'ring-1 ring-destructive/20' : '')}
              >
                <CardBody className="p-lg space-y-md">
                  {/* Header */}
                  <div className="flex items-start justify-between gap-md">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-sm flex-wrap">
                        <span className="font-semibold text-foreground truncate">{formatStockSymbol(commodity.symbol)}</span>
                        <Badge variant="default" size="sm" className="text-[10px]">{commodity.unit}</Badge>
                      </div>
                      <p className="text-xs text-muted-foreground mt-xs truncate">{commodity.name}</p>
                    </div>
                    <Badge
                      variant={commodity.change > 0 ? 'success' : commodity.change < 0 ? 'destructive' : 'default'}
                      size="sm"
                      className="font-mono"
                    >
                      {formatQuoteChange(commodity.changePercent)}
                    </Badge>
                  </div>

                  {/* Price */}
                  <div className="flex items-baseline justify-between">
                    <span className="text-2xl font-bold font-mono text-foreground">{formatQuotePrice(commodity.price)}</span>
                    <span className={cn('font-mono text-sm', getChangeColor(commodity.change))}>
                      {formatResearchPriceChange(commodity.change)}
                    </span>
                  </div>

                  {/* Description */}
                  <p className="text-[10px] text-muted-foreground line-clamp-2">{commodity.description}</p>
                </CardBody>
              </Card>
            ))
          )}
        </div>
      )}

      {/* Quick Links */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <ExternalLink className="h-4 w-4 text-primary" />
            MCX Resources
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-md">
            <QuickLink title="MCX Website" url="https://www.mcxindia.com" description="Official MCX website" icon={ExternalLink} />
            <QuickLink title="Market Data" url="https://www.mcxindia.com/market-data" description="Live quotes & charts" icon={BarChart2} />
            <QuickLink title="Contract Specs" url="https://www.mcxindia.com/contract-specifications" description="Lot size, tick, expiry" icon={Settings} />
            <QuickLink title="Holiday Calendar" url="https://www.mcxindia.com/holiday-calendar" description="Trading holidays" icon={Calendar} />
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

function QuickLink({ title, url, description, icon: Icon }: { title: string; url: string; description: string; icon: typeof ExternalLink }) {
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="p-md bg-muted/30 rounded-lg border border-border/50 hover:border-primary/50 hover:bg-muted/50 transition-colors">
      <div className="flex items-center gap-sm mb-sm">
        <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
        <span className="font-semibold text-foreground">{title}</span>
      </div>
      <p className="text-xs text-muted-foreground">{description}</p>
    </a>
  );
}

export default Gold;