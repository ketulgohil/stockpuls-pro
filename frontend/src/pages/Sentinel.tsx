import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { sentinelQueries, type SentinelAlert } from '@/api/sentinel';
import { api } from '@/api/client';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { TabList, Tabs, TabTrigger } from '@/components/ui/tabs';
import { FeedEntry, FeedStatus, FeedTime } from '@/features/feeds/FeedEntry';
import { SentinelTime } from '@/features/feeds/SentinelTime';
import '@/features/feeds/feeds.css';

const ROUTINE_NAMES: Record<string, string> = {
  PRE_MARKET: 'Pre-market',
  MIDDAY_PULSE: 'Midday pulse',
  POST_MARKET_WRAP: 'Post-market wrap',
};

function AlertCard({
  alert,
  expanded = false,
  setupTags = [],
  videoWatch = false,
  labels = {},
}: {
  alert: SentinelAlert;
  expanded?: boolean;
  setupTags?: string[];
  videoWatch?: boolean;
  labels?: Record<string, string>;
}) {
  const findings = alert.findings ?? [];
  const severity = alert.severity === 'CRITICAL' || alert.severity === 'HIGH' ? 'destructive' : 'info';
  return <FeedEntry
    instrument={alert.symbol}
    title={alert.title}
    metadata={<>
      <span>Recorded <SentinelTime value={alert.created_at} /></span>
      {alert.market_data_session && <span>Latest daily candle <time dateTime={alert.market_data_session}>{alert.market_data_session}</time></span>}
    </>}
    status={<>
      <FeedStatus variant={severity}>{alert.severity}</FeedStatus>
      <span>{findings.length} findings</span>
      {videoWatch && <span className="rounded bg-primary/15 px-2 py-0.5 text-[11px] font-medium text-primary">Video</span>}
      {setupTags.filter(t => t !== 'video_watch').slice(0, 2).map(tag => (
        <span key={tag} className="rounded bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary">
          {labels[tag] ?? tag}
        </span>
      ))}
    </>}
    actions={<>
      {!expanded && <Button asChild variant="outline" size="sm">
        <Link to={`/sentinel?investigation=${encodeURIComponent(alert.id)}`}>View findings</Link>
      </Button>}
      <Button asChild variant="ghost" size="sm">
        <Link to={`/chart?symbol=${encodeURIComponent(alert.symbol)}`}>View chart</Link>
      </Button>
    </>}>
    {expanded && (
      <div className="space-y-2 border-t border-border pt-2">
        {alert.analysis && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <FeedStatus variant={alert.analysis.is_fallback ? 'warning' : 'info'}>
              {alert.analysis.is_fallback ? 'Fallback (rule-based)' : alert.analysis.source === 'model' ? 'AI (model)' : 'Heuristic'}
            </FeedStatus>
            {alert.analysis.freshness_summary && (
              <span>Freshness: <strong>{alert.analysis.freshness_summary}</strong></span>
            )}
            <span>Confidence: {alert.analysis.confidence_score ?? '—'} (heuristic, uncalibrated)</span>
            {alert.analysis.levels_mode === 'none' && (
              <span>Price levels: suppressed</span>
            )}
            {alert.analysis.unavailable_data && alert.analysis.unavailable_data.length > 0 && (
              <span>Unavailable: {alert.analysis.unavailable_data.join(', ')}</span>
            )}
          </div>
        )}
        {findings.length > 0
          ? <ul className="divide-y divide-border border-t border-border">
            {findings.map((finding, index) => <li key={`${finding.desk}-${finding.headline}-${index}`} className="space-y-1 py-2 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <FeedStatus>{finding.desk}</FeedStatus>
                <span className="text-muted-foreground">{finding.significance}</span>
                {finding.freshness && <span className="text-xs text-muted-foreground">· {finding.freshness}</span>}
                {finding.evidence_id && <code className="text-[11px] text-muted-foreground">[{finding.evidence_id}]</code>}
              </div>
              <p>{finding.headline}</p>
            </li>)}
          </ul>
          : <p className="text-sm text-muted-foreground">No desk findings saved for this alert.</p>}
      </div>
    )}
  </FeedEntry>;
}

export function Sentinel() {
  const [params, setParams] = useSearchParams();
  const requestedAlert = params.get('investigation');
  const [activeTab, setActiveTab] = useState('alerts');
  const [symbolFilter, setSymbolFilter] = useState('');
  const [severityFilter, setSeverityFilter] = useState<string>('ALL');
  const [visibleCount, setVisibleCount] = useState(20);
  const tab = requestedAlert ? 'findings' : activeTab;
  const feed = useQuery(sentinelQueries.feed());
  const config = useQuery(sentinelQueries.config());
  const digests = useQuery({ ...sentinelQueries.digests(), enabled: tab === 'routines' });
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{
      labels: Record<string, string>;
      stocks: Array<{ symbol: string; indicators: string[]; video_watch: boolean }>;
    }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
  const eligibleMap = new Map(
    (eligible.data?.stocks ?? []).map(item => [formatStockSymbol(item.symbol).toUpperCase(), item]),
  );
  const eligibleLabels = eligible.data?.labels ?? {};

  const alerts = feed.data?.alerts ?? [];
  const infoFor = (sym: string) => eligibleMap.get(formatStockSymbol(sym).toUpperCase());
  const highCriticalCount = alerts.filter(a => a.severity === 'CRITICAL' || a.severity === 'HIGH').length;
  const overlapCount = alerts.filter(a => (infoFor(a.symbol)?.indicators.length ?? 0) > 0).length;
  const videoCount = alerts.filter(a => infoFor(a.symbol)?.video_watch).length;
  const severityCounts: Record<string, number> = {};
  for (const a of alerts) {
    severityCounts[a.severity] = (severityCounts[a.severity] ?? 0) + 1;
  }

  const selected = requestedAlert ? alerts.find(alert => alert.id === requestedAlert) : alerts[0];
  const visibleAlerts = alerts.filter(alert => {
    if (!alert.symbol.toUpperCase().includes(symbolFilter.trim().toUpperCase())) return false;
    if (severityFilter === 'ELIGIBLE') return (infoFor(alert.symbol)?.indicators.length ?? 0) > 0;
    if (severityFilter === 'VIDEO') return Boolean(infoFor(alert.symbol)?.video_watch);
    if (severityFilter !== 'ALL' && alert.severity !== severityFilter) return false;
    return true;
  });

  function select(next: string) {
    setActiveTab(next);
    if (requestedAlert) {
      setParams(previous => {
        const updated = new URLSearchParams(previous);
        updated.delete('investigation');
        return updated;
      }, { replace: true });
    }
  }

  function refresh() {
    void config.refetch();
    if (tab === 'routines') void digests.refetch();
    else void feed.refetch();
  }

  return (
    <div className="feed-workspace space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="flex items-center gap-2 text-2xl font-bold">
            <ShieldAlert className="h-6 w-6 text-info" aria-hidden="true" /> Sentinel AI Desk
          </h1>
          {alerts.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="rounded-full bg-muted px-2.5 py-0.5 font-medium text-foreground">Total {alerts.length}</span>
              <span className="rounded-full bg-destructive/10 px-2.5 py-0.5 font-medium text-bearish">High/Crit {highCriticalCount}</span>
              <span className="rounded-full bg-primary/10 px-2.5 py-0.5 font-medium text-primary">Setups {overlapCount}</span>
              {videoCount > 0 && <span className="rounded-full bg-primary/15 px-2.5 py-0.5 font-medium text-primary">Video {videoCount}</span>}
            </div>
          )}
        </div>
        <Button variant="outline" size="sm" onClick={refresh}
          disabled={config.isFetching || (tab === 'routines' ? digests.isFetching : feed.isFetching)}>
          <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
        </Button>
      </div>
      <p role="status" className="text-sm text-muted-foreground">
        {config.isError ? 'Worker status unavailable.' : config.data
          ? `${config.data.is_running ? 'Sentinel worker running' : 'Sentinel worker stopped'} · ${config.data.tracked_symbols.length} tracked stocks`
          : 'Checking Sentinel worker status…'}
      </p>

      <Tabs value={tab} onValueChange={select} className="space-y-4">
        <TabList aria-label="Sentinel sections" className="flex-wrap">
          <TabTrigger value="alerts" className="min-h-[44px] sm:min-h-0">Alert feed</TabTrigger>
          <TabTrigger value="findings" className="min-h-[44px] sm:min-h-0">Desk findings</TabTrigger>
          <TabTrigger value="routines" className="min-h-[44px] sm:min-h-0">Routine digests</TabTrigger>
        </TabList>

        {tab !== 'routines' && feed.isError && <p role="status" className="text-sm text-warning">
          {alerts.length ? 'Refresh failed. Showing previously retrieved alerts.' : 'Sentinel alerts unavailable.'}
        </p>}
        {tab !== 'routines' && feed.isPending && <p role="status" className="text-sm text-muted-foreground">Loading alerts…</p>}
        {tab === 'alerts' && <section id="panel-alerts" role="tabpanel" aria-labelledby="tab-alerts" className="space-y-3">
          {alerts.length > 0 && (
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div className="flex flex-wrap gap-1.5">
                {[
                  { key: 'ALL', label: `All (${alerts.length})` },
                  ...['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
                    .filter(s => (severityCounts[s] ?? 0) > 0)
                    .map(s => ({ key: s, label: `${s} (${severityCounts[s]})` })),
                  { key: 'ELIGIBLE', label: `With Setups (${overlapCount})` },
                  ...(videoCount > 0 ? [{ key: 'VIDEO', label: `Video Watchlist (${videoCount})` }] : []),
                ].map(chip => (
                  <button
                    key={chip.key}
                    type="button"
                    onClick={() => { setSeverityFilter(chip.key); setVisibleCount(20); }}
                    className={`min-h-[36px] sm:min-h-0 rounded-full px-3 py-1.5 sm:py-1 text-xs font-medium transition-colors ${
                      severityFilter === chip.key
                        ? 'bg-primary text-primary-foreground'
                        : 'bg-muted text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    {chip.label}
                  </button>
                ))}
              </div>
              <div className="flex items-end gap-2">
                <label className="flex flex-col gap-1 text-xs text-muted-foreground">
                  Filter by stock
                  <Input value={symbolFilter} placeholder="e.g. RELIANCE" onChange={event => setSymbolFilter(event.target.value)} className="h-8 w-44 text-xs" />
                </label>
                {(symbolFilter || severityFilter !== 'ALL') && (
                  <Button size="sm" variant="ghost" onClick={() => { setSymbolFilter(''); setSeverityFilter('ALL'); }}>Clear</Button>
                )}
              </div>
            </div>
          )}
          {feed.data && !visibleAlerts.length && <p className="text-sm text-muted-foreground">
            {alerts.length ? 'No alerts match the selected filters.' : 'No Sentinel alerts recorded.'}
          </p>}
          {visibleAlerts.slice(0, visibleCount).map(alert => {
            const info = infoFor(alert.symbol);
            return (
              <AlertCard
                key={alert.id}
                alert={alert}
                setupTags={info?.indicators ?? []}
                videoWatch={Boolean(info?.video_watch)}
                labels={eligibleLabels}
              />
            );
          })}
          {visibleAlerts.length > visibleCount && (
            <div className="flex justify-center pt-2">
              <Button
                variant="outline"
                size="sm"
                className="min-h-[44px] sm:min-h-0"
                onClick={() => setVisibleCount(count => count + 20)}
              >
                Show more ({visibleAlerts.length - visibleCount} remaining)
              </Button>
            </div>
          )}
        </section>}

        {tab === 'findings' && <section id="panel-findings" role="tabpanel" aria-labelledby="tab-findings" className="space-y-3">
          {selected ? (() => {
            const info = infoFor(selected.symbol);
            return (
              <AlertCard
                alert={selected}
                expanded
                setupTags={info?.indicators ?? []}
                videoWatch={Boolean(info?.video_watch)}
                labels={eligibleLabels}
              />
            );
          })() : feed.data && <p className="text-sm text-muted-foreground">
            {requestedAlert ? 'This alert is no longer in the saved feed.' : 'No desk findings available.'}
          </p>}
          {requestedAlert && <Button variant="outline" size="sm" onClick={() => select('alerts')}>Back to alert feed</Button>}
        </section>}

        {tab === 'routines' && <section id="panel-routines" role="tabpanel" aria-labelledby="tab-routines" className="space-y-3">
          {config.data?.routine_schedule && <Card>
            <CardHeader className="px-4 pb-2"><CardTitle>Configured schedule</CardTitle></CardHeader>
            <CardBody className="px-4 pb-4">
              <dl className="grid gap-2 text-sm sm:grid-cols-3">
                {Object.entries(config.data.routine_schedule).map(([routine, time]) =>
                  <div key={routine}><dt>{ROUTINE_NAMES[routine] ?? routine}</dt>
                    <dd className="text-muted-foreground">{time} IST · NSE trading days</dd></div>)}
              </dl>
            </CardBody>
          </Card>}
          {digests.isError && <p role="status" className="text-sm text-warning">
            {digests.data?.digests.length ? 'Refresh failed. Showing previously retrieved digests.' : 'Routine digests unavailable.'}
          </p>}
          {digests.isPending && <p role="status" className="text-sm text-muted-foreground">Loading routine digests…</p>}
          {digests.data && !digests.data.digests.length && <p className="text-sm text-muted-foreground">No sourced routine digests recorded yet.</p>}
          {digests.data?.digests.map(digest => <FeedEntry key={digest.id} title={digest.title} reason={digest.summary}
            metadata={<><span>{digest.source} quotes <FeedTime value={digest.data_as_of} /></span>
              <span>Digest created <FeedTime value={digest.timestamp} /></span></>}>
            <ul className="space-y-1 border-t border-border pt-2 text-sm">
              {digest.macro_cues.map((cue, index) => <li key={index}>{cue}</li>)}
            </ul>
          </FeedEntry>)}
        </section>}
      </Tabs>
    </div>
  );
}

export default Sentinel;
