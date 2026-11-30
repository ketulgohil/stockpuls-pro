
import {
  Activity,
  DollarSign,
  Zap,
  ArrowUpRight,
  TrendingUp,
} from 'lucide-react';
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
  const data = [
    { symbol: 'RELIANCE', ltp: '₹2,980.40', change: '+2.15%', volume: '4.8M', signal: 'BULLISH' as const, positive: true },
    { symbol: 'TCS', ltp: '₹4,120.10', change: '+1.85%', volume: '2.1M', signal: 'BULLISH' as const, positive: true },
    { symbol: 'INFY', ltp: '₹1,845.00', change: '-0.75%', volume: '3.2M', signal: 'BEARISH' as const, positive: false },
    { symbol: 'HDFCBANK', ltp: '₹1,742.60', change: '+0.95%', volume: '5.6M', signal: 'NEUTRAL' as const, positive: true },
  ];

  return (
    <Card className="card-dashboard col-span-12 lg:col-span-8">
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
            {data.map((row) => (
              <TableRow key={row.symbol} hover>
                <TableCell className="font-semibold text-foreground px-lg py-md">{row.symbol}</TableCell>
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
    <Card className="card-dashboard col-span-12 lg:col-span-8">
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
  const alerts = [
    { type: 'ORB BREAKOUT', color: 'text-bullish', symbol: 'TATAMOTORS', message: 'Crossed 15m high with 3.4x avg volume', time: '11:15:02' },
    { type: 'CONFLUENCE ALERT', color: 'text-warning', symbol: 'SBIN', message: 'VWAP retest + Supertrend bullish confirmation', time: '11:08:44' },
    { type: 'VOL SURGE', color: 'text-info', symbol: 'BHARTIARTL', message: 'Sudden institutional sweep: 450k shares in 1 min', time: '10:55:10' },
  ];

  return (
    <Card className="card-dashboard col-span-12 lg:col-span-4">
      <CardHeader className="p-0 pb-lg px-lg">
        <CardTitle className="text-base font-semibold flex items-center justify-between">
          <span>Sentinel Live Feed</span>
          <span className="relative flex h-2 w-2" aria-hidden="true">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-bullish opacity-75" />
            <span className="relative inline-flex rounded-full h-2 w-2 bg-bullish" />
          </span>
        </CardTitle>
      </CardHeader>
      <CardBody className="p-0 space-y-sm px-lg pb-lg">
        {alerts.map((alert) => (
          <div key={alert.type} className="p-md rounded-lg bg-muted/40 border border-border/50 space-y-xs">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold">{alert.type}</span>
              <span className="text-[10px] text-muted-foreground font-mono">{alert.time}</span>
            </div>
            <p className="text-sm font-semibold text-foreground">{alert.symbol}</p>
            <p className="text-xs text-muted-foreground">{alert.message}</p>
          </div>
        ))}
        <Button variant="outline" className="w-full text-xs mt-sm" size="sm">
          Open Sentinel Desk →
        </Button>
      </CardBody>
    </Card>
  );
}

function SentinelFeedSkeleton() {
  return (
    <Card className="card-dashboard col-span-12 lg:col-span-4">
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
  // In a real app, these would come from React Query hooks
  const isLoadingKPIs = false;
  const isLoadingMovers = false;
  const isLoadingSentinel = false;

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Top Stat Cards - KPI Grid */}
      <div className="kpi-grid">
        {isLoadingKPIs ? (
          Array.from({ length: 4 }).map((_, i) => <KPISkeleton key={i} />)
        ) : (
          <>
            <KPICard
              label="Portfolio Value"
              value="₹12,45,820.00"
              change="+₹18,450.00 (+1.50%)"
              changePositive={true}
              icon={<DollarSign className="h-5 w-5" />}
              iconBg="rgba(15, 23, 42, 0.1)"
            />
            <KPICard
              label="Today's P&L"
              value="+₹8,420.50"
              change="+0.68%"
              changePositive={true}
              icon={<TrendingUp className="h-5 w-5" />}
              iconBg="rgba(38, 166, 154, 0.1)"
            />
            <KPICard
              label="Active Positions"
              value="6 Open"
              change="4 Profit · 2 Loss"
              changePositive={true}
              icon={<Activity className="h-5 w-5" />}
              iconBg="rgba(59, 130, 246, 0.1)"
            />
            <KPICard
              label="AI Sentinel Signals"
              value="3 New"
              change="High Confluence"
              changePositive={true}
              icon={<Zap className="h-5 w-5" />}
              iconBg="rgba(245, 158, 11, 0.1)"
            />
          </>
        )}
      </div>

      {/* Main Grid: Market Overview + Watchlist */}
      <div className="dashboard-grid">
        {/* Market Movers Table - spans 8 columns */}
        {isLoadingMovers ? <MarketMoversSkeleton /> : <MarketMoversSection />}

        {/* Sentinel Live Feed - spans 4 columns */}
        {isLoadingSentinel ? <SentinelFeedSkeleton /> : <SentinelFeedSection />}
      </div>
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