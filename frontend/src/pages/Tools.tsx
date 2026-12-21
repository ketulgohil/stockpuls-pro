import { useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { BarChart2, Calendar, Clock, DollarSign, ExternalLink, FileText, Search, Settings, Wrench } from 'lucide-react';
import { api } from '@/api/client';
import { formatQuotePrice } from '@/api/liveQuotes';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { FeedTime } from '@/features/feeds/FeedEntry';
import { ResearchTableRegion } from '@/features/research/researchTable';
import '@/features/research/research.css';
import { formatStockSymbol } from '@/lib/stockSymbol';

const TOOLS = [
  ['market-hours', 'Market Hours', Clock], ['holiday-calendar', 'Holiday Calendar', Calendar],
  ['expiry-calendar', 'Expiry Calendar', Calendar], ['block-deals', 'Block Deals', BarChart2],
  ['corporate-actions', 'Corporate Actions', FileText], ['symbol-search', 'Symbol Search', Search],
  ['contract-details', 'Contract Details', Settings], ['brokerage-calculator', 'Brokerage Calculator', DollarSign],
] as const;

const EXTERNAL_RESOURCES = [
  ['NSE', 'https://www.nseindia.com'], ['BSE', 'https://www.bseindia.com'],
  ['SEBI', 'https://www.sebi.gov.in'], ['NSDL', 'https://nsdl.co.in'],
  ['MCX', 'https://www.mcxindia.com'], ['NCFM', 'https://www.ncfm-india.com'],
  ['RBI', 'https://www.rbi.org.in'], ['Income Tax', 'https://www.incometax.gov.in'],
] as const;

const IST_DATE = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata', dateStyle: 'short' });
const IST_TIME = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const ACTION_NOTICE = /\b(?:dividends?|buy[ -]?backs?|bonus(?:\s+issue)?|stock\s+splits?|split\s+of\s+shares|sub[ -]?division|rights\s+issue|face\s+value\s+split)\b/i;

interface ContractFeed {
  symbol: string;
  expiries: string[];
  selected_expiry: string | null;
  contracts: Array<{
    instrument_key: string;
    trading_symbol: string | null;
    type: string | null;
    strike: number | null;
    lot_size: number | null;
    tick_size: number | null;
    weekly: boolean | null;
  }>;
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

interface Notice {
  symbol: string;
  company?: string;
  exchange?: string;
  category?: string;
  subject?: string;
  publishedAt?: string;
  pdfUrl?: string;
}

function numeric(value: number | string | null | undefined) {
  if (value == null || value === '') return '—';
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString('en-IN', { maximumFractionDigits: 6 }) : '—';
}

function rupees(value: number | string | null | undefined) {
  return value == null || value === '' ? '—' : formatQuotePrice(Number(value));
}

function disclosureUrl(value: string | undefined) {
  try {
    const url = new URL(value ?? '');
    if (url.protocol === 'https:') return url.href;
  } catch {
    return undefined;
  }
  return undefined;
}

function expiryText(value: string) {
  return <time dateTime={value}>{value}</time>;
}

function DataTable({ title, headings, rows, pending, failed, empty }: {
  title: string;
  headings: string[];
  rows: { key: string; cells: ReactNode[] }[];
  pending: boolean;
  failed: boolean;
  empty: string;
}) {
  return (
    <div className="space-y-3">
      {failed && <p role="status" className="text-sm text-warning">
        {rows.length ? 'Refresh failed. Showing the previous response.' : 'Data unavailable. Try refreshing.'}
      </p>}
      {!rows.length ? (!failed && <p role="status" className="text-sm text-muted-foreground">
        {pending ? 'Loading…' : empty}
      </p>) : (
        <ResearchTableRegion label={title}>
          <table className="w-full text-sm">
            <thead><tr className="border-b border-border bg-muted/30">
              {headings.map(heading => <th key={heading} scope="col" className="px-3 py-2 text-left">{heading}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-border/50">
              {rows.map(({ key, cells }) => <tr key={key}>
                {cells.map((cell, index) => <td key={headings[index]} className="px-3 py-2 tabular-nums">{cell}</td>)}
              </tr>)}
            </tbody>
          </table>
        </ResearchTableRegion>
      )}
    </div>
  );
}

export function Tools() {
  const [activeTool, setActiveTool] = useState<typeof TOOLS[number][0]>('market-hours');
  const [selectedDay, setSelectedDay] = useState('');
  const [symbol, setSymbol] = useState('NIFTY');
  const [underlyingInput, setUnderlyingInput] = useState('NIFTY');
  const [expiry, setExpiry] = useState('');
  const [search, setSearch] = useState('');
  const [searchInput, setSearchInput] = useState('');
  const today = IST_DATE.format(new Date());
  const day = selectedDay || today;
  const optionTool = activeTool === 'expiry-calendar' || activeTool === 'contract-details';

  const sessions = useQuery({
    queryKey: ['tools', 'sessions', day], enabled: activeTool === 'market-hours',
    queryFn: ({ signal }) => api.get<{ exchanges: Record<string, { start: string; end: string }[]> }>(
      '/market/sessions', { signal, params: { day } }),
    refetchInterval: 60_000, retry: false,
  });
  const holidays = useQuery({
    queryKey: ['tools', 'holidays'], enabled: activeTool === 'holiday-calendar',
    queryFn: async ({ signal }) => {
      const feed = await api.get<{ upcoming?: { date: string; name: string }[]; error?: string }>(
        '/downstox/holidays', { signal });
      if (feed.error) throw new Error(feed.error);
      return feed.upcoming ?? [];
    },
    staleTime: 5 * 60_000, retry: false,
  });
  const contracts = useQuery({
    queryKey: ['tools', 'option-contracts', symbol, expiry], enabled: optionTool,
    queryFn: ({ signal }) => api.get<ContractFeed>('/tools/option-contracts', {
      signal, params: { symbol, expiry: expiry || undefined }, timeout: 22_000,
    }),
    staleTime: 5 * 60_000, retry: false,
  });
  const blockDeals = useQuery({
    queryKey: ['block-deals'], enabled: activeTool === 'block-deals',
    queryFn: ({ signal }) => api.get<{ deals: BlockDeal[] }>('/deals/block', { signal }),
    refetchInterval: 60_000, retry: false,
  });
  const notices = useQuery({
    queryKey: ['tools', 'corporate-action-notices'], enabled: activeTool === 'corporate-actions',
    queryFn: ({ signal }) => api.get<{ announcements: Notice[] }>('/downstox/announcements', { signal }),
    staleTime: 60_000, retry: false,
  });
  const symbols = useQuery({
    queryKey: ['tools', 'symbols', search], enabled: activeTool === 'symbol-search' && Boolean(search),
    queryFn: ({ signal }) => api.get<{ symbol: string; name: string }[]>('/stocks/search', {
      signal, params: { query: search },
    }),
    retry: false,
  });
  const sources = {
    'market-hours': sessions, 'holiday-calendar': holidays, 'expiry-calendar': contracts,
    'contract-details': contracts, 'block-deals': blockDeals, 'corporate-actions': notices,
    'symbol-search': search ? symbols : null, 'brokerage-calculator': null,
  };
  const source = sources[activeTool];
  const title = TOOLS.find(([id]) => id === activeTool)?.[1];

  const panel = {
    'market-hours': <>
      <label className="flex w-fit flex-col gap-1 text-sm">Trading date (IST)
        <Input type="date" value={day} onChange={event => setSelectedDay(event.target.value)} />
      </label>
      <p className="text-sm text-muted-foreground">NSE and BSE equity sessions reported by Upstox. Times are in IST.</p>
      <DataTable title="Equity sessions" headings={['Exchange', 'Opens', 'Closes']}
        pending={sessions.isPending} failed={sessions.isError} empty="No equity session reported for this date."
        rows={['NSE', 'BSE'].flatMap(exchange => (sessions.data?.exchanges[exchange] ?? []).map(row => ({
          key: exchange + row.start,
          cells: [exchange, IST_TIME.format(new Date(row.start)), IST_TIME.format(new Date(row.end))],
        })))} />
    </>,
    'holiday-calendar': <>
      <p className="text-sm text-muted-foreground">Upcoming holidays from the Downstox calendar.</p>
      <DataTable title="Upcoming market holidays" headings={['Date', 'Holiday']}
        pending={holidays.isPending} failed={holidays.isError} empty="No upcoming holidays reported."
        rows={(holidays.data ?? []).filter(row => row.date >= today).map(row => ({
          key: `${row.date}-${row.name}`, cells: [expiryText(row.date), row.name],
        }))} />
    </>,
    'expiry-calendar': <>
      <p className="text-sm text-muted-foreground">Listed option expiries for {contracts.data?.symbol ?? symbol} · Upstox.</p>
      <DataTable title="Listed option expiries" headings={['Expiry', 'Contracts']}
        pending={contracts.isPending} failed={contracts.isError} empty="No upcoming option expiries for this underlying."
        rows={(contracts.data?.expiries ?? []).map(date => ({
          key: date, cells: [expiryText(date), <Button variant="outline" size="sm" onClick={() => {
            setExpiry(date);
            setActiveTool('contract-details');
          }}>View contracts for {date}</Button>],
        }))} />
    </>,
    'contract-details': <>
      <p className="text-sm text-muted-foreground">Listed option contract specifications from Upstox. Tick size is shown in the provider’s units.</p>
      {contracts.data && contracts.data.expiries.length > 0 && <label className="flex w-fit flex-col gap-1 text-sm">Expiry
        <select className="rounded border border-border bg-background px-3 py-2" value={contracts.data.selected_expiry ?? ''}
          onChange={event => setExpiry(event.target.value)}>
          {contracts.data.expiries.map(date => <option key={date} value={date}>{date}</option>)}
        </select>
      </label>}
      <DataTable title="Listed option contracts" headings={['Trading symbol', 'Strike (₹)', 'Option', 'Lot size', 'Tick size', 'Weekly']}
        pending={contracts.isPending} failed={contracts.isError} empty="No contracts returned for this selection."
        rows={(contracts.data?.contracts ?? []).map(row => ({
          key: row.instrument_key, cells: [row.trading_symbol || row.instrument_key, rupees(row.strike), row.type || '—',
            numeric(row.lot_size), numeric(row.tick_size), row.weekly == null ? '—' : row.weekly ? 'Yes' : 'No'],
        }))} />
    </>,
    'block-deals': <DataTable title="Reported NSE block deals"
      headings={['Disclosure date', 'Symbol', 'Shares', 'Price', 'Value', 'Client', 'Side']}
      pending={blockDeals.isPending} failed={blockDeals.isError} empty="No reported block deals available."
      rows={(blockDeals.data?.deals ?? []).map((row, index) => ({
        key: `${row.symbol}-${row.date}-${index}`,
        cells: [row.date || '—', formatStockSymbol(row.symbol), numeric(row.quantity), rupees(row.price),
          rupees(row.value), row.client || '—', row.dealType || '—'],
      }))} />,
    'corporate-actions': <>
      <p className="text-sm text-muted-foreground">Recent exchange notices from Downstox. Open the filing for confirmed ex-dates, record dates, and terms.</p>
      <DataTable title="Corporate-action notices" headings={['Published', 'Instrument', 'Exchange notice']}
        pending={notices.isPending} failed={notices.isError} empty="No recent corporate-action notices found in the feed."
        rows={(notices.data?.announcements ?? []).filter(row => ACTION_NOTICE.test(`${row.category ?? ''} ${row.subject ?? ''}`))
          .map((row, index) => {
            const url = disclosureUrl(row.pdfUrl);
            return {
              key: `${row.symbol}-${row.publishedAt}-${index}`,
              cells: [<FeedTime value={row.publishedAt} />,
                [formatStockSymbol(row.symbol), row.company, row.exchange].filter(Boolean).join(' · '),
                url ? <a href={url} target="_blank" rel="noreferrer" className="text-primary underline">{row.subject || 'Open exchange filing'}</a>
                  : row.subject || row.category || '—'],
            };
          })} />
    </>,
    'symbol-search': <>
      <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
        event.preventDefault();
        const query = searchInput.trim();
        if (query === search) void symbols.refetch();
        else setSearch(query);
      }}>
        <label className="flex flex-col gap-1 text-sm">Company or symbol
          <Input value={searchInput} onChange={event => setSearchInput(event.target.value)} required maxLength={60} />
        </label>
        <Button type="submit" disabled={!searchInput.trim() || symbols.isFetching}>Search</Button>
      </form>
      {search && <DataTable title="Stock search results" headings={['Symbol', 'Company']}
        pending={symbols.isPending} failed={symbols.isError} empty="No matching stocks."
        rows={(symbols.data ?? []).map(row => ({ key: row.symbol, cells: [formatStockSymbol(row.symbol), row.name] }))} />}
    </>,
    'brokerage-calculator': <Button variant="outline" asChild><Link to="/calculators">Open Trading Calculators</Link></Button>,
  };

  return (
    <div className="research-workspace space-y-4">
      <h1 className="flex items-center gap-2 text-xl font-semibold">
        <Wrench className="h-5 w-5 text-primary" aria-hidden="true" /> Trading Utilities
      </h1>
      <nav aria-label="Trading utilities" className="flex flex-wrap gap-2">
        {TOOLS.map(([id, name, Icon]) => (
          <Button key={id} size="sm" variant={activeTool === id ? 'primary' : 'outline'}
            aria-pressed={activeTool === id} onClick={() => setActiveTool(id)}>
            <Icon className="h-4 w-4" aria-hidden="true" /> {name}
          </Button>
        ))}
      </nav>

      <Card className="card-dashboard">
        <CardHeader className="flex flex-wrap items-center justify-between gap-2 px-4 pb-2">
          <CardTitle>{title}</CardTitle>
          {source && <Button size="sm" variant="outline" disabled={source.isFetching}
            onClick={() => void source.refetch()}>Refresh</Button>}
        </CardHeader>
        <CardBody className="space-y-4 px-4 pb-4">
          {optionTool && <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
            event.preventDefault();
            const ticker = underlyingInput.trim().toUpperCase();
            if (ticker === symbol && !expiry) void contracts.refetch();
            else {
              setExpiry('');
              setSymbol(ticker);
            }
          }}>
            <label className="flex flex-col gap-1 text-sm">Underlying symbol
              <Input value={underlyingInput} onChange={event => setUnderlyingInput(event.target.value)} required maxLength={60} />
            </label>
            <Button type="submit" disabled={!underlyingInput.trim() || contracts.isFetching}>Load options</Button>
          </form>}
          {panel[activeTool]}
        </CardBody>
      </Card>

      <nav aria-label="External resources" className="flex flex-wrap gap-4 text-sm">
        {EXTERNAL_RESOURCES.map(([name, url]) => (
          <a key={url} href={url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
            {name} <ExternalLink className="h-3 w-3" aria-hidden="true" />
          </a>
        ))}
      </nav>
    </div>
  );
}

export default Tools;
