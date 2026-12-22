import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { Brain } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { formatQuotePrice } from '@/api/liveQuotes';
import type { SentinelFinding } from '@/api/sentinel';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { FeedEntry, FeedStatus, FeedTime } from '@/features/feeds/FeedEntry';
import '@/features/feeds/feeds.css';

interface ResearchReport {
  symbol: string;
  generated_at: string;
  reference_close: number;
  session_date: string;
  expected_session: string;
  findings: SentinelFinding[];
  review: { bull_case: string; bear_case: string } | null;
  model: string | null;
}

const DESKS: Record<string, string> = {
  ACTIVITY: 'Market activity', TECHNICAL: 'Technical analysis',
  NEWS: 'News sentiment', FUNDAMENTALS: 'Company fundamentals',
};

function errorMessage(error: Error) {
  if (error instanceof ApiError) {
    const detail = (error.details as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Could not generate research for this stock. Try again.';
}

export function AIAnalysis() {
  const [params] = useSearchParams();
  const [symbol, setSymbol] = useState(params.get('symbol') ?? '');
  const [invalid, setInvalid] = useState(false);
  const research = useMutation({
    mutationFn: (ticker: string) => api.post<ResearchReport>(
      `/sentinel/research/${encodeURIComponent(ticker)}`, undefined, { timeout: 60_000 }),
  });
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{
      stocks: Array<{ symbol: string; indicators: string[]; video_watch: boolean }>;
    }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
  });
  const quickPicks = (eligible.data?.stocks ?? []).slice(0, 8);
  const report = research.data;

  useEffect(() => {
    const initial = params.get('symbol')?.trim().toUpperCase().replace(/\.NS$/, '');
    if (initial && /^[A-Z0-9][A-Z0-9&-]{0,29}$/.test(initial)) {
      setSymbol(initial);
      research.mutate(initial);
    }
    // Run only when URL symbol changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.get('symbol')]);

  function submit(event: FormEvent) {
    event.preventDefault();
    const ticker = symbol.trim().toUpperCase().replace(/\.NS$/, '');
    const valid = /^[A-Z0-9][A-Z0-9&-]{0,29}$/.test(ticker);
    setInvalid(!valid);
    if (valid) research.mutate(ticker);
  }

  return (
    <div className="feed-workspace space-y-4">
      <h1 className="flex items-center gap-2 text-2xl font-bold">
        <Brain className="h-6 w-6 text-primary" aria-hidden="true" /> AI Analysis
      </h1>

      <Card className="card-dashboard">
        <CardBody className="space-y-3 p-4">
          <form className="flex flex-wrap items-end gap-3" onSubmit={submit}>
            <label className="flex flex-col gap-1 text-sm">
              NSE symbol
              <Input value={symbol} onChange={event => { setSymbol(event.target.value); setInvalid(false); }}
                required maxLength={33} placeholder="e.g. RELIANCE" />
            </label>
            <Button type="submit" disabled={research.isPending || !symbol.trim()}>
              {research.isPending ? 'Researching…' : 'Analyze stock'}
            </Button>
          </form>
          {quickPicks.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted-foreground mr-1">Quick analyze:</span>
              {quickPicks.map(item => (
                <button
                  key={item.symbol}
                  type="button"
                  disabled={research.isPending}
                  onClick={() => { setSymbol(item.symbol); setInvalid(false); research.mutate(item.symbol); }}
                  className="rounded-full bg-muted px-2.5 py-0.5 text-xs font-mono font-medium text-foreground hover:bg-primary/15 hover:text-primary transition-colors disabled:opacity-50"
                >
                  {item.video_watch ? '★ ' : ''}{item.symbol}
                </button>
              ))}
            </div>
          )}
          {invalid && <p role="alert" className="text-sm text-warning">Enter a valid NSE stock symbol.</p>}
          {!invalid && research.error instanceof ApiError && research.error.status === 401 ? (
            <p role="alert" className="text-sm text-warning">
              Connect your StockPulse API key in <Link className="underline" to="/paper-trading/auto-trade">Paper Trading → Auto Trade</Link>.
            </p>
          ) : !invalid && research.error && <p role="alert" className="text-sm text-warning">{errorMessage(research.error)}</p>}
        </CardBody>
      </Card>

      {report && <section className="space-y-4" aria-label="Research dossier">
        <FeedEntry instrument={report.symbol} title="Research dossier"
          metadata={<>
            <span>Generated <FeedTime value={report.generated_at} /></span>
            <span>Reference close {formatQuotePrice(report.reference_close)} · <time dateTime={report.session_date}>{report.session_date}</time></span>
          </>}
          actions={<Button asChild variant="outline" size="sm">
            <Link to={`/chart?symbol=${encodeURIComponent(report.symbol)}`}>View chart</Link>
          </Button>}
          status={report.session_date !== report.expected_session
            ? <FeedStatus variant="warning">Latest completed candle unavailable</FeedStatus> : undefined}>
          {report.session_date !== report.expected_session && <p className="text-sm text-muted-foreground">
            Expected the {report.expected_session} candle. Technical findings use the older reference session above.
          </p>}
        </FeedEntry>

        <Card className="card-dashboard">
          <CardHeader className="px-4 pb-2"><CardTitle>Desk findings</CardTitle></CardHeader>
          <CardBody className="px-4 pb-4">
            {report.findings.length ? <ul className="divide-y divide-border">
              {report.findings.map((finding, index) => <li key={`${finding.desk}-${index}`} className="space-y-1 py-2 text-sm">
                <FeedStatus>{DESKS[finding.desk] ?? finding.desk}</FeedStatus>
                <p>{finding.headline}</p>
              </li>)}
            </ul> : <p className="text-sm text-muted-foreground">No desk findings were returned for this stock.</p>}
          </CardBody>
        </Card>

        {report.review && report.model && <Card className="card-dashboard">
          <CardHeader className="px-4 pb-2"><CardTitle>AI summary</CardTitle></CardHeader>
          <CardBody className="space-y-3 px-4 pb-4 text-sm">
            <p className="text-muted-foreground">Generated from these findings by {report.model}.</p>
            {report.review.bull_case && <div><h3 className="font-semibold">Bull case</h3><p>{report.review.bull_case}</p></div>}
            {report.review.bear_case && <div><h3 className="font-semibold">Bear case</h3><p>{report.review.bear_case}</p></div>}
          </CardBody>
        </Card>}
        {!report.review && report.findings.length > 0 && <p role="status" className="text-sm text-muted-foreground">
          AI summary unavailable. Desk findings are shown above.
        </p>}
      </section>}
    </div>
  );
}

export default AIAnalysis;
