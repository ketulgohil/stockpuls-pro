import { formatStockSymbol } from '@/lib/stockSymbol';
import { useLivePortfolio } from '@/api/livePortfolio';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';

import {
  Activity,
  DollarSign,
  ArrowUpRight,
  TrendingUp,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Table, TableHeader, TableRow, TableHeaderCell, TableCell } from '@/components/ui/table';
import { Skeleton } from '@/components/ui/skeleton';
import { ErrorBoundary } from '@/components/ErrorBoundary';

interface KPIData {
  label: string;
  value: string;
  change?: string;
  changePositive?: boolean;
  icon: React.ReactNode;
  iconBg: string;
}

function KPICard({ label, value, change, changePositive, icon, iconBg }: KPIData) {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-0 flex items-center justify-between">
        <div className="p-lg">
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          <h3 className="text-xl font-bold font-mono text-foreground mt-1">{value}</h3>
          {change && (
            <p className="text-xs font-semibold flex items-center gap-0.5 mt-1">
              <ArrowUpRight className="h-3 w-3" />
              <span className={changePositive ? 'text-bullish' : 'text-bearish'}>
                {change}
              </span>
            </p>
          )}
        </div>
        <div className="h-10 w-10 rounded-lg flex items-center justify-center mr-lg" style={{ background: iconBg }}>
          {icon}
        </div>
      </CardBody>
    </Card>
  );
}

function KPISkeleton() {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-0 flex items-center justify-between">
        <div className="p-lg space-y-2">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-6 w-32" />
          <Skeleton className="h-3 w-40" />
        </div>
        <Skeleton className="h-10 w-10 rounded-lg mr-lg" />
      </CardBody>
    </Card>
  );
}

function MarketMoversSection() {
  const movers = useQuery({
    queryKey: ['dashboard-market-movers'],
    queryFn: ({ signal }) => api.get<{ gainers: { symbol: string }[]; losers: { symbol: string }[] }>(
      '/market/top-movers', { params: { limit: 4 }, signal }
    ),
    refetchInterval: 60000,
  });
  const symbols = [...new Set([...(movers.data?.gainers ?? []), ...(movers.data?.losers ?? [])].map(row => row.symbol))];
  const quotes = useLiveQuotes(symbols);
  const data = symbols.map(symbol => {
    const quote = quotes.data?.[symbol];
    return {
      symbol, ltp: formatQuotePrice(quote?.price), change: formatQuoteChange(quote?.changePercent),
      volume: quote?.volume?.toLocaleString() ?? '—',
      signal: !quote || quote.change === 0 ? 'NEUTRAL' : quote.change > 0 ? 'BULLISH' : 'BEARISH',
      positive: (quote?.change ?? 0) >= 0,
    };
  });

  if (movers.isPending) return <MarketMoversSkeleton />;

  return (
    <Card className="card-dashboard col-span-12">
      <CardHeader className="p-0 pb-lg px-lg flex flex-row items-center justify-between">
        <CardTitle className="text-base font-semibold">Top Market Movers</CardTitle>
        <Badge variant="default" size="sm">NIFTY 50</Badge>
      </CardHeader>
      <CardBody className="p-0">
        <Table className="table-base">
          <TableHeader>
            <TableRow>
              <TableHeaderCell className="px-lg py-md">Symbol</TableHeaderCell>
              <TableHeaderCell className="px-lg py-md">LTP</TableHeaderCell>
              <TableHeaderCell className="px-lg py-md">Change</TableHeaderCell>
              <TableHeaderCell className="px-lg py-md">Volume</TableHeaderCell>
              <TableHeaderCell className="px-lg py-md">Signal</TableHeaderCell>
            </TableRow>
          </TableHeader>
          <tbody>
            {!data.length && <TableRow><TableCell colSpan={5}>Market movers unavailable</TableCell></TableRow>}
            {data.map((row) => (
              <TableRow key={row.symbol} hover>
                <TableCell className="font-semibold text-foreground px-lg py-md">{formatStockSymbol(row.symbol)}</TableCell>
                <TableCell className="font-mono px-lg py-md">{row.ltp}</TableCell>
                <TableCell className={`font-mono font-semibold px-lg py-md ${row.positive ? 'text-bullish' : 'text-bearish'}`}>
                  {row.change}
                </TableCell>
                <TableCell className="font-mono text-muted-foreground px-lg py-md">{row.volume}</TableCell>
                <TableCell className="px-lg py-md">
                  <Badge
                    variant={row.signal === 'BULLISH' ? 'success' : row.signal === 'BEARISH' ? 'destructive' : 'warning'}
                    size="sm"
                    dot
                  >
                    {row.signal}
                  </Badge>
                </TableCell>
              </TableRow>
            ))}
          </tbody>
        </Table>
      </CardBody>
    </Card>
  );
}

function MarketMoversSkeleton() {
  return (
    <Card className="card-dashboard col-span-12">
      <CardHeader className="p-0 pb-lg px-lg flex flex-row items-center justify-between">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="h-5 w-16" />
      </CardHeader>
      <CardBody className="p-0">
        <div className="space-y-2 p-lg">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="flex items-center gap-4">
              <Skeleton className="h-4 w-20" />
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-4 w-20" />
              <Skeleton className="h-4 w-16" />
              <Skeleton className="h-5 w-20" />
            </div>
          ))}
        </div>
      </CardBody>
    </Card>
  );
}

function SentinelFeedSection() {
  const navigate = useNavigate();
  const alerts = [
    { type: 'ORB BREAKOUT', color: 'text-bullish', symbol: 'TATAMOTORS', message: 'Crossed 15m high with 3.4x avg volume', time: '11:15:02' },
    { type: 'CONFLUENCE ALERT', color: 'text-warning', symbol: 'SBIN', message: 'VWAP retest + Supertrend bullish confirmation', time: '11:08:44' },
    { type: 'VOL SURGE', color: 'text-info', symbol: 'BHARTIARTL', message: 'Sudden institutional sweep: 450k shares in 1 min', time: '10:55:10' },
  ];

  return (
    <Card className="card-dashboard col-span-12">
      <CardHeader className="p-0 pb-lg px-lg">
        <CardTitle className="text-base font-semibold flex items-center justify-between">
          <span>Sentinel examples</span>
        </CardTitle>
      </CardHeader>
      <CardBody className="p-0 space-y-sm px-lg pb-lg">
        {alerts.map((alert) => (
          <div key={alert.type} className="p-md rounded-lg bg-muted/40 border border-border/50 space-y-xs">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold">{alert.type}</span>
              <span className="text-[10px] text-muted-foreground font-mono">{alert.time}</span>
            </div>
            <p className="text-sm font-semibold text-foreground">{formatStockSymbol(alert.symbol)}</p>
            <p className="text-xs text-muted-foreground">{alert.message}</p>
          </div>
        ))}
        <Button
          variant="outline"
          className="w-full text-xs mt-sm"
          size="sm"
          onClick={() => navigate('/sentinel')}
        >
          Open Sentinel Desk →
        </Button>
      </CardBody>
    </Card>
  );
}

function SentinelFeedSkeleton() {
  return (
    <Card className="card-dashboard col-span-12">
      <CardHeader className="p-0 pb-lg px-lg">
        <CardTitle className="text-base font-semibold flex items-center justify-between">
          <Skeleton className="h-4 w-32" />
          <Skeleton className="h-2 w-2 rounded-full" />
        </CardTitle>
      </CardHeader>
      <CardBody className="p-0 space-y-sm px-lg pb-lg">
        {Array.from({ length: 3 }).map((_, i) => (
          <div key={i} className="p-md rounded-lg bg-muted/40 border border-border/50 space-y-xs">
            <div className="flex items-center justify-between">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="h-3 w-16" />
            </div>
            <Skeleton className="h-4 w-24" />
            <Skeleton className="h-3 w-48" />
          </div>
        ))}
        <Skeleton className="h-8 w-full" />
      </CardBody>
    </Card>
  );
}

function DashboardContent() {
  const portfolio = useLivePortfolio();
  const isLoadingKPIs = portfolio.isPending;
  const navigate = useNavigate();

  return (
    <div className="space-y-lg md:space-y-xl">
      <section aria-labelledby="dashboard-market-heading">
        <h2 id="dashboard-market-heading" className="mb-3 text-lg font-semibold">Market summary</h2>
        <div className="dashboard-grid"><MarketMoversSection /></div>
      </section>
      <section aria-labelledby="dashboard-portfolio-heading">
        <h2 id="dashboard-portfolio-heading" className="mb-3 text-lg font-semibold">Portfolio snapshot</h2>
        {portfolio.isError && <p role="status" className="mb-3 text-sm text-warning">Portfolio data unavailable</p>}
      <div className="kpi-grid">
        {isLoadingKPIs ? (
          Array.from({ length: 3 }).map((_, i) => <KPISkeleton key={i} />)
        ) : (
          <>
            <KPICard
              label="Portfolio Value"
              value={formatQuotePrice(portfolio.data?.summary.totalValue)}
              change={formatQuoteChange(portfolio.data?.summary.totalReturn)}
              changePositive={(portfolio.data?.summary.totalReturn ?? 0) >= 0}
              icon={<DollarSign className="h-5 w-5" />}
              iconBg="var(--color-muted)"
            />
            <KPICard
              label="Today's P&L"
              value={formatQuotePrice(portfolio.data?.summary.totalDayPnl)}
              changePositive={true}
              icon={<TrendingUp className="h-5 w-5" />}
              iconBg="color-mix(in srgb, var(--color-bullish) 12%, var(--color-card))"
            />
            <KPICard
              label="Active Positions"
              value={portfolio.data ? String(portfolio.data.holdings.length) : '—'}
              changePositive={true}
              icon={<Activity className="h-5 w-5" />}
              iconBg="color-mix(in srgb, var(--color-info) 12%, var(--color-card))"
            />
          </>
        )}
      </div>
      </section>

      <section aria-labelledby="dashboard-actions-heading">
        <h2 id="dashboard-actions-heading" className="mb-3 text-lg font-semibold">Next actions</h2>
        <div className="mb-4 flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => navigate('/chart')}>Open chart</Button>
          <Button variant="outline" onClick={() => navigate('/watchlist')}>View watchlist</Button>
          <Button variant="outline" onClick={() => navigate('/portfolio')}>View portfolio</Button>
        </div>
        <div className="dashboard-grid"><SentinelFeedSection /></div>
      </section>
    </div>
  );
}

export function Dashboard() {
  return (
    <div className="animate-in fade-in duration-base">
      <ErrorBoundary name="Dashboard KPIs" level="widget" fallback={<div className="kpi-grid">{Array.from({ length: 4 }).map((_, i) => <KPISkeleton key={i} />)}</div>}>
        <ErrorBoundary name="Dashboard Movers" level="widget" fallback={<MarketMoversSkeleton />}>
          <ErrorBoundary name="Dashboard Sentinel" level="widget" fallback={<SentinelFeedSkeleton />}>
            <DashboardContent />
          </ErrorBoundary>
        </ErrorBoundary>
      </ErrorBoundary>
    </div>
  );
}

export default Dashboard;