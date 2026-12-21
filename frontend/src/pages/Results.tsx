import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ExternalLink, FileSpreadsheet, RefreshCw } from 'lucide-react';
import { api } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Card, CardBody } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { FeedEntry, FeedStatus, FeedTime } from '@/features/feeds/FeedEntry';
import '@/features/feeds/feeds.css';

type NoticeKind = 'results_notice' | 'meeting_notice';

interface ResultNotice {
  symbol: string;
  company: string;
  exchange: string;
  subject: string;
  kind: NoticeKind;
  published_at: string | null;
  filing_url: string | null;
}

const FILTERS = [
  ['all', 'All notices'],
  ['results_notice', 'Results notices'],
  ['meeting_notice', 'Board meeting notices'],
] as const;

export function Results() {
  const [kind, setKind] = useState<NoticeKind | 'all'>('all');
  const [search, setSearch] = useState('');
  const feed = useQuery({
    queryKey: ['quarterly-results', 'notices'],
    queryFn: ({ signal }) => api.get<{ notices: ResultNotice[]; source: string }>('/results/notices', { signal }),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    retry: false,
  });

  const notices = feed.data?.notices ?? [];
  const term = search.trim().toLowerCase();
  const filtered = notices.filter(notice => (kind === 'all' || notice.kind === kind)
    && `${notice.symbol} ${notice.company} ${notice.subject}`.toLowerCase().includes(term));

  return (
    <div className="feed-workspace space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 text-2xl font-bold">
          <FileSpreadsheet className="h-6 w-6 text-primary" aria-hidden="true" /> Quarterly Results
        </h1>
        <Button variant="outline" size="sm" disabled={feed.isFetching} onClick={() => void feed.refetch()}>
          <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh notices
        </Button>
      </div>

      <Card className="card-dashboard">
        <CardBody className="space-y-3 p-4">
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1 text-sm">Search company or symbol
              <Input value={search} onChange={event => setSearch(event.target.value)} />
            </label>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Notice type">
              {FILTERS.map(([value, label]) => <Button key={value} variant={kind === value ? 'primary' : 'outline'}
                size="sm" aria-pressed={kind === value} onClick={() => setKind(value)}>
                {label}
              </Button>)}
            </div>
          </div>
          <p className="text-sm text-muted-foreground">
            Recent exchange notices. Open the filing for the reporting period, EPS, revenue, or the scheduled meeting date.
          </p>
          <p className="text-sm text-muted-foreground" role="status">
            {feed.isError ? (notices.length ? 'Refresh failed. Showing earlier notices.' : 'Exchange notices unavailable.')
              : feed.isPending ? 'Loading exchange notices…'
                : !notices.length ? 'No recent results or board meeting notices in the feed.'
                  : !filtered.length ? 'No notices match these filters.'
                    : `${filtered.length} of ${notices.length} recent notices · ${feed.data?.source}`}
          </p>
        </CardBody>
      </Card>

      <section className="space-y-3" aria-label="Recent exchange notices">
        {filtered.map(notice => <FeedEntry
          key={JSON.stringify([notice.exchange, notice.symbol, notice.kind, notice.published_at, notice.filing_url || notice.subject])}
          instrument={notice.symbol}
          title={notice.company}
          reason={notice.subject}
          metadata={<><span>{notice.exchange || 'Exchange'}</span><span>Published <FeedTime value={notice.published_at} /></span></>}
          status={<FeedStatus variant={notice.kind === 'meeting_notice' ? 'warning' : 'info'}>
            {notice.kind === 'meeting_notice' ? 'Board meeting notice' : 'Results notice'}
          </FeedStatus>}
          actions={notice.filing_url && <Button variant="outline" size="sm" asChild>
            <a href={notice.filing_url} target="_blank" rel="noreferrer">
              <ExternalLink className="h-4 w-4" aria-hidden="true" /> Open filing
            </a>
          </Button>}
        />)}
      </section>
    </div>
  );
}

export default Results;
