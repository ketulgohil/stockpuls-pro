import { formatStockSymbol } from '@/lib/stockSymbol';
import { Link } from 'react-router-dom';
import { ResearchTableRegion } from '@/features/research/researchTable';
import '@/features/research/research.css';
import { FeedStatus, formatFeedTime } from '@/features/feeds/FeedEntry';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { formatQuotePrice } from '@/api/liveQuotes';

import { useState, useMemo } from 'react';
import { Wrench, Calendar, Clock, FileText, Search, ExternalLink, CheckCircle, BarChart2, DollarSign, TrendingUp, Settings } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn, formatCompactCurrency } from '@/components/ui/cn';

type ToolCategory = 'market-hours' | 'holiday-calendar' | 'expiry-calendar' | 'block-deals' | 'corporate-actions' | 'symbol-search' | 'contract-details' | 'brokerage-calculator';

interface Tool {
  id: ToolCategory;
  title: string;
  description: string;
  icon: typeof Wrench;
  color: string;
  action?: () => void;
  comingSoon?: boolean;
}

interface MarketHoliday {
  date: string;
  day: string;
  occasion: string;
}

interface ExpiryDate {
  date: string;
  day: string;
  type: 'weekly' | 'monthly' | 'quarterly';
  index: string;
}

interface BlockDeal {
  symbol: string;
  quantity: number | string;
  price: number | string;
  value: number | string;
  client: string;
  dealType: string;
  date: string;
}

interface CorporateAction {
  symbol: string;
  name: string;
  action: string;
  exDate: string;
  recordDate: string;
  details: string;
}

interface ContractDetail {
  symbol: string;
  name: string;
  lotSize: number;
  tickSize: number;
  expiry: string;
  margin: string;
}

const MOCK_HOLIDAYS: MarketHoliday[] = [
  { date: '2024-01-26', day: 'Friday', occasion: 'Republic Day' },
  { date: '2024-03-08', day: 'Friday', occasion: 'Maha Shivaratri' },
  { date: '2024-03-25', day: 'Monday', occasion: 'Holi' },
  { date: '2024-03-29', day: 'Friday', occasion: 'Good Friday' },
  { date: '2024-04-11', day: 'Thursday', occasion: 'Id-Ul-Fitr (Ramzan Id)' },
  { date: '2024-04-17', day: 'Wednesday', occasion: 'Ram Navami' },
  { date: '2024-05-01', day: 'Wednesday', occasion: 'Maharashtra Day' },
  { date: '2024-06-17', day: 'Monday', occasion: 'Bakri Id' },
  { date: '2024-07-17', day: 'Wednesday', occasion: 'Muharram' },
  { date: '2024-08-15', day: 'Thursday', occasion: 'Independence Day' },
  { date: '2024-09-07', day: 'Saturday', occasion: 'Ganesh Chaturthi' },
  { date: '2024-10-02', day: 'Wednesday', occasion: 'Gandhi Jayanti' },
  { date: '2024-11-01', day: 'Friday', occasion: 'Diwali Laxmi Pujan' },
  { date: '2024-11-15', day: 'Friday', occasion: 'Guru Nanak Jayanti' },
  { date: '2024-12-25', day: 'Wednesday', occasion: 'Christmas' },
];

const MOCK_EXPIRIES: ExpiryDate[] = [
  { date: '2024-01-25', day: 'Thursday', type: 'monthly', index: 'NIFTY' },
  { date: '2024-01-25', day: 'Thursday', type: 'monthly', index: 'BANKNIFTY' },
  { date: '2024-01-25', day: 'Thursday', type: 'monthly', index: 'FINNIFTY' },
  { date: '2024-01-31', day: 'Wednesday', type: 'weekly', index: 'BANKNIFTY' },
  { date: '2024-02-07', day: 'Wednesday', type: 'weekly', index: 'BANKNIFTY' },
  { date: '2024-02-14', day: 'Wednesday', type: 'weekly', index: 'BANKNIFTY' },
  { date: '2024-02-22', day: 'Thursday', type: 'monthly', index: 'NIFTY' },
  { date: '2024-02-22', day: 'Thursday', type: 'monthly', index: 'BANKNIFTY' },
  { date: '2024-02-22', day: 'Thursday', type: 'monthly', index: 'FINNIFTY' },
  { date: '2024-02-28', day: 'Wednesday', type: 'weekly', index: 'BANKNIFTY' },
  { date: '2024-03-06', day: 'Wednesday', type: 'weekly', index: 'BANKNIFTY' },
  { date: '2024-03-13', day: 'Wednesday', type: 'weekly', index: 'BANKNIFTY' },
  { date: '2024-03-28', day: 'Thursday', type: 'monthly', index: 'NIFTY' },
  { date: '2024-03-28', day: 'Thursday', type: 'monthly', index: 'BANKNIFTY' },
  { date: '2024-03-28', day: 'Thursday', type: 'monthly', index: 'FINNIFTY' },
];

const MOCK_CORPORATE_ACTIONS: CorporateAction[] = [
  { symbol: 'RELIANCE', name: 'Reliance Industries', action: 'Dividend', exDate: '2024-02-15', recordDate: '2024-02-16', details: '₹9.00 per share (Final Dividend)' },
  { symbol: 'TCS', name: 'Tata Consultancy Services', action: 'Dividend', exDate: '2024-02-20', recordDate: '2024-02-21', details: '₹28.00 per share (Interim Dividend)' },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', action: 'Stock Split', exDate: '2024-03-01', recordDate: '2024-03-02', details: '1:5 Stock Split (Face value ₹1 to ₹2)' },
  { symbol: 'INFY', name: 'Infosys', action: 'Buyback', exDate: '2024-03-10', recordDate: '2024-03-11', details: 'Buyback at ₹1,850 per share' },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', action: 'Dividend', exDate: '2024-03-15', recordDate: '2024-03-16', details: '₹8.50 per share (Final Dividend)' },
  { symbol: 'HINDUNILVR', name: 'Hindustan Unilever', action: 'Bonus', exDate: '2024-03-20', recordDate: '2024-03-21', details: '1:1 Bonus Issue' },
  { symbol: 'ITC', name: 'ITC', action: 'Dividend', exDate: '2024-03-25', recordDate: '2024-03-26', details: '₹6.50 per share (Final Dividend)' },
  { symbol: 'SBIN', name: 'State Bank of India', action: 'Dividend', exDate: '2024-04-01', recordDate: '2024-04-02', details: '₹12.00 per share (Final Dividend)' },
];

const MOCK_CONTRACTS: ContractDetail[] = [
  { symbol: 'NIFTY', name: 'NIFTY 50', lotSize: 50, tickSize: 0.05, expiry: 'Monthly (Last Thursday)', margin: '~12% NRML / ~5% MIS' },
  { symbol: 'BANKNIFTY', name: 'Bank NIFTY', lotSize: 15, tickSize: 0.05, expiry: 'Weekly (Wednesday) / Monthly (Last Thursday)', margin: '~15% NRML / ~6% MIS' },
  { symbol: 'FINNIFTY', name: 'Nifty Financial Services', lotSize: 40, tickSize: 0.05, expiry: 'Monthly (Last Tuesday)', margin: '~13% NRML / ~5% MIS' },
  { symbol: 'MIDCPNIFTY', name: 'Nifty Midcap Select', lotSize: 75, tickSize: 0.05, expiry: 'Monthly (Last Monday)', margin: '~14% NRML / ~6% MIS' },
  { symbol: 'RELIANCE', name: 'Reliance Industries', lotSize: 250, tickSize: 0.05, expiry: 'Monthly (Last Thursday)', margin: '~20% NRML / ~10% MIS' },
  { symbol: 'TCS', name: 'Tata Consultancy Services', lotSize: 150, tickSize: 0.05, expiry: 'Monthly (Last Thursday)', margin: '~22% NRML / ~11% MIS' },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', lotSize: 550, tickSize: 0.05, expiry: 'Monthly (Last Thursday)', margin: '~18% NRML / ~9% MIS' },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', lotSize: 1375, tickSize: 0.05, expiry: 'Monthly (Last Thursday)', margin: '~19% NRML / ~9% MIS' },
];

const TOOLS: Tool[] = [
  { id: 'market-hours', title: 'Market Hours', description: 'NSE/BSE trading hours, pre-open, post-close, and special sessions', icon: Clock, color: 'text-primary' },
  { id: 'holiday-calendar', title: 'Holiday Calendar', description: 'NSE/BSE trading holidays for 2024 with dates and occasions', icon: Calendar, color: 'text-bullish' },
  { id: 'expiry-calendar', title: 'Expiry Calendar', description: 'Weekly & monthly F&O expiry dates for NIFTY, BANKNIFTY, FINNIFTY', icon: Calendar, color: 'text-warning' },
  { id: 'block-deals', title: 'Block Deal Tracker', description: 'Reported NSE block transactions', icon: BarChart2, color: 'text-info' },
  { id: 'corporate-actions', title: 'Corporate Actions', description: 'Dividends, splits, buybacks, bonus issues with ex/record dates', icon: FileText, color: 'text-destructive' },
  { id: 'symbol-search', title: 'Symbol Search', description: 'Search NSE/BSE symbols with ISIN, sector, and series info', icon: Search, color: 'text-primary' },
  { id: 'contract-details', title: 'Contract Details', description: 'F&O contract specs: lot size, tick size, expiry, margin', icon: Settings, color: 'text-warning' },
  { id: 'brokerage-calculator', title: 'Brokerage Calculator', description: 'Calculate all-in brokerage, STT, taxes, and net P&L', icon: DollarSign, color: 'text-bullish' },
];

export function Tools() {
  const [activeTool, setActiveTool] = useState<ToolCategory>('market-hours');
  const blockDeals = useQuery({
    queryKey: ['block-deals'],
    queryFn: ({ signal }) => api.get<{ deals: BlockDeal[] }>('/deals/block', { signal }),
    enabled: activeTool === 'block-deals',
    refetchInterval: 60000,
  });
  const [searchQuery, setSearchQuery] = useState('');
  const filteredTools = useMemo(() =>
    TOOLS.filter(t =>
      t.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      t.description.toLowerCase().includes(searchQuery.toLowerCase())
    )
  , [searchQuery]);

  const renderMarketHours = () => (
    <div className="space-y-lg">
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-md">
        <InfoCard title="Pre-Open Session" time="09:00 - 09:15" description="Order collection, modification, cancellation. No trades executed." icon={Clock} color="text-info" />
        <InfoCard title="Normal Trading" time="09:15 - 15:30" description="Continuous trading session. All order types allowed." icon={TrendingUp} color="text-bullish" />
        <InfoCard title="Post-Close Session" time="15:40 - 16:00" description="Closing price calculation. Only market orders at closing price." icon={Clock} color="text-warning" />
        <InfoCard title="Muhurat Trading" time="Special Session" description="Diwali special 1-hour session. Dates announced annually." icon={CheckCircle} color="text-primary" />
      </div>
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Settings className="h-4 w-4 text-primary" />
            Session Details
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <ResearchTableRegion label="Session details, scroll for more columns">
            <table className="w-full text-sm" aria-label="Session details">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Session</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Time</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Duration</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                <tr><td className="px-4 py-3 font-mono text-sm">Pre-Open</td><td className="px-4 py-3 text-center font-mono">09:00-09:08</td><td className="px-4 py-3 text-center font-mono">8 min</td><td className="px-4 py-3 text-sm text-muted-foreground">Order entry</td></tr>
                <tr className="bg-muted/20"><td className="px-4 py-3 font-mono text-sm">Order Matching</td><td className="px-4 py-3 text-center font-mono">09:08-09:12</td><td className="px-4 py-3 text-center font-mono">4 min</td><td className="px-4 py-3 text-sm text-muted-foreground">Price discovery</td></tr>
                <tr><td className="px-4 py-3 font-mono text-sm">Buffer</td><td className="px-4 py-3 text-center font-mono">09:12-09:15</td><td className="px-4 py-3 text-center font-mono">3 min</td><td className="px-4 py-3 text-sm text-muted-foreground">Transition</td></tr>
                <tr className="bg-muted/20"><td className="px-4 py-3 font-mono text-sm font-semibold text-bullish">Normal Market</td><td className="px-4 py-3 text-center font-mono font-semibold">09:15-15:30</td><td className="px-4 py-3 text-center font-mono">6h 15m</td><td className="px-4 py-3 text-sm text-muted-foreground">Continuous trading</td></tr>
                <tr><td className="px-4 py-3 font-mono text-sm">Closing Session</td><td className="px-4 py-3 text-center font-mono">15:30-15:40</td><td className="px-4 py-3 text-center font-mono">10 min</td><td className="px-4 py-3 text-sm text-muted-foreground">VWAP calc</td></tr>
                <tr className="bg-muted/20"><td className="px-4 py-3 font-mono text-sm">Post-Close</td><td className="px-4 py-3 text-center font-mono">15:40-16:00</td><td className="px-4 py-3 text-center font-mono">20 min</td><td className="px-4 py-3 text-sm text-muted-foreground">Market orders at close</td></tr>
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>
    </div>
  );

  const renderHolidayCalendar = () => (
    <div className="space-y-lg">
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Calendar className="h-4 w-4 text-primary" />
            NSE/BSE Trading Holidays 2024
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <ResearchTableRegion label="Market holidays, scroll for more columns">
            <table className="w-full text-sm" aria-label="Market holidays">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Date</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Day</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Occasion</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {MOCK_HOLIDAYS.map((holiday, index) => (
                  <tr key={holiday.date} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                    <td className="px-4 py-3 font-mono text-sm text-foreground">{new Date(holiday.date).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })}</td>
                    <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{holiday.day}</td>
                    <td className="px-4 py-3 font-medium text-foreground">{holiday.occasion}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>
    </div>
  );

  const renderExpiryCalendar = () => (
    <div className="space-y-lg">
      <div className="flex flex-wrap gap-sm mb-md">
        <Badge variant="default" className="text-xs">Weekly: BANKNIFTY Wednesdays</Badge>
        <Badge variant="default" className="text-xs">Monthly: NIFTY/BANKNIFTY/FINNIFTY Last Thursday</Badge>
        <Badge variant="default" className="text-xs">Monthly: MIDCPNIFTY Last Monday</Badge>
      </div>
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Calendar className="h-4 w-4 text-primary" />
            F&O Expiry Dates 2024
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <ResearchTableRegion label="Expiry dates, scroll for more columns">
            <table className="w-full text-sm" aria-label="Expiry dates">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Date</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Day</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Type</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Index</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {MOCK_EXPIRIES.map((expiry, index) => (
                  <tr key={`${expiry.date}-${expiry.index}-${index}`} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                    <td className="px-4 py-3 font-mono text-sm text-foreground">{new Date(expiry.date).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })}</td>
                    <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{expiry.day}</td>
                    <td className="px-4 py-3 text-center">
                      <Badge variant={expiry.type === 'weekly' ? 'info' : 'default'} size="sm" className="text-[10px]">
                        {expiry.type === 'weekly' ? 'Weekly' : 'Monthly'}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{expiry.index}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>
    </div>
  );

  const renderBlockDeals = () => (
    <div className="space-y-lg">
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <BarChart2 className="h-4 w-4 text-primary" />
            Recent Block Deals
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <ResearchTableRegion label="Block deals, scroll for more columns">
            <table className="w-full text-sm" aria-label="Block deals">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Time</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Qty</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Price</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wide">Value</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Client</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Side</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {!blockDeals.data?.deals.length && (
                  <tr><td colSpan={7} className="p-4 text-center text-muted-foreground">
                    {blockDeals.isPending ? 'Loading reported deals…' : blockDeals.isError ? '—' : 'No reported block deals available'}
                  </td></tr>
                )}
                {(blockDeals.data?.deals ?? []).map((deal, index) => (
                  <tr key={deal.symbol + index} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                    <td className="px-4 py-3 font-mono text-sm text-muted-foreground">{deal.date}</td>
                    <td className="px-4 py-3 font-semibold text-foreground">{formatStockSymbol(deal.symbol)}</td>
                    <td className="px-4 py-3 text-right font-mono text-sm text-foreground">{deal.quantity ? Number(deal.quantity).toLocaleString('en-IN') : '—'}</td>
                    <td className="px-4 py-3 text-right font-mono text-sm text-foreground">{formatQuotePrice(Number(deal.price))}</td>
                    <td className="px-4 py-3 text-right font-mono text-sm text-bullish">{formatCompactCurrency(Number(deal.value))}</td>
                    <td className="px-4 py-3 text-sm text-bullish">{deal.client}</td>
                    <td className="px-4 py-3 text-sm text-destructive">{deal.dealType}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>
    </div>
  );

  const renderCorporateActions = () => (
    <div className="space-y-lg">
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-sm">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <FileText className="h-4 w-4 text-primary" />
            Upcoming Corporate Actions
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <ResearchTableRegion label="Corporate actions, scroll for more columns">
            <table className="w-full text-sm" aria-label="Corporate actions">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Action</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Ex-Date</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Record Date</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {MOCK_CORPORATE_ACTIONS.map((action, index) => (
                  <tr key={action.symbol + index} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                    <td className="px-4 py-3 font-semibold text-foreground">{formatStockSymbol(action.symbol)}</td>
                    <td className="px-4 py-3">
                      <Badge variant="info" size="sm" className="text-[10px]">{action.action}</Badge>
                    </td>
                    <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{new Date(action.exDate).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}</td>
                    <td className="px-4 py-3 text-center font-mono text-sm text-muted-foreground">{new Date(action.recordDate).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}</td>
                    <td className="px-4 py-3 text-sm text-muted-foreground">{action.details}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>
    </div>
  );

  const renderSymbolSearch = () => (
    <div className="space-y-lg">
      <div className="relative max-w-md">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
        <Input
          type="text"
          placeholder="Search symbols (e.g., RELIANCE, TCS)..."
          value={searchQuery}
          onChange={e => setSearchQuery(e.target.value.toUpperCase())}
          className="pl-10 h-9"
        />
      </div>
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Search className="h-4 w-4 text-primary" />
            NSE/BSE Symbol Directory
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <ResearchTableRegion label="Symbol directory, scroll for more columns">
            <table className="w-full text-sm" aria-label="Symbol directory">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Name</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Exchange</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Series</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Sector</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">ISIN</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {[
                  { symbol: 'RELIANCE', name: 'Reliance Industries Ltd', exchange: 'NSE', series: 'EQ', sector: 'Oil & Gas', isin: 'INE002A01018' },
                  { symbol: 'TCS', name: 'Tata Consultancy Services Ltd', exchange: 'NSE', series: 'EQ', sector: 'IT', isin: 'INE467B01029' },
                  { symbol: 'HDFCBANK', name: 'HDFC Bank Ltd', exchange: 'NSE', series: 'EQ', sector: 'Banking', isin: 'INE040A01034' },
                  { symbol: 'ICICIBANK', name: 'ICICI Bank Ltd', exchange: 'NSE', series: 'EQ', sector: 'Banking', isin: 'INE090A01021' },
                  { symbol: 'INFY', name: 'Infosys Ltd', exchange: 'NSE', series: 'EQ', sector: 'IT', isin: 'INE009A01021' },
                  { symbol: 'HINDUNILVR', name: 'Hindustan Unilever Ltd', exchange: 'NSE', series: 'EQ', sector: 'FMCG', isin: 'INE030A01027' },
                  { symbol: 'ITC', name: 'ITC Ltd', exchange: 'NSE', series: 'EQ', sector: 'FMCG', isin: 'INE154A01025' },
                  { symbol: 'SBIN', name: 'State Bank of India', exchange: 'NSE', series: 'EQ', sector: 'Banking', isin: 'INE062A01020' },
                  { symbol: 'BHARTIARTL', name: 'Bharti Airtel Ltd', exchange: 'NSE', series: 'EQ', sector: 'Telecom', isin: 'INE397D01024' },
                  { symbol: 'KOTAKBANK', name: 'Kotak Mahindra Bank Ltd', exchange: 'NSE', series: 'EQ', sector: 'Banking', isin: 'INE237A01028' },
                ].filter(s => s.symbol.includes(searchQuery) || s.name.toUpperCase().includes(searchQuery)).map((stock, index) => (
                  <tr key={stock.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                    <td className="px-4 py-3 font-mono text-sm font-semibold text-foreground">{formatStockSymbol(stock.symbol)}</td>
                    <td className="px-4 py-3 text-sm text-foreground">{stock.name}</td>
                    <td className="px-4 py-3 text-center font-mono text-sm">{stock.exchange}</td>
                    <td className="px-4 py-3 text-center font-mono text-sm">{stock.series}</td>
                    <td className="px-4 py-3 text-center text-sm text-muted-foreground">{stock.sector}</td>
                    <td className="px-4 py-3 text-center font-mono text-xs text-muted-foreground">{stock.isin}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>
    </div>
  );

  const renderContractDetails = () => (
    <div className="space-y-lg">
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Settings className="h-4 w-4 text-primary" />
            F&O Contract Specifications
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <ResearchTableRegion label="Contract details, scroll for more columns">
            <table className="w-full text-sm" aria-label="Contract details">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Symbol</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wide">Name</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Lot Size</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Tick Size</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Expiry</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-muted-foreground uppercase tracking-wide">Margin (NRML/MIS)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {MOCK_CONTRACTS.map((contract, index) => (
                  <tr key={contract.symbol} className={index % 2 === 0 ? 'bg-muted/20' : ''}>
                    <td className="px-4 py-3 font-mono text-sm font-semibold text-foreground">{formatStockSymbol(contract.symbol)}</td>
                    <td className="px-4 py-3 text-sm text-foreground">{contract.name}</td>
                    <td className="px-4 py-3 text-center font-mono text-sm text-foreground">{contract.lotSize}</td>
                    <td className="px-4 py-3 text-center font-mono text-sm text-foreground">₹{contract.tickSize.toFixed(2)}</td>
                    <td className="px-4 py-3 text-center text-sm text-muted-foreground">{contract.expiry}</td>
                    <td className="px-4 py-3 text-center font-mono text-xs text-muted-foreground">{contract.margin}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResearchTableRegion>
        </CardBody>
      </Card>
    </div>
  );

  const renderBrokerageCalculator = () => (
    <div className="space-y-lg">
      <p className="text-sm text-muted-foreground">
        Use the <Button variant="outline" size="sm" asChild className="h-auto px-2 py-0.5 text-primary hover:text-primary/80"><Link to="/calculators"><ExternalLink className="h-3 w-3 mr-1" aria-hidden="true" />Trading Calculators</Link></Button> page for a full-featured brokerage calculator with all charges.
      </p>
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <DollarSign className="h-4 w-4 text-primary" />
            Charge Breakdown (Typical)
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
            <ChargeCard title="Brokerage" value="₹20/order" description="Flat fee per executed order (both buy & sell)" color="text-warning" />
            <ChargeCard title="STT" value="0.1% (Delivery) / 0.025% (Intraday Sell)" description="Securities Transaction Tax" color="text-destructive" />
            <ChargeCard title="Exchange Txn" value="0.00345%" description="NSE/BSE transaction charges" color="text-info" />
            <ChargeCard title="GST" value="18% on (Brokerage + Exchange Txn)" description="Goods & Services Tax" color="text-primary" />
            <ChargeCard title="SEBI Fee" value="₹10 per Cr" description="SEBI turnover fee" color="text-muted-foreground" />
            <ChargeCard title="Stamp Duty" value="0.015% (Buy side only)" description="State stamp duty on delivery" color="text-bullish" />
          </div>
        </CardBody>
      </Card>
    </div>
  );

  const toolRenderers: Record<ToolCategory, () => React.ReactNode> = {
    'market-hours': renderMarketHours,
    'holiday-calendar': renderHolidayCalendar,
    'expiry-calendar': renderExpiryCalendar,
    'block-deals': renderBlockDeals,
    'corporate-actions': renderCorporateActions,
    'symbol-search': renderSymbolSearch,
    'contract-details': renderContractDetails,
    'brokerage-calculator': renderBrokerageCalculator,
  };

  return (
    <div className="research-workspace space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Wrench className="h-6 w-6 text-primary" aria-hidden="true" />
            Trading Utilities
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Reference examples for schedules and charges, plus reported block deals.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <span className="text-xs text-muted-foreground hidden sm:inline">
            {activeTool === 'block-deals' && blockDeals.dataUpdatedAt ? `Feed received ${formatFeedTime(blockDeals.dataUpdatedAt)}` : ''}
          </span>
        </div>
      </div>

      {/* Tool Selector */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <Search className="h-4 w-4" />
            Select Tool
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="relative max-w-md mb-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
            <Input
              type="text"
              aria-label="Search trading utilities"
              placeholder="Search tools…"
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="pl-10 h-9"
            />
          </div>
          <div className="flex flex-wrap gap-sm">
            {filteredTools.map((tool) => (
              <Button
                key={tool.id}
                variant={activeTool === tool.id ? 'primary' : 'outline'}
                size="sm"
                onClick={() => setActiveTool(tool.id)}
                aria-pressed={activeTool === tool.id}
                className="transition-colors flex items-center gap-sm"
              >
                <tool.icon className={cn('h-4 w-4', tool.color)} aria-hidden="true" />
                {tool.title}
              </Button>
            ))}
          </div>
        </CardBody>
      </Card>

      {filteredTools.length === 0 && <p className="text-sm text-muted-foreground" role="status">No tools match your search.</p>}
      <div className="flex flex-wrap items-center gap-2">
        {activeTool === 'block-deals' ? <FeedStatus variant="info">Reported block deals</FeedStatus> : <FeedStatus>Reference sample</FeedStatus>}
        {activeTool === 'brokerage-calculator' && <Button asChild variant="outline" size="sm"><Link to="/calculators">Open charge calculator</Link></Button>}
      </div>
      {activeTool === 'block-deals' && blockDeals.isError && <div className="flex flex-wrap items-center gap-2">
        <p role="status" className="text-sm text-warning">{blockDeals.data ? 'Refresh failed. Showing previous block deals.' : 'Block deal feed unavailable.'}</p>
        <Button size="sm" variant="outline" onClick={() => void blockDeals.refetch()}>Retry block deals</Button>
      </div>}
      {/* Active Tool Content */}
      <div className="space-y-lg">
        {toolRenderers[activeTool]()}
      </div>

      {/* Quick Links */}
      <Card className="card-dashboard">
        <CardHeader className="p-0 pb-lg px-lg">
          <CardTitle className="text-base font-semibold flex items-center gap-sm">
            <ExternalLink className="h-4 w-4 text-primary" />
            External Resources
          </CardTitle>
        </CardHeader>
        <CardBody className="p-0 px-lg pb-lg">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-md">
            <QuickLink title="NSE Website" url="https://www.nseindia.com" description="Official NSE website" icon={ExternalLink} />
            <QuickLink title="BSE Website" url="https://www.bseindia.com" description="Official BSE website" icon={ExternalLink} />
            <QuickLink title="SEBI" url="https://www.sebi.gov.in" description="Securities & Exchange Board of India" icon={ExternalLink} />
            <QuickLink title="NSDL/CDSL" url="https://nsdl.co.in" description="Depository services" icon={ExternalLink} />
            <QuickLink title="MCX" url="https://www.mcxindia.com" description="Multi Commodity Exchange" icon={ExternalLink} />
            <QuickLink title="NCFM" url="https://www.ncfm-india.com" description="NSE Certification" icon={ExternalLink} />
            <QuickLink title="RBI" url="https://www.rbi.org.in" description="Reserve Bank of India" icon={ExternalLink} />
            <QuickLink title="Income Tax" url="https://www.incometax.gov.in" description="IT Dept e-filing" icon={ExternalLink} />
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

function InfoCard({ title, time, description, icon: Icon, color }: { title: string; time: string; description: string; icon: typeof Clock; color: string }) {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg">
        <div className="flex items-center justify-between mb-sm">
          <div className="flex items-center gap-sm">
            <Icon className={cn('h-5 w-5', color)} aria-hidden="true" />
            <span className="font-semibold text-foreground">{title}</span>
          </div>
          <span className="font-mono text-sm text-muted-foreground">{time}</span>
        </div>
        <p className="text-sm text-muted-foreground">{description}</p>
      </CardBody>
    </Card>
  );
}

function ChargeCard({ title, value, description, color }: { title: string; value: string; description: string; color: string }) {
  return (
    <div className="p-md bg-muted/30 rounded-lg border border-border/50">
      <div className="flex items-center gap-sm mb-xs">
        <span className="text-xs text-muted-foreground uppercase tracking-wide">{title}</span>
      </div>
      <p className={cn('font-bold font-mono text-sm', color)}>{value}</p>
      <p className="text-[10px] text-muted-foreground mt-xs">{description}</p>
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

export default Tools;