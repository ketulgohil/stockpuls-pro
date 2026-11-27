'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Coins, RefreshCw, Calendar, BarChart2, AlertTriangle, ExternalLink, Settings, Zap, Filter } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';

type CommodityType = 'gold' | 'silver' | 'crude' | 'naturalgas' | 'copper' | 'aluminium' | 'zinc' | 'lead' | 'nickel' | 'all';
type Timeframe = '1D' | '1W' | '1M' | '3M' | '1Y';

interface Commodity {
  id: CommodityType;
  symbol: string;
  name: string;
  unit: string;
  price: number;
  change: number;
  changePercent: number;
  high: number;
  low: number;
  open: number;
  prevClose: number;
  volume: number;
  oi: number;
  sparklineData: number[];
  expiry: string;
  description: string;
}

const MOCK_COMMODITIES: Commodity[] = [
  {
    id: 'gold',
    symbol: 'GOLD',
    name: 'Gold (MCX)',
    unit: '₹/10g',
    price: 72850,
    change: 420,
    changePercent: 0.58,
    high: 73100,
    low: 72400,
    open: 72500,
    prevClose: 72430,
    volume: 15800,
    oi: 245000,
    sparklineData: [],
    expiry: '5 Dec 2024',
    description: 'Safe-haven asset, inflation hedge. Central bank buying, geopolitical premium.',
  },
  {
    id: 'silver',
    symbol: 'SILVER',
    name: 'Silver (MCX)',
    unit: '₹/kg',
    price: 89450,
    change: -320,
    changePercent: -0.36,
    high: 90200,
    low: 88900,
    open: 89800,
    prevClose: 89770,
    volume: 22400,
    oi: 185000,
    sparklineData: [],
    expiry: '5 Dec 2024',
    description: 'Industrial + monetary metal. Solar, electronics demand. Gold/silver ratio watch.',
  },
  {
    id: 'crude',
    symbol: 'CRUDEOIL',
    name: 'Crude Oil (MCX)',
    unit: '₹/bbl',
    price: 6485,
    change: 85,
    changePercent: 1.33,
    high: 6520,
    low: 6400,
    open: 6420,
    prevClose: 6400,
    volume: 45600,
    oi: 320000,
    sparklineData: [],
    expiry: '19 Nov 2024',
    description: 'Energy benchmark. OPEC+ cuts, China demand, US inventory, geopolitical risk.',
  },
  {
    id: 'naturalgas',
    symbol: 'NATURALGAS',
    name: 'Natural Gas (MCX)',
    unit: '₹/MMBtu',
    price: 285.5,
    change: -8.2,
    changePercent: -2.79,
    high: 298.0,
    low: 282.0,
    open: 294.0,
    prevClose: 293.7,
    volume: 38200,
    oi: 280000,
    sparklineData: [],
    expiry: '26 Nov 2024',
    description: 'Power generation, fertilizer feedstock. Weather driven, storage reports key.',
  },
  {
    id: 'copper',
    symbol: 'COPPER',
    name: 'Copper (MCX)',
    unit: '₹/kg',
    price: 842.5,
    change: 12.3,
    changePercent: 1.48,
    high: 848.0,
    low: 830.0,
    open: 832.0,
    prevClose: 830.2,
    volume: 18500,
    oi: 155000,
    sparklineData: [],
    expiry: '29 Nov 2024',
    description: 'Dr. Copper - economic bellwether. EV, construction, grid infrastructure demand.',
  },
  {
    id: 'aluminium',
    symbol: 'ALUMINIUM',
    name: 'Aluminium (MCX)',
    unit: '₹/kg',
    price: 248.5,
    change: -1.2,
    changePercent: -0.48,
    high: 252.0,
    low: 247.0,
    open: 250.0,
    prevClose: 249.7,
    volume: 12400,
    oi: 98000,
    sparklineData: [],
    expiry: '29 Nov 2024',
    description: 'Lightweight metal. Auto, packaging, construction. China production caps.',
  },
  {
    id: 'zinc',
    symbol: 'ZINC',
    name: 'Zinc (MCX)',
    unit: '₹/kg',
    price: 278.0,
    change: 4.5,
    changePercent: 1.65,
    high: 280.0,
    low: 273.0,
    open: 274.0,
    prevClose: 273.5,
    volume: 9800,
    oi: 75000,
    sparklineData: [],
    expiry: '29 Nov 2024',
    description: 'Galvanizing steel. Infrastructure, auto. Mine supply constraints supportive.',
  },
  {
    id: 'lead',
    symbol: 'LEAD',
    name: 'Lead (MCX)',
    unit: '₹/kg',
    price: 215.5,
    change: 0.8,
    changePercent: 0.37,
    high: 218.0,
    low: 213.0,
    open: 215.0,
    prevClose: 214.7,
    volume: 6500,
    oi: 42000,
    sparklineData: [],
    expiry: '29 Nov 2024',
    description: 'Batteries, radiation shielding. Recycling rates high. Stable demand.',
  },
  {
    id: 'nickel',
    symbol: 'NICKEL',
    name: 'Nickel (MCX)',
    unit: '₹/kg',
    price: 1485.0,
    change: -25.0,
    changePercent: -1.66,
    high: 1520.0,
    low: 1475.0,
    open: 1510.0,
    prevClose: 1510.0,
    volume: 4200,
    oi: 28000,
    sparklineData: [],
    expiry: '29 Nov 2024',
    description: 'Stainless steel, EV batteries. Indonesian supply surge pressuring prices.',
  },
];

const generateSparklineData = (basePrice: number, changePercent: number, points: number = 30): number[] => {
  const data: number[] = [];
  let price = basePrice * (1 - changePercent / 100);
  const volatility = Math.abs(changePercent) / 100 * 0.5 + 0.01;

  for (let i = 0; i < points; i++) {
    const drift = (changePercent / 100) / points;
    const randomWalk = (Math.random() - 0.5) * 2 * volatility;
    price = price * (1 + drift + randomWalk);
    data.push(Math.round(price * 10) / 10);
  }
  return data;
};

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

const TIMEFRAMES: { value: Timeframe; label: string }[] = [
  { value: '1D', label: '1 Day' },
  { value: '1W', label: '1 Week' },
  { value: '1M', label: '1 Month' },
  { value: '3M', label: '3 Months' },
  { value: '1Y', label: '1 Year' },
];

const formatPrice = (price: number, unit: string): string => {
  if (unit.includes('10g')) return `₹${price.toLocaleString('en-IN')}`;
  if (unit.includes('kg')) return `₹${price.toLocaleString('en-IN')}`;
  if (unit.includes('bbl')) return `₹${price.toLocaleString('en-IN')}`;
  if (unit.includes('MMBtu')) return `₹${price.toFixed(1)}`;
  return `₹${price.toLocaleString('en-IN')}`;
};

const formatVolume = (vol: number): string => {
  if (vol >= 1_00_000) return `${(vol / 1_00_000).toFixed(1)}L`;
  if (vol >= 1_000) return `${(vol / 1_000).toFixed(1)}K`;
  return vol.toLocaleString('en-IN');
};

const formatOI = (oi: number): string => {
  if (oi >= 1_00_000) return `${(oi / 1_00_000).toFixed(1)}L`;
  if (oi >= 1_000) return `${(oi / 1_000).toFixed(1)}K`;
  return oi.toLocaleString('en-IN');
};

const getChangeColor = (change: number): string => {
  if (change > 0) return 'text-bullish';
  if (change < 0) return 'text-destructive';
  return 'text-muted-foreground';
};

export function Gold() {
  const [commodities, setCommodities] = useState<Commodity[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeFilter, setActiveFilter] = useState<CommodityType>('all');
  const [timeframe, setTimeframe] = useState<Timeframe>('1D');
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      await new Promise(resolve => setTimeout(resolve, 400));
      const data = MOCK_COMMODITIES.map(c => ({
        ...c,
        sparklineData: generateSparklineData(c.price, c.changePercent),
      }));
      setCommodities(data);
      setLastUpdated(new Date());
    } catch {
      setError('Failed to load commodity data. Please try again.');
      setCommodities([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  
  const filteredCommodities = useMemo(() => {
    if (activeFilter === 'all') return commodities;
    return commodities.filter(c => c.id === activeFilter);
  }, [commodities, activeFilter]);

  const advancers = commodities.filter(c => c.change > 0).length;
  const decliners = commodities.filter(c => c.change < 0).length;
  const unchanged = commodities.filter(c => c.change === 0).length;

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Coins className="h-6 w-6 text-warning" aria-hidden="true" />
            Commodities & Gold
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Real-time MCX quotes, contango/backwardation, and seasonal charts
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Select
            value={timeframe}
            onChange={e => setTimeframe(e.target.value as Timeframe)}
            options={TIMEFRAMES.map(t => ({ value: t.value, label: t.label }))}
            placeholder="Timeframe"
            size="sm"
            className="w-32"
          />
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })}
          </span>
        </div>
      </div>

      {/* Market Breadth */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-wrap items-center gap-md">
            <div className="flex items-center gap-sm">
              <span className="text-xs text-muted-foreground">Market Breadth</span>
              <Badge variant="success" className="text-xs">{advancers} ↑</Badge>
              <Badge variant="destructive" className="text-xs">{decliners} ↓</Badge>
              <Badge variant="default" className="text-xs">{unchanged} →</Badge>
            </div>
            <div className="flex items-center gap-sm ml-auto text-xs text-muted-foreground">
              <span>MCX Trading Hours: 9:00 AM - 11:30 PM (Agri till 5:00 PM)</span>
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
                className="transition-colors flex items-center gap-sm"
              >
                <filter.icon className="h-4 w-4" aria-hidden="true" />
                {filter.label}
              </Button>
            ))}
          </div>
        </CardBody>
      </Card>

      {error && (
        <Card className="card-dashboard border-destructive/30">
          <CardBody className="p-lg flex items-center gap-md">
            <AlertTriangle className="h-5 w-5 text-destructive flex-shrink-0" />
            <p className="text-sm text-destructive">{error}</p>
            <Button variant="ghost" size="sm" onClick={fetchData} className="ml-auto">Retry</Button>
          </CardBody>
        </Card>
      )}

      {/* Commodity Grid */}
      {!error && (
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
            filteredCommodities.map((commodity, index) => (
              <Card
                key={commodity.id}
                className={cn('card-dashboard transition-all duration-base hover:shadow-3', commodity.change > 0 ? 'ring-1 ring-bullish/20' : commodity.change < 0 ? 'ring-1 ring-destructive/20' : '')}
                style={{ animationDelay: `${index * 40}ms` }}
              >
                <CardBody className="p-lg space-y-md">
                  {/* Header */}
                  <div className="flex items-start justify-between gap-md">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-sm flex-wrap">
                        <span className="font-semibold text-foreground truncate">{commodity.symbol}</span>
                        <Badge variant="default" size="sm" className="text-[10px]">{commodity.unit}</Badge>
                      </div>
                      <p className="text-xs text-muted-foreground mt-xs truncate">{commodity.name}</p>
                    </div>
                    <Badge
                      variant={commodity.change > 0 ? 'success' : commodity.change < 0 ? 'destructive' : 'default'}
                      size="sm"
                      className="font-mono"
                    >
                      {commodity.changePercent >= 0 ? '+' : ''}{commodity.changePercent.toFixed(2)}%
                    </Badge>
                  </div>

                  {/* Price */}
                  <div className="flex items-baseline justify-between">
                    <span className="text-2xl font-bold font-mono text-foreground">{formatPrice(commodity.price, commodity.unit)}</span>
                    <span className={cn('font-mono text-sm', getChangeColor(commodity.change))}>
                      {commodity.change >= 0 ? '+' : ''}{commodity.change.toFixed(commodity.unit.includes('MMBtu') ? 1 : 0)}
                    </span>
                  </div>

                  {/* Sparkline */}
                  <div className="h-16 relative pt-2">
                    <SparklineChart
                      data={commodity.sparklineData}
                      color={commodity.change >= 0 ? 'var(--color-bullish)' : 'var(--color-destructive)'}
                    />
                  </div>

                  {/* Key Metrics */}
                  <div className="grid grid-cols-2 gap-sm text-xs pt-sm border-t border-border/50">
                    <div>
                      <p className="text-muted-foreground">High</p>
                      <p className="font-mono text-foreground">{formatPrice(commodity.high, commodity.unit)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Low</p>
                      <p className="font-mono text-foreground">{formatPrice(commodity.low, commodity.unit)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Open</p>
                      <p className="font-mono text-foreground">{formatPrice(commodity.open, commodity.unit)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Prev Close</p>
                      <p className="font-mono text-muted-foreground">{formatPrice(commodity.prevClose, commodity.unit)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Volume</p>
                      <p className="font-mono text-foreground">{formatVolume(commodity.volume)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">OI</p>
                      <p className="font-mono text-foreground">{formatOI(commodity.oi)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Expiry</p>
                      <p className="font-mono text-sm text-muted-foreground">{commodity.expiry}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Change</p>
                      <p className={cn('font-mono text-sm', getChangeColor(commodity.change))}>
                        {commodity.changePercent >= 0 ? '+' : ''}{commodity.changePercent.toFixed(2)}%
                      </p>
                    </div>
                  </div>

                  {/* Description */}
                  <p className="text-[10px] text-muted-foreground line-clamp-2">{commodity.description}</p>
                </CardBody>
              </Card>
            ))
          )}
        </div>
      )}

      {/* Detailed View for Gold & Silver */}
      {!error && !isLoading && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-lg">
          <GoldSilverDetail
            title="Gold Deep Dive"
            commodity={commodities.find(c => c.id === 'gold')!}
            icon={Coins}
            color="text-warning"
          />
          <GoldSilverDetail
            title="Silver Deep Dive"
            commodity={commodities.find(c => c.id === 'silver')!}
            icon={Coins}
            color="text-muted-foreground"
          />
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

function SparklineChart({ data, color }: { data: number[]; color: string }) {
  if (!data || data.length === 0) return <span className="text-muted-foreground w-full h-full" />;

  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = max - min || 1;

  return (
    <div className="relative w-full h-full" aria-label="Price trend sparkline">
      <svg viewBox="0 0 96 48" className="w-full h-full" preserveAspectRatio="none">
        <polyline
          fill="none"
          stroke={color}
          strokeWidth="1.5"
          points={data.map((value, i) => {
            const x = (i / (data.length - 1)) * 96;
            const y = 48 - ((value - min) / range) * 44;
            return `${x},${y}`;
          }).join(' ')}
        />
      </svg>
    </div>
  );
}

function GoldSilverDetail({ title, commodity, icon: Icon, color }: { title: string; commodity: Commodity; icon: typeof Coins; color: string }) {
  if (!commodity) return null;

  const support1 = commodity.price * 0.98;
  const support2 = commodity.price * 0.96;
  const resistance1 = commodity.price * 1.02;
  const resistance2 = commodity.price * 1.04;
  const pivot = (commodity.high + commodity.low + commodity.prevClose) / 3;
  const r1 = 2 * pivot - commodity.low;
  const s1 = 2 * pivot - commodity.high;

  return (
    <Card className="card-dashboard">
      <CardHeader className="p-0 pb-lg px-lg">
        <CardTitle className="text-base font-semibold flex items-center gap-sm">
          <Icon className={cn('h-4 w-4', color)} aria-hidden="true" />
          {title}
        </CardTitle>
      </CardHeader>
      <CardBody className="p-0 px-lg pb-lg space-y-lg">
        {/* Pivot Points */}
        <div>
          <h4 className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-sm">Pivot Points (Classic)</h4>
          <div className="grid grid-cols-3 gap-sm text-xs">
            <PivotLevel label="R2" value={resistance2.toFixed(0)} color="text-destructive" />
            <PivotLevel label="R1" value={r1.toFixed(0)} color="text-destructive/70" />
            <PivotLevel label="PP" value={pivot.toFixed(0)} color="text-primary" />
            <PivotLevel label="S1" value={s1.toFixed(0)} color="text-bullish/70" />
            <PivotLevel label="S2" value={support2.toFixed(0)} color="text-bullish" />
            <PivotLevel label="S3" value={support1.toFixed(0)} color="text-bullish" />
          </div>
        </div>

        {/* Key Levels */}
        <div>
          <h4 className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-sm">Key Levels</h4>
          <div className="grid grid-cols-2 gap-sm text-xs">
            <LevelRow label="Intraday Resistance" value={resistance1.toFixed(0)} color="text-destructive" />
            <LevelRow label="Intraday Support" value={support1.toFixed(0)} color="text-bullish" />
            <LevelRow label="Weekly High" value={commodity.high.toLocaleString('en-IN')} color="text-destructive" />
            <LevelRow label="Weekly Low" value={commodity.low.toLocaleString('en-IN')} color="text-bullish" />
            <LevelRow label="52W High (Est.)" value={(commodity.high * 1.08).toLocaleString('en-IN')} color="text-destructive/70" />
            <LevelRow label="52W Low (Est.)" value={(commodity.low * 0.92).toLocaleString('en-IN')} color="text-bullish/70" />
          </div>
        </div>

        {/* Contract Details */}
        <div className="pt-sm border-t border-border/50">
          <h4 className="text-xs font-medium text-muted-foreground uppercase tracking-wide mb-sm">Contract Specifications</h4>
          <div className="grid grid-cols-2 gap-sm text-xs">
            <SpecRow label="Lot Size" value="1 kg (Gold) / 30 kg (Silver)" />
            <SpecRow label="Tick Size" value="₹1 (Gold) / ₹1 (Silver)" />
            <SpecRow label="Quotation" value="₹/10g (Gold) / ₹/kg (Silver)" />
            <SpecRow label="Expiry" value={commodity.expiry} />
            <SpecRow label="Delivery" value="Compulsory" />
            <SpecRow label="Margin (NRML)" value="~5-6%" />
            <SpecRow label="Margin (MIS)" value="~2-3%" />
            <SpecRow label="Trading Hours" value="9:00 AM - 11:30 PM" />
          </div>
        </div>
      </CardBody>
    </Card>
  );
}

function PivotLevel({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div className="p-sm bg-muted/30 rounded-lg border border-border/50 text-center">
      <p className="text-[10px] text-muted-foreground">{label}</p>
      <p className={cn('font-bold font-mono text-sm', color)}>₹{value}</p>
    </div>
  );
}

function LevelRow({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div className="flex items-center justify-between p-sm bg-muted/30 rounded-lg border border-border/50">
      <span className="text-[10px] text-muted-foreground">{label}</span>
      <span className={cn('font-bold font-mono text-sm', color)}>₹{value}</span>
    </div>
  );
}

function SpecRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between p-sm bg-muted/30 rounded-lg border border-border/50">
      <span className="text-[10px] text-muted-foreground">{label}</span>
      <span className="font-mono text-sm text-foreground">{value}</span>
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