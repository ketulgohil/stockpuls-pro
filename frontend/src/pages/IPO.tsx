import { useId, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowUpRight, CalendarDays, ChevronDown, Clock3, RefreshCw, Search } from 'lucide-react';
import { Badge, type BadgeProps } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/components/ui/cn';
import { formatStockSymbol } from '@/lib/stockSymbol';
import '@/features/research/ipo.css';

type IPOStatus = 'open' | 'upcoming' | 'closed' | 'listed';
type StatusFilter = 'all' | 'closing' | IPOStatus;
type Segment = 'all' | 'mainboard' | 'sme';
type Sort = 'priority' | 'company' | 'subscription';

interface FeedIssue {
  name: string;
  symbol?: string;
  price_band?: string;
  lot_size?: number;
  min_investment?: number | null;
  face_value?: number | null;
  issue_size?: number | null;
  date?: string;
  est_listing?: string;
  status?: string;
  type?: string;
  gmp?: string | number;
  gmp_pct?: string;
  est_profit_per_lot?: number | null;
  subscription?: {
    total?: number;
    qib?: number;
    nii?: number;
    bnii?: number;
    snii?: number;
    rii?: number;
    employee?: number;
  } | null;
  registrar?: string;
  issue_size_text?: string;
  last_updated?: number | string;
  assessment?: {
    verdict: 'APPLY' | 'WATCH' | 'AVOID' | 'PENDING';
    score: number | null;
    max_score?: number;
    phase?: string;
    confidence?: 'high' | 'medium' | 'low';
    issue_structure: string;
    fresh_pct?: number | null;
    ofs_pct?: number | null;
    issue_size_cr: number | null;
    reasons: string[];
  };
  research_links?: Array<{ label: string; url: string }>;
}

const VERDICT_BADGE: Record<'APPLY' | 'WATCH' | 'AVOID' | 'PENDING', { label: string; variant: BadgeProps['variant'] }> = {
  APPLY: { label: 'Apply', variant: 'success' },
  WATCH: { label: 'Watch', variant: 'warning' },
  AVOID: { label: 'Avoid', variant: 'destructive' },
  PENDING: { label: 'Pending', variant: 'default' },
};

const PHASE_LABEL: Record<string, string> = {
  upcoming: 'Upcoming',
  open_early: 'Early bidding (Day 1–2)',
  closing_early: 'Closing day (morning)',
  closing_final: 'Closing day (late session)',
  closed: 'Closed (final)',
  open: 'Open',
};

function formatStructureSplit(assessment: NonNullable<FeedIssue['assessment']>) {
  if (assessment.issue_structure === 'Fresh + OFS' && assessment.fresh_pct != null && assessment.ofs_pct != null) {
    return `${assessment.fresh_pct}% Fresh · ${assessment.ofs_pct}% OFS`;
  }
  if (assessment.issue_structure === 'Fresh Issue') return '100% Fresh';
  if (assessment.issue_structure === 'Offer for Sale') return '100% OFS';
  return assessment.issue_structure !== 'Unknown' ? assessment.issue_structure : '';
}

const STATUS: Record<IPOStatus, { label: string; variant: BadgeProps['variant']; priority: number }> = {
  open: { label: 'Open', variant: 'success', priority: 0 },
  upcoming: { label: 'Upcoming', variant: 'info', priority: 1 },
  closed: { label: 'Closed', variant: 'default', priority: 2 },
  listed: { label: 'Listed', variant: 'default', priority: 3 },
};
const FILTERS: { value: StatusFilter; label: string }[] = [
  { value: 'all', label: 'All issues' },
  { value: 'open', label: 'Open' },
  { value: 'closing', label: 'Closing today' },
  { value: 'upcoming', label: 'Upcoming' },
  { value: 'closed', label: 'Closed' },
  { value: 'listed', label: 'Listed' },
];
const LINKS = [
  ['NSE IPOs', 'https://www.nseindia.com/market-data/initial-public-offers'],
  ['BSE IPOs', 'https://www.bseindia.com/markets/MarketInfo/IPO.aspx'],
  ['SEBI registrar scorecard', 'https://www.sebi.gov.in/sebiweb/other/OtherAction.do?doRecognised=yes'],
  ['Chittorgarh', 'https://www.chittorgarh.com/ipo/'],
];
const exchangeDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata' });
const issueDate = new Intl.DateTimeFormat('en-IN', { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'UTC' });
const sourceTime = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' });
const money = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
const display = (value?: string) => value && !['-', 'TBA'].includes(value.trim()) ? value.trim() : '—';

function parseIssueDate(value: string, year: string) {
  if (!value || display(value) === '—') return NaN;
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return Date.parse(value);
  const dated = /\b\d{4}\b/.test(value) ? value : `${value} ${year}`;
  return Date.parse(`${dated} UTC`);
}

function updateTimestamp(value?: FeedIssue['last_updated']) {
  const timestamp = typeof value === 'number' ? value : Date.parse(value ?? '');
  return Number.isFinite(timestamp) && Math.abs(timestamp) <= 8.64e15 ? timestamp : 0;
}

function normalizeIssue(raw: FeedIssue, today: string) {
  const state = raw.status?.toLowerCase() ?? '';
  const status: IPOStatus = /listed|listing complete/.test(state) ? 'listed'
    : /closed|close|allotment/.test(state) ? 'closed'
    : /\bopen\b/.test(state) ? 'open' : 'upcoming';
  const segment = /\bsme\b/i.test(raw.type ?? '') ? 'sme' : 'mainboard';
  const [opens = '', closes = ''] = (raw.date ?? '').split(/\s+[-–—]\s+/).map(value => value.trim());
  const openTime = parseIssueDate(opens, today.slice(0, 4));
  const closeTime = parseIssueDate(closes, today.slice(0, 4));
  const dateText = (value: string, time: number) => Number.isFinite(time) ? issueDate.format(time) : display(value);
  const subscription = raw.subscription?.total;
  const gmp = typeof raw.gmp === 'string' ? Number.parseFloat(raw.gmp.replace(/[^+\d.-]/g, '')) : raw.gmp;
  return {
    ...raw, status, segment, openTime, closeTime,
    sourceUpdatedAt: updateTimestamp(raw.last_updated),
    openDate: dateText(opens, openTime),
    closeDate: dateText(closes, closeTime),
    subscriptionBreakdown: raw.subscription,
    window: closes ? `${dateText(opens, openTime)} - ${dateText(closes, closeTime)}` : dateText(opens, openTime),
    closing: status === 'open' && closeTime === Date.parse(today),
    gmp: typeof gmp === 'number' && Number.isFinite(gmp) ? gmp : undefined,
    subscription: typeof subscription === 'number' && Number.isFinite(subscription) ? subscription : undefined,
  };
}

type Issue = ReturnType<typeof normalizeIssue>;

function compareIssues(a: Issue, b: Issue, sort: Sort) {
  if (sort === 'company') return a.name.localeCompare(b.name);
  if (sort === 'subscription' && a.subscription !== b.subscription) {
    return (b.subscription ?? -Infinity) - (a.subscription ?? -Infinity);
  }
  const priority = Number(b.closing) - Number(a.closing) || STATUS[a.status].priority - STATUS[b.status].priority;
  if (priority) return priority;
  const active = a.status === 'open' || a.status === 'upcoming';
  const first = a.status === 'open' ? a.closeTime : a.openTime;
  const second = b.status === 'open' ? b.closeTime : b.openTime;
  return Number(!Number.isFinite(first)) - Number(!Number.isFinite(second))
    || (active ? first - second : second - first)
    || a.name.localeCompare(b.name);
}

function IssueRow({ issue }: { issue: Issue }) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();
  const status = STATUS[issue.status];
  const assessment = issue.assessment;
  const maxScore = assessment?.max_score ?? 90;
  const structureLabel = assessment ? formatStructureSplit(assessment) : '';
  const isFinalSession = assessment?.phase === 'closing_final' || assessment?.phase === 'closed' || issue.status === 'closed';
  const details = [
    ['Symbol', display(issue.symbol)],
    ['Verdict score', assessment ? (assessment.score != null ? `${assessment.verdict} (${assessment.score}/${maxScore})` : assessment.verdict) : '—'],
    ['Score confidence', assessment?.confidence ? assessment.confidence[0].toUpperCase() + assessment.confidence.slice(1) : '—'],
    ['Bidding phase', assessment?.phase ? (PHASE_LABEL[assessment.phase] ?? assessment.phase) : '—'],
    ['Est. profit / lot', issue.est_profit_per_lot != null ? `${issue.est_profit_per_lot >= 0 ? '+' : '-'}₹${money.format(Math.abs(issue.est_profit_per_lot))}` : '—'],
    ['Issue structure', structureLabel || '—'],
    ['Est. issue size', assessment?.issue_size_cr != null ? `₹${money.format(assessment.issue_size_cr)} Cr` : '—'],
    ['Opens', issue.openDate],
    ['Closes', issue.closeDate],
    ['Face value', issue.face_value == null ? '—' : `₹${money.format(issue.face_value)} per share`],
    ['Issue size', issue.issue_size_text || '—'],
    ['Shares offered', issue.issue_size && issue.issue_size > 0 ? money.format(issue.issue_size) : '—'],
    ['Registrar', display(issue.registrar)],
    ['Source updated', issue.sourceUpdatedAt ? `${sourceTime.format(issue.sourceUpdatedAt)} IST` : '—'],
  ];
  for (const [label, value] of [
    ['Qualified institutional subscription', issue.subscriptionBreakdown?.qib],
    ['Non-institutional subscription', issue.subscriptionBreakdown?.nii],
    ['Big NII (>₹10L) subscription', issue.subscriptionBreakdown?.bnii],
    ['Small NII (₹2–10L) subscription', issue.subscriptionBreakdown?.snii],
    ['Retail subscription', issue.subscriptionBreakdown?.rii],
    ['Employee subscription', issue.subscriptionBreakdown?.employee],
  ] as const) {
    if (typeof value === 'number' && Number.isFinite(value)) details.push([label, `${money.format(value)}x`]);
  }
  const sub = issue.subscriptionBreakdown;
  const hasBreakdown = sub && [sub.qib, sub.nii, sub.rii].some(value => typeof value === 'number' && Number.isFinite(value));
  const phaseHint = assessment?.verdict === 'WATCH'
    ? (assessment.phase === 'closing_early' ? 'Re-check after 2 PM' : assessment.phase === 'open_early' ? 'Early bids' : '')
    : '';
  const gmpTone = issue.gmp === undefined || issue.gmp === 0 ? undefined : issue.gmp > 0 ? 'text-bullish' : 'text-bearish';
  return (
    <>
    <tr role="row" className={issue.closing ? 'ipo-row-closing' : undefined}>
      <th scope="row" role="rowheader" className="ipo-company">
        <button type="button" className="ipo-disclosure" aria-controls={detailsId} aria-expanded={expanded}
          aria-label={`${expanded ? 'Hide' : 'Show'} details for ${issue.name}`} onClick={() => setExpanded(value => !value)}>
          <ChevronDown size={15} aria-hidden="true" />
          <span className="ipo-value">{issue.name}</span>
        </button>
        <span className="ipo-note">{[issue.symbol && formatStockSymbol(issue.symbol), issue.segment === 'sme' ? 'SME' : 'Mainboard'].filter(Boolean).join(' · ')}</span>
        {display(issue.registrar) !== '—' && <span className="ipo-note">{issue.registrar}</span>}
      </th>
      <td role="cell" className="ipo-status">
        <Badge variant={status.variant} size="sm" dot>{status.label}</Badge>
        {issue.closing && <span className="ipo-note ipo-deadline"><Clock3 size={12} aria-hidden="true" />Closing Today</span>}
      </td>
      <td role="cell">
        <span className="ipo-mobile-label">Application window</span>
        <span className="ipo-value">{issue.window}</span>
      </td>
      <td role="cell">
        <span className="ipo-mobile-label">Price band</span>
        <span className="ipo-value">{display(issue.price_band)}</span>
      </td>
      <td role="cell">
        <span className="ipo-mobile-label">Lot / min. investment</span>
        <span className="ipo-value">{issue.lot_size ? `${money.format(issue.lot_size)} shares` : '—'}</span>
        {issue.min_investment != null && <span className="ipo-note">₹{money.format(issue.min_investment)}</span>}
      </td>
      <td role="cell">
        <span className="ipo-mobile-label">Issue size</span>
        <span className="ipo-value">{assessment?.issue_size_cr != null ? `₹${money.format(assessment.issue_size_cr)} Cr` : '—'}</span>
        {issue.issue_size != null && issue.issue_size > 0 && <span className="ipo-note">{money.format(issue.issue_size)} shares</span>}
      </td>
      <td role="cell">
        <span className="ipo-mobile-label">GMP / est. listing</span>
        <span className={cn('ipo-value', gmpTone)}>
          {issue.gmp === undefined ? '—' : `${issue.gmp > 0 ? '+' : issue.gmp < 0 ? '-' : ''}₹${money.format(Math.abs(issue.gmp))}`}
        </span>
        {display(issue.gmp_pct) !== '—' && <span className="ipo-note">{issue.gmp_pct}</span>}
        {display(issue.est_listing) !== '—' && <span className="ipo-note"><span>Est. </span><span>{issue.est_listing}</span></span>}
        {issue.est_profit_per_lot != null && (
          <span className={cn('ipo-note', issue.est_profit_per_lot >= 0 ? 'text-bullish' : 'text-bearish')}>
            {issue.est_profit_per_lot >= 0 ? '+' : '-'}₹{money.format(Math.abs(issue.est_profit_per_lot))}/lot
          </span>
        )}
      </td>
      <td role="cell">
        <span className="ipo-mobile-label">Subscription</span>
        <span className="ipo-value">{issue.subscription === undefined ? '—' : `${issue.subscription.toFixed(1)}x`}</span>
        {hasBreakdown && (
          <span className="ipo-note">
            {typeof sub.qib === 'number' && Number.isFinite(sub.qib) && (
              <span className={sub.qib < 1 && isFinalSession ? 'text-bearish font-medium' : undefined}>
                QIB {sub.qib.toFixed(1)}x
              </span>
            )}
            {typeof sub.nii === 'number' && Number.isFinite(sub.nii) && (
              <span>{typeof sub.qib === 'number' && Number.isFinite(sub.qib) ? ' · ' : ''}NII {sub.nii.toFixed(1)}x</span>
            )}
            {typeof sub.rii === 'number' && Number.isFinite(sub.rii) && (
              <span>{(typeof sub.qib === 'number' && Number.isFinite(sub.qib)) || (typeof sub.nii === 'number' && Number.isFinite(sub.nii)) ? ' · ' : ''}RII {sub.rii.toFixed(1)}x</span>
            )}
          </span>
        )}
      </td>
      <td role="cell">
        <span className="ipo-mobile-label">Verdict (no GMP)</span>
        {assessment ? (
          <div className="flex flex-col items-start gap-0.5">
            <Badge variant={VERDICT_BADGE[assessment.verdict].variant} size="sm" dot>
              {assessment.score != null
                ? `${VERDICT_BADGE[assessment.verdict].label} · ${assessment.score}`
                : VERDICT_BADGE[assessment.verdict].label}
            </Badge>
            {structureLabel && <span className="ipo-note">{structureLabel}</span>}
            {phaseHint && <span className="ipo-note">{phaseHint}</span>}
          </div>
        ) : '—'}
      </td>
    </tr>
    <tr id={detailsId} className="ipo-details-row" role="row" hidden={!expanded}>
      <td role="cell" colSpan={9}>
        {expanded && (
          <div className="space-y-3">
            {assessment?.reasons && assessment.reasons.length > 0 && (
              <div className="rounded-md border border-border bg-muted/30 p-3 text-xs">
                <p className="font-semibold mb-1">
                  {assessment.score != null
                    ? `Why ${VERDICT_BADGE[assessment.verdict].label}? (${assessment.score}/${maxScore} · Demand & structure score)`
                    : `Why ${VERDICT_BADGE[assessment.verdict].label}? (Demand & structure score)`}
                </p>
                <ul className="list-disc pl-4 space-y-0.5 text-muted-foreground">
                  {assessment.reasons.map((reason, idx) => <li key={idx}>{reason}</li>)}
                </ul>
              </div>
            )}
            <dl className="ipo-details-grid" aria-label={`Issue details for ${issue.name}`}>
              {details.map(([label, value]) => <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>)}
            </dl>
            {issue.research_links && issue.research_links.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2 text-xs">
                <span className="text-muted-foreground font-medium">Broker reviews &amp; RHP:</span>
                {issue.research_links.map(link => (
                  <a
                    key={link.label}
                    href={link.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 rounded border border-border bg-background px-2.5 py-1 font-medium text-foreground hover:border-primary hover:text-primary transition-colors"
                  >
                    {link.label} <ArrowUpRight size={12} aria-hidden="true" />
                  </a>
                ))}
              </div>
            )}
          </div>
        )}
      </td>
    </tr>
    </>
  );
}

export function IPO() {
  const [status, setStatus] = useState<StatusFilter>('all');
  const [segment, setSegment] = useState<Segment>('all');
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState<Sort>('priority');
  const feed = useQuery({
    queryKey: ['ipo-tracker', 'downstox'],
    queryFn: async ({ signal }) => {
      const response = await fetch('/api/more/ipo', { signal });
      if (!response.ok) throw new Error('Could not load IPO data');
      const data: { ipos: FeedIssue[] } = await response.json();
      if (!Array.isArray(data.ipos)) throw new Error('IPO feed returned an invalid response');
      return data.ipos;
    },
    staleTime: 60_000,
    retry: false,
  });
  const today = exchangeDay.format(Date.now());
  const issues = (feed.data ?? []).map((issue, index) => ({
    ...normalizeIssue(issue, today),
    key: `${issue.name}-${issue.symbol}-${issue.date}-${index}`,
  }));
  const latest = issues.reduce((timestamp, issue) => Math.max(timestamp, issue.sourceUpdatedAt), 0);
  const counts = { all: issues.length, closing: 0, upcoming: 0, open: 0, closed: 0, listed: 0 };
  for (const issue of issues) {
    counts[issue.status]++;
    if (issue.closing) counts.closing++;
  }
  const term = search.trim().toLowerCase();
  const filtered = issues.filter(issue =>
    (status === 'all' || (status === 'closing' ? issue.closing : issue.status === status)) &&
    (segment === 'all' || issue.segment === segment) &&
    (!term || [issue.name, issue.symbol, issue.issue_size_text].some(value => value?.toLowerCase().includes(term)))
  ).sort((a, b) => compareIssues(a, b, sort));
  const reset = () => {
    setStatus('all');
    setSegment('all');
    setSearch('');
    setSort('priority');
  };

  return (
    <div className="ipo-workspace">
      <header className="ipo-header">
        <div className="ipo-header-title">
          <span className="ipo-header-icon"><CalendarDays size={21} aria-hidden="true" /></span>
          <div>
            <h1>IPO Tracker</h1>
            <p>Application windows, issue terms, and subscription figures</p>
          </div>
        </div>
        <div className="ipo-header-actions">
          <p role="status">{feed.isError ? 'Feed unavailable' : latest ? `Downstox · ${sourceTime.format(latest)} IST` : 'Downstox feed'}</p>
          <Button size="sm" variant="outline" disabled={feed.isFetching} onClick={() => void feed.refetch()}>
            <RefreshCw size={14} aria-hidden="true" className={feed.isFetching ? 'motion-safe:animate-spin' : undefined} />
            Refresh
          </Button>
        </div>
      </header>

      <section className="ipo-panel" aria-label="IPO issues">
        <div className="ipo-status-filters" role="group" aria-label="Filter by issue status">
          {FILTERS.map(filter => <button type="button" key={filter.value} aria-pressed={status === filter.value}
            className="ipo-filter" onClick={() => setStatus(filter.value)}>
            {filter.label}
            {feed.data && <span className={cn('ipo-count', filter.value === 'closing' && counts.closing > 0 && 'ipo-count-deadline')}>{counts[filter.value]}</span>}
          </button>)}
        </div>
        <div className="ipo-toolbar">
          <div className="ipo-search">
            <Search size={16} aria-hidden="true" />
            <Input type="search" aria-label="Search IPOs by company or symbol" placeholder="Search company or symbol"
              value={search} onChange={event => setSearch(event.target.value)} />
          </div>
          <div className="ipo-selects">
            <select aria-label="Market segment" value={segment} onChange={event => setSegment(event.target.value as Segment)}>
              <option value="all">All segments</option>
              <option value="mainboard">Mainboard</option>
              <option value="sme">SME</option>
            </select>
            <select aria-label="Sort issues" value={sort} onChange={event => setSort(event.target.value as Sort)}>
              <option value="priority">Deadline priority</option>
              <option value="company">Company name</option>
              <option value="subscription">Most subscribed</option>
            </select>
          </div>
        </div>

        {feed.isError && feed.data && <p className="ipo-feed-warning" role="status">Could not refresh. Showing the last loaded issues.</p>}
        {feed.isPending ? <p className="ipo-empty" role="status">Loading IPO data…</p>
          : feed.isError && !feed.data ? <p className="ipo-empty" role="alert">Could not load IPO data. Use Refresh to try again.</p>
          : !issues.length ? <p className="ipo-empty" role="status">The feed has no IPO issues right now.</p>
          : !filtered.length ? <div className="ipo-empty">
            <p role="status">No IPOs match these filters.</p>
            <Button size="sm" variant="outline" onClick={reset}>Clear filters</Button>
          </div> : (
            <div className="ipo-table-region" role="region" aria-label="IPO comparison" tabIndex={0}>
              <table className="ipo-table" role="table" aria-label="IPO issues">
                <thead role="rowgroup"><tr role="row">
                  {['Company', 'Status', 'Application window', 'Price band', 'Lot / min. investment', 'Issue size', 'GMP / est. listing', 'Subscription', 'Verdict'].map(label =>
                    <th key={label} scope="col" role="columnheader">{label}</th>)}
                </tr></thead>
                <tbody role="rowgroup">{filtered.map(issue =>
                  <IssueRow key={issue.key} issue={issue} />)}</tbody>
              </table>
            </div>
          )}
        {feed.data && <footer className="ipo-panel-footer">
          <span role="status">Showing {filtered.length} of {issues.length} issues</span>
          <span>Verdict scores demand (QIB/NII/RII, closing-day aware) &amp; issue structure (Fresh/OFS, segment, size) out of 90 — excludes RHP valuation, financials &amp; unofficial GMP. Not SEBI-registered advice.</span>
        </footer>}
      </section>

      <nav className="ipo-links" aria-label="IPO reference links">
        {LINKS.map(([label, href]) => <a href={href} key={href} target="_blank" rel="noopener noreferrer">
          {label}<ArrowUpRight size={13} aria-hidden="true" />
        </a>)}
      </nav>
    </div>
  );
}

export default IPO;
