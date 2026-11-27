'use client';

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

export function Dashboard() {
  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Top Stat Cards - KPI Grid */}
      <div className="kpi-grid">
        <Card className="card-dashboard">
          <CardBody className="p-0 flex items-center justify-between">
            <div className="p-lg">
              <p className="text-xs font-medium text-muted-foreground">Portfolio Value</p>
              <h3 className="text-xl font-bold font-mono text-foreground mt-1">₹12,45,820.00</h3>
              <p className="text-xs font-semibold text-bullish flex items-center gap-0.5 mt-1">
                <ArrowUpRight className="h-3 w-3" /> +₹18,450.00 (+1.50%)
              </p>
            </div>
            <div className="h-10 w-10 rounded-lg bg-primary/10 text-primary flex items-center justify-center mr-lg">
              <DollarSign className="h-5 w-5" />
            </div>
          </CardBody>
        </Card>

        <Card className="card-dashboard">
          <CardBody className="p-0 flex items-center justify-between">
            <div className="p-lg">
              <p className="text-xs font-medium text-muted-foreground">Today's P&L</p>
              <h3 className="text-xl font-bold font-mono text-bullish mt-1">+₹8,420.50</h3>
              <p className="text-xs font-semibold text-bullish flex items-center gap-0.5 mt-1">
                <ArrowUpRight className="h-3 w-3" /> +0.68%
              </p>
            </div>
            <div className="h-10 w-10 rounded-lg bg-bullish/10 text-bullish flex items-center justify-center mr-lg">
              <TrendingUp className="h-5 w-5" />
            </div>
          </CardBody>
        </Card>

        <Card className="card-dashboard">
          <CardBody className="p-0 flex items-center justify-between">
            <div className="p-lg">
              <p className="text-xs font-medium text-muted-foreground">Active Positions</p>
              <h3 className="text-xl font-bold font-mono text-foreground mt-1">6 Open</h3>
              <p className="text-xs text-muted-foreground mt-1">4 Profit · 2 Loss</p>
            </div>
            <div className="h-10 w-10 rounded-lg bg-info/10 text-info flex items-center justify-center mr-lg">
              <Activity className="h-5 w-5" />
            </div>
          </CardBody>
        </Card>

        <Card className="card-dashboard">
          <CardBody className="p-0 flex items-center justify-between">
            <div className="p-lg">
              <p className="text-xs font-medium text-muted-foreground">AI Sentinel Signals</p>
              <h3 className="text-xl font-bold font-mono text-foreground mt-1">3 New</h3>
              <p className="text-xs font-semibold text-warning flex items-center gap-0.5 mt-1">
                <Zap className="h-3 w-3" /> High Confluence
              </p>
            </div>
            <div className="h-10 w-10 rounded-lg bg-warning/10 text-warning flex items-center justify-center mr-lg">
              <Zap className="h-5 w-5" />
            </div>
          </CardBody>
        </Card>
      </div>

      {/* Main Grid: Market Overview + Watchlist */}
      <div className="dashboard-grid">
        {/* Market Movers Table - spans 8 columns */}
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
                <TableRow hover>
                  <TableCell className="font-semibold text-foreground px-lg py-md">RELIANCE</TableCell>
                  <TableCell className="font-mono px-lg py-md">₹2,980.40</TableCell>
                  <TableCell className="font-mono text-bullish font-semibold px-lg py-md">+2.15%</TableCell>
                  <TableCell className="font-mono text-muted-foreground px-lg py-md">4.8M</TableCell>
                  <TableCell className="px-lg py-md">
                    <Badge variant="success" size="sm" dot>BULLISH</Badge>
                  </TableCell>
                </TableRow>
                <TableRow hover>
                  <TableCell className="font-semibold text-foreground px-lg py-md">TCS</TableCell>
                  <TableCell className="font-mono px-lg py-md">₹4,120.10</TableCell>
                  <TableCell className="font-mono text-bullish font-semibold px-lg py-md">+1.85%</TableCell>
                  <TableCell className="font-mono text-muted-foreground px-lg py-md">2.1M</TableCell>
                  <TableCell className="px-lg py-md">
                    <Badge variant="success" size="sm" dot>BULLISH</Badge>
                  </TableCell>
                </TableRow>
                <TableRow hover>
                  <TableCell className="font-semibold text-foreground px-lg py-md">INFY</TableCell>
                  <TableCell className="font-mono px-lg py-md">₹1,845.00</TableCell>
                  <TableCell className="font-mono text-bearish font-semibold px-lg py-md">-0.75%</TableCell>
                  <TableCell className="font-mono text-muted-foreground px-lg py-md">3.2M</TableCell>
                  <TableCell className="px-lg py-md">
                    <Badge variant="destructive" size="sm" dot>BEARISH</Badge>
                  </TableCell>
                </TableRow>
                <TableRow hover>
                  <TableCell className="font-semibold text-foreground px-lg py-md">HDFCBANK</TableCell>
                  <TableCell className="font-mono px-lg py-md">₹1,742.60</TableCell>
                  <TableCell className="font-mono text-bullish font-semibold px-lg py-md">+0.95%</TableCell>
                  <TableCell className="font-mono text-muted-foreground px-lg py-md">5.6M</TableCell>
                  <TableCell className="px-lg py-md">
                    <Badge variant="warning" size="sm" dot>NEUTRAL</Badge>
                  </TableCell>
                </TableRow>
              </tbody>
            </Table>
          </CardBody>
        </Card>

        {/* Sentinel Live Feed - spans 4 columns */}
        <Card className="card-dashboard col-span-12 lg:col-span-4">
          <CardHeader className="p-0 pb-lg px-lg">
            <CardTitle className="text-base font-semibold flex items-center justify-between">
              <span>Sentinel Live Feed</span>
              <span className="relative flex h-2 w-2">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-bullish opacity-75" />
                <span className="relative inline-flex rounded-full h-2 w-2 bg-bullish" />
              </span>
            </CardTitle>
          </CardHeader>
          <CardBody className="p-0 space-y-sm px-lg pb-lg">
            <div className="p-md rounded-lg bg-muted/40 border border-border/50 space-y-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-bullish">ORB BREAKOUT</span>
                <span className="text-[10px] text-muted-foreground font-mono">11:15:02</span>
              </div>
              <p className="text-sm font-semibold text-foreground">TATAMOTORS</p>
              <p className="text-xs text-muted-foreground">Crossed 15m high with 3.4x avg volume</p>
            </div>

            <div className="p-md rounded-lg bg-muted/40 border border-border/50 space-y-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-warning">CONFLUENCE ALERT</span>
                <span className="text-[10px] text-muted-foreground font-mono">11:08:44</span>
              </div>
              <p className="text-sm font-semibold text-foreground">SBIN</p>
              <p className="text-xs text-muted-foreground">VWAP retest + Supertrend bullish confirmation</p>
            </div>

            <div className="p-md rounded-lg bg-muted/40 border border-border/50 space-y-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-info">VOL SURGE</span>
                <span className="text-[10px] text-muted-foreground font-mono">10:55:10</span>
              </div>
              <p className="text-sm font-semibold text-foreground">BHARTIARTL</p>
              <p className="text-xs text-muted-foreground">Sudden institutional sweep: 450k shares in 1 min</p>
            </div>

            <Button variant="outline" className="w-full text-xs mt-sm" size="sm">
              Open Sentinel Desk →
            </Button>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
export default Dashboard;