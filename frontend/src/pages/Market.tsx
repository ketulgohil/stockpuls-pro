'use client';

import * as React from 'react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Table, TableHeader, TableRow, TableHeaderCell, TableCell } from '@/components/ui/table';
import { Activity, TrendingUp, TrendingDown, DollarSign, ArrowUpRight, PieChart, BarChart2, Gauge } from 'lucide-react';
import { cn } from '@/components/ui/cn';

interface MarketIndex {
  symbol: string;
  name: string;
  price: number;
  change: number;
  changePct: number;
  volume: string;
  high: number;
  low: number;
  signal: 'BULLISH' | 'BEARISH' | 'NEUTRAL';
}

interface SectorData {
  name: string;
  change: number;
  stocks: number;
  leaders: string[];
}

const MARKET_INDICES: MarketIndex[] = [
  { symbol: 'NIFTY50', name: 'NIFTY 50', price: 24180.80, change: 129.45, changePct: 0.54, volume: '2.1B', high: 24210.30, low: 24050.10, signal: 'BULLISH' },
  { symbol: 'BANKNIFTY', name: 'BANK NIFTY', price: 52140.25, change: 404.80, changePct: 0.78, volume: '1.8B', high: 52195.50, low: 51735.40, signal: 'BULLISH' },
  { symbol: 'NIFTYIT', name: 'NIFTY IT', price: 38520.10, change: -285.60, changePct: -0.74, volume: '890M', high: 38805.70, low: 38410.20, signal: 'BEARISH' },
  { symbol: 'NIFTYPHARMA', name: 'NIFTY PHARMA', price: 19840.50, change: 198.20, changePct: 1.01, volume: '560M', high: 19890.30, low: 19642.10, signal: 'BULLISH' },
  { symbol: 'NIFTYAUTO', name: 'NIFTY AUTO', price: 21450.75, change: 312.40, changePct: 1.48, volume: '1.2B', high: 21480.90, low: 21138.50, signal: 'BULLISH' },
  { symbol: 'NIFTYFMCG', name: 'NIFTY FMCG', price: 54320.15, change: -89.30, changePct: -0.16, volume: '445M', high: 54409.80, low: 54210.50, signal: 'NEUTRAL' },
  { symbol: 'NIFTYMETAL', name: 'NIFTY METAL', price: 8945.30, change: 156.70, changePct: 1.78, volume: '1.5B', high: 8980.20, low: 8788.60, signal: 'BULLISH' },
  { symbol: 'NIFTYREALTY', name: 'NIFTY REALTY', price: 1023.40, change: -12.80, changePct: -1.24, volume: '320M', high: 1036.20, low: 1021.10, signal: 'BEARISH' },
];

const SECTOR_DATA: SectorData[] = [
  { name: 'Auto', change: 1.48, stocks: 15, leaders: ['TATAMOTORS', 'M&M', 'MARUTI'] },
  { name: 'Metal', change: 1.78, stocks: 12, leaders: ['TATASTEEL', 'JSWSTEEL', 'HINDALCO'] },
  { name: 'Pharma', change: 1.01, stocks: 20, leaders: ['SUNPHARMA', 'DRREDDY', 'CIPLA'] },
  { name: 'Banking', change: 0.78, stocks: 12, leaders: ['HDFCBANK', 'ICICIBANK', 'KOTAKBANK'] },
  { name: 'IT', change: -0.74, stocks: 10, leaders: ['TCS', 'INFY', 'HCLTECH'] },
  { name: 'FMCG', change: -0.16, stocks: 15, leaders: ['ITC', 'HINDUNILVR', 'NESTLEIND'] },
  { name: 'Realty', change: -1.24, stocks: 10, leaders: ['DLF', 'GODREJPROP', 'OBEROIRLTY'] },
  { name: 'Energy', change: 0.32, stocks: 8, leaders: ['RELIANCE', 'ONGC', 'BPCL'] },
];

const MARKET_BREADTH = {
  advances: 1847,
  declines: 932,
  unchanged: 142,
  newHighs: 89,
  newLows: 12,
};

const FII_DII_FLOWS = {
  fii: { equity: 1247.80, debt: -234.50, total: 1013.30 },
  dii: { equity: -892.40, debt: 567.80, total: -324.60 },
};

const VIX_DATA = {
  current: 13.45,
  change: -2.18,
  high: 14.20,
  low: 12.90,
  percentile: 28,
};

export function Market() {
  const [activeTab, setActiveTab] = React.useState<'indices' | 'breadth' | 'sectors' | 'flows'>('indices');

  return (
    <div className="space-y-4 md:space-y-6">
      {/* Header with tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Activity className="h-5 w-5 text-primary" />
          <h1 className="text-xl font-semibold">Market Pulse & Breadth</h1>
          <Badge variant="success" className="animate-pulse">LIVE</Badge>
        </div>

        <div className="flex gap-1 bg-muted/50 p-1 rounded-lg" role="tablist">
          {[
            { id: 'indices', label: 'Indices', icon: BarChart2 },
            { id: 'breadth', label: 'Breadth', icon: PieChart },
            { id: 'sectors', label: 'Sectors', icon: Gauge },
            { id: 'flows', label: 'FII/DII', icon: DollarSign },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeTab === tab.id}
              onClick={() => setActiveTab(tab.id as typeof activeTab)}
              className={cn(
                'flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-md transition-colors',
                activeTab === tab.id
                  ? 'bg-primary text-on-primary shadow-1'
                  : 'text-muted-foreground hover:bg-muted hover:text-foreground'
              )}
            >
              <tab.icon className="h-3.5 w-3.5" />
              <span>{tab.label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Market Indices Tab */}
      {activeTab === 'indices' && (
        <div className="space-y-4">
          {/* Top Row: Key Indices Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 md:gap-4">
            {MARKET_INDICES.slice(0, 4).map((index) => (
              <Card key={index.symbol} className="hover:shadow-2 transition-shadow">
                <CardBody className="p-4">
                  <div className="flex items-start justify-between">
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-muted-foreground truncate">{index.name}</p>
                      <h3 className="text-lg font-bold font-mono text-foreground mt-0.5">{index.symbol}</h3>
                      <p className="text-xl font-bold font-mono mt-1">
                        ₹{index.price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className={cn(
                        'text-sm font-semibold font-mono',
                        index.changePct >= 0 ? 'text-bullish' : 'text-bearish'
                      )}>
                        {index.changePct >= 0 ? '+' : ''}{index.changePct.toFixed(2)}%
                      </p>
                      <p className={cn(
                        'text-xs font-mono mt-0.5',
                        index.change >= 0 ? 'text-bullish' : 'text-bearish'
                      )}>
                        {index.change >= 0 ? '+' : ''}₹{Math.abs(index.change).toFixed(2)}
                      </p>
                    </div>
                  </div>

                  <div className="mt-3 pt-3 border-t border-border/50 flex items-center justify-between text-xs">
                    <span className="text-muted-foreground">High: ₹{index.high.toLocaleString()}</span>
                    <Badge
                      variant={index.signal === 'BULLISH' ? 'success' : index.signal === 'BEARISH' ? 'destructive' : 'warning'}
                      size="sm"
                      dot
                    >
                      {index.signal}
                    </Badge>
                    <span className="text-muted-foreground">Low: ₹{index.low.toLocaleString()}</span>
                  </div>
                </CardBody>
              </Card>
            ))}
          </div>

          {/* Full Indices Table */}
          <Card>
            <CardHeader className="p-4 pb-2 flex flex-row items-center justify-between">
              <CardTitle className="text-base font-semibold">All Indices</CardTitle>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <TrendingUp className="h-3 w-3 text-bullish" />
                <span>{MARKET_INDICES.filter(i => i.changePct > 0).length} Up</span>
                <TrendingDown className="h-3 w-3 text-bearish ml-2" />
                <span>{MARKET_INDICES.filter(i => i.changePct < 0).length} Down</span>
              </div>
            </CardHeader>
            <CardBody className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHeaderCell>Index</TableHeaderCell>
                    <TableHeaderCell>LTP</TableHeaderCell>
                    <TableHeaderCell>Change</TableHeaderCell>
                    <TableHeaderCell>% Chg</TableHeaderCell>
                    <TableHeaderCell>High / Low</TableHeaderCell>
                    <TableHeaderCell>Volume</TableHeaderCell>
                    <TableHeaderCell>Signal</TableHeaderCell>
                  </TableRow>
                </TableHeader>
                <tbody>
                  {MARKET_INDICES.map((index) => (
                    <TableRow key={index.symbol} hover>
                      <TableCell className="font-semibold text-foreground">{index.symbol}</TableCell>
                      <TableCell className="font-mono">₹{index.price.toLocaleString(undefined, { minimumFractionDigits: 2 })}</TableCell>
                      <TableCell className={cn('font-mono', index.change >= 0 ? 'text-bullish' : 'text-bearish')}>
                        {index.change >= 0 ? '+' : ''}₹{Math.abs(index.change).toFixed(2)}
                      </TableCell>
                      <TableCell className={cn('font-mono font-semibold', index.changePct >= 0 ? 'text-bullish' : 'text-bearish')}>
                        {index.changePct >= 0 ? '+' : ''}{index.changePct.toFixed(2)}%
                      </TableCell>
                      <TableCell className="font-mono text-xs text-muted-foreground">
                        ₹{index.high.toLocaleString()} / ₹{index.low.toLocaleString()}
                      </TableCell>
                      <TableCell className="font-mono text-muted-foreground">{index.volume}</TableCell>
                      <TableCell>
                        <Badge
                          variant={index.signal === 'BULLISH' ? 'success' : index.signal === 'BEARISH' ? 'destructive' : 'warning'}
                          size="sm"
                          dot
                        >
                          {index.signal}
                        </Badge>
                      </TableCell>
                    </TableRow>
                  ))}
                </tbody>
              </Table>
            </CardBody>
          </Card>
        </div>
      )}

      {/* Market Breadth Tab */}
      {activeTab === 'breadth' && (
        <div className="space-y-4">
          {/* Breadth Summary Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 md:gap-4">
            <Card>
              <CardBody className="p-4 flex items-center justify-between">
                <div>
                  <p className="text-xs font-medium text-muted-foreground">Advances</p>
                  <h3 className="text-2xl font-bold font-mono text-bullish mt-1">{MARKET_BREADTH.advances.toLocaleString()}</h3>
                </div>
                <div className="h-12 w-12 rounded-lg bg-bullish/10 text-bullish flex items-center justify-center">
                  <TrendingUp className="h-6 w-6" />
                </div>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="p-4 flex items-center justify-between">
                <div>
                  <p className="text-xs font-medium text-muted-foreground">Declines</p>
                  <h3 className="text-2xl font-bold font-mono text-bearish mt-1">{MARKET_BREADTH.declines.toLocaleString()}</h3>
                </div>
                <div className="h-12 w-12 rounded-lg bg-bearish/10 text-bearish flex items-center justify-center">
                  <TrendingDown className="h-6 w-6" />
                </div>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="p-4 flex items-center justify-between">
                <div>
                  <p className="text-xs font-medium text-muted-foreground">Unchanged</p>
                  <h3 className="text-2xl font-bold font-mono text-muted-foreground mt-1">{MARKET_BREADTH.unchanged.toLocaleString()}</h3>
                </div>
                <div className="h-12 w-12 rounded-lg bg-muted/10 text-muted-foreground flex items-center justify-center">
                  <PieChart className="h-6 w-6" />
                </div>
              </CardBody>
            </Card>
            <Card>
              <CardBody className="p-4 flex items-center justify-between">
                <div>
                  <p className="text-xs font-medium text-muted-foreground">A/D Ratio</p>
                  <h3 className="text-2xl font-bold font-mono text-primary mt-1">
                    {(MARKET_BREADTH.advances / MARKET_BREADTH.declines).toFixed(2)}
                  </h3>
                </div>
                <div className="h-12 w-12 rounded-lg bg-primary/10 text-primary flex items-center justify-center">
                  <ArrowUpRight className="h-6 w-6" />
                </div>
              </CardBody>
            </Card>
          </div>

          {/* Breadth Details */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="text-base font-semibold">52-Week Highs / Lows</CardTitle>
              </CardHeader>
              <CardBody className="p-4 space-y-3">
                <div className="grid grid-cols-2 gap-4">
                  <div className="p-3 rounded-lg bg-bullish/10 border border-bullish/20">
                    <p className="text-xs text-muted-foreground">New 52W Highs</p>
                    <p className="text-xl font-bold font-mono text-bullish">{MARKET_BREADTH.newHighs}</p>
                  </div>
                  <div className="p-3 rounded-lg bg-bearish/10 border border-bearish/20">
                    <p className="text-xs text-muted-foreground">New 52W Lows</p>
                    <p className="text-xl font-bold font-mono text-bearish">{MARKET_BREADTH.newLows}</p>
                  </div>
                </div>
                <div className="h-32 bg-muted/30 rounded flex items-center justify-center text-muted-foreground text-sm">
                  Breadth chart placeholder - A/D Line, McClellan Oscillator
                </div>
              </CardBody>
            </Card>

            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="text-base font-semibold">India VIX</CardTitle>
              </CardHeader>
              <CardBody className="p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="text-xs text-muted-foreground">Current VIX</p>
                    <h3 className="text-3xl font-bold font-mono text-foreground">{VIX_DATA.current}</h3>
                  </div>
                  <div className="text-right">
                    <Badge variant={VIX_DATA.change <= 0 ? 'success' : 'destructive'} size="sm">
                      {VIX_DATA.change >= 0 ? '+' : ''}{VIX_DATA.change.toFixed(2)}%
                    </Badge>
                    <p className="text-xs text-muted-foreground mt-1">Percentile: {VIX_DATA.percentile}%</p>
                  </div>
                </div>
                <div className="grid grid-cols-4 gap-4 text-center">
                  <div className="p-2 rounded bg-muted/50">
                    <p className="text-xs text-muted-foreground">High</p>
                    <p className="font-mono font-semibold">{VIX_DATA.high}</p>
                  </div>
                  <div className="p-2 rounded bg-muted/50">
                    <p className="text-xs text-muted-foreground">Low</p>
                    <p className="font-mono font-semibold">{VIX_DATA.low}</p>
                  </div>
                  <div className="p-2 rounded bg-muted/50">
                    <p className="text-xs text-muted-foreground">Mean</p>
                    <p className="font-mono font-semibold">15.2</p>
                  </div>
                  <div className="p-2 rounded bg-muted/50">
                    <p className="text-xs text-muted-foreground">Percentile</p>
                    <p className="font-mono font-semibold">{VIX_DATA.percentile}%</p>
                  </div>
                </div>
                <div className="h-24 bg-muted/30 rounded flex items-center justify-center text-muted-foreground text-sm">
                  VIX term structure & historical percentile chart
                </div>
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {/* Sectors Tab */}
      {activeTab === 'sectors' && (
        <Card>
          <CardHeader className="p-4 pb-2 flex flex-row items-center justify-between">
            <CardTitle className="text-base font-semibold">Sector Performance</CardTitle>
            <Badge variant="default" size="sm">NSE Sectors</Badge>
          </CardHeader>
          <CardBody className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHeaderCell>Sector</TableHeaderCell>
                  <TableHeaderCell>Change %</TableHeaderCell>
                  <TableHeaderCell>Stocks</TableHeaderCell>
                  <TableHeaderCell>Top Leaders</TableHeaderCell>
                  <TableHeaderCell>Signal</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <tbody>
                {SECTOR_DATA.map((sector) => (
                  <TableRow key={sector.name} hover>
                    <TableCell className="font-semibold text-foreground">{sector.name}</TableCell>
                    <TableCell className={cn('font-mono font-semibold', sector.change >= 0 ? 'text-bullish' : 'text-bearish')}>
                      {sector.change >= 0 ? '+' : ''}{sector.change.toFixed(2)}%
                    </TableCell>
                    <TableCell className="font-mono text-muted-foreground">{sector.stocks}</TableCell>
                    <TableCell className="font-mono text-sm">
                      {sector.leaders.join(', ')}
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant={sector.change > 0.5 ? 'success' : sector.change < -0.5 ? 'destructive' : 'warning'}
                        size="sm"
                        dot
                      >
                        {sector.change > 0.5 ? 'BULLISH' : sector.change < -0.5 ? 'BEARISH' : 'NEUTRAL'}
                      </Badge>
                    </TableCell>
                  </TableRow>
                ))}
              </tbody>
            </Table>
          </CardBody>
        </Card>
      )}

      {/* FII/DII Flows Tab */}
      {activeTab === 'flows' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="text-base font-semibold flex items-center gap-2">
                  <DollarSign className="h-5 w-5 text-bullish" />
                  <span>FII Flows (₹ Cr)</span>
                </CardTitle>
              </CardHeader>
              <CardBody className="p-4 space-y-3">
                <div className="grid grid-cols-3 gap-4">
                  <div className="p-3 rounded-lg bg-bullish/10 border border-bullish/20 text-center">
                    <p className="text-xs text-muted-foreground">Equity</p>
                    <p className="text-xl font-bold font-mono text-bullish">+₹{FII_DII_FLOWS.fii.equity.toLocaleString()}</p>
                  </div>
                  <div className="p-3 rounded-lg bg-bearish/10 border border-bearish/20 text-center">
                    <p className="text-xs text-muted-foreground">Debt</p>
                    <p className="text-xl font-bold font-mono text-bearish">-₹{Math.abs(FII_DII_FLOWS.fii.debt).toLocaleString()}</p>
                  </div>
                  <div className="p-3 rounded-lg bg-primary/10 border border-primary/20 text-center">
                    <p className="text-xs text-muted-foreground">Net Total</p>
                    <p className="text-xl font-bold font-mono text-primary">+₹{FII_DII_FLOWS.fii.total.toLocaleString()}</p>
                  </div>
                </div>
                <div className="h-32 bg-muted/30 rounded flex items-center justify-center text-muted-foreground text-sm">
                  FII flow trend chart (30 days)
                </div>
              </CardBody>
            </Card>

            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="text-base font-semibold flex items-center gap-2">
                  <DollarSign className="h-5 w-5 text-primary" />
                  <span>DII Flows (₹ Cr)</span>
                </CardTitle>
              </CardHeader>
              <CardBody className="p-4 space-y-3">
                <div className="grid grid-cols-3 gap-4">
                  <div className="p-3 rounded-lg bg-bearish/10 border border-bearish/20 text-center">
                    <p className="text-xs text-muted-foreground">Equity</p>
                    <p className="text-xl font-bold font-mono text-bearish">-₹{Math.abs(FII_DII_FLOWS.dii.equity).toLocaleString()}</p>
                  </div>
                  <div className="p-3 rounded-lg bg-bullish/10 border border-bullish/20 text-center">
                    <p className="text-xs text-muted-foreground">Debt</p>
                    <p className="text-xl font-bold font-mono text-bullish">+₹{FII_DII_FLOWS.dii.debt.toLocaleString()}</p>
                  </div>
                  <div className="p-3 rounded-lg bg-warning/10 border border-warning/20 text-center">
                    <p className="text-xs text-muted-foreground">Net Total</p>
                    <p className="text-xl font-bold font-mono text-warning">-₹{Math.abs(FII_DII_FLOWS.dii.total).toLocaleString()}</p>
                  </div>
                </div>
                <div className="h-32 bg-muted/30 rounded flex items-center justify-center text-muted-foreground text-sm">
                  DII flow trend chart (30 days)
                </div>
              </CardBody>
            </Card>
          </div>

          {/* Net Flow Summary */}
          <Card>
            <CardHeader className="p-4 pb-2">
              <CardTitle className="text-base font-semibold">Net Market Flow</CardTitle>
            </CardHeader>
            <CardBody className="p-4">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="p-4 rounded-lg bg-primary/10 border border-primary/20 text-center">
                  <p className="text-xs text-muted-foreground">Net FII + DII</p>
                  <p className="text-2xl font-bold font-mono text-primary">
                    +₹{(FII_DII_FLOWS.fii.total + FII_DII_FLOWS.dii.total).toLocaleString(undefined, { minimumFractionDigits: 1 })}
                  </p>
                  <p className="text-xs text-muted-foreground mt-1">Market liquidity positive</p>
                </div>
                <div className="p-4 rounded-lg bg-muted/50 border border-border text-center">
                  <p className="text-xs text-muted-foreground">FII Sentiment</p>
                  <p className="text-xl font-bold font-mono text-bullish">BULLISH</p>
                  <p className="text-xs text-muted-foreground mt-1">Consistent buying</p>
                </div>
                <div className="p-4 rounded-lg bg-muted/50 border border-border text-center">
                  <p className="text-xs text-muted-foreground">DII Sentiment</p>
                  <p className="text-xl font-bold font-mono text-bearish">BEARISH</p>
                  <p className="text-xs text-muted-foreground mt-1">Profit booking</p>
                </div>
              </div>
            </CardBody>
          </Card>
        </div>
      )}
    </div>
  );
}

export default Market;