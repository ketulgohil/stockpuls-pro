import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { sentinelQueries, type SentinelAlert } from '@/api/sentinel';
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

function AlertCard({ alert, expanded = false }: { alert: SentinelAlert; expanded?: boolean }) {
  const findings = alert.findings ?? [];
  const severity = alert.severity === 'CRITICAL' || alert.severity === 'HIGH' ? 'destructive' : 'info';
  return <FeedEntry
    instrument={alert.symbol}
    title={alert.title}
    metadata={<>
      <span>Recorded <SentinelTime value={alert.created_at} /></span>
      {alert.market_data_session && <span>Latest daily candle <time dateTime={alert.market_data_session}>{alert.market_data_session}</time></span>}
    </>}
    status={<><FeedStatus variant={severity}>{alert.severity}</FeedStatus>
      <span>{findings.length} findings</span></>}
    actions={<>
      {!expanded && <Button asChild variant="outline" size="sm">
        <Link to={`/sentinel?investigation=${encodeURIComponent(alert.id)}`}>View findings</Link>
      </Button>}
      <Button asChild variant="ghost" size="sm">
        <Link to={`/chart?symbol=${encodeURIComponent(alert.symbol)}`}>View chart</Link>
      </Button>
    </>}>
    {expanded && (findings.length > 0
      ? <ul className="divide-y divide-border border-t border-border">
        {findings.map((finding, index) => <li key={`${finding.desk}-${finding.headline}-${index}`} className="space-y-1 py-2 text-sm">
          <div className="flex gap-2">
            <FeedStatus>{finding.desk}</FeedStatus>
            <span className="text-muted-foreground">{finding.significance}</span>
          </div>
          <p>{finding.headline}</p>
        </li>)}
      </ul>
      : <p className="text-sm text-muted-foreground">No desk findings saved for this alert.</p>)}
  </FeedEntry>;
}

export function Sentinel() {
  const [params, setParams] = useSearchParams();
  const requestedAlert = params.get('investigation');
  const [activeTab, setActiveTab] = useState('alerts');
  const [symbolFilter, setSymbolFilter] = useState('');
  const tab = requestedAlert ? 'findings' : activeTab;
  const feed = useQuery(sentinelQueries.feed());
  const config = useQuery(sentinelQueries.config());
  const digests = useQuery({ ...sentinelQueries.digests(), enabled: tab === 'routines' });

  const alerts = feed.data?.alerts ?? [];
  const selected = requestedAlert ? alerts.find(alert => alert.id === requestedAlert) : alerts[0];
  const visibleAlerts = alerts.filter(alert => alert.symbol.toUpperCase().includes(symbolFilter.trim().toUpperCase()));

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
        <h1 className="flex items-center gap-2 text-2xl font-bold">
          <ShieldAlert className="h-6 w-6 text-info" aria-hidden="true" /> Sentinel AI Desk
        </h1>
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
        <TabList aria-label="Sentinel sections">
          <TabTrigger value="alerts">Alert feed</TabTrigger>
          <TabTrigger value="findings">Desk findings</TabTrigger>
          <TabTrigger value="routines">Routine digests</TabTrigger>
        </TabList>

        {tab !== 'routines' && feed.isError && <p role="status" className="text-sm text-warning">
          {alerts.length ? 'Refresh failed. Showing previously retrieved alerts.' : 'Sentinel alerts unavailable.'}
        </p>}
        {tab !== 'routines' && feed.isPending && <p role="status" className="text-sm text-muted-foreground">Loading alerts…</p>}
        {tab === 'alerts' && <section id="panel-alerts" role="tabpanel" aria-labelledby="tab-alerts" className="space-y-3">
          {alerts.length > 0 && <label className="flex max-w-xs flex-col gap-1 text-sm">
            Filter by stock
            <Input value={symbolFilter} onChange={event => setSymbolFilter(event.target.value)} />
          </label>}
          {feed.data && !visibleAlerts.length && <p className="text-sm text-muted-foreground">
            {alerts.length ? 'No alerts match that symbol.' : 'No Sentinel alerts recorded.'}
          </p>}
          {visibleAlerts.map(alert => <AlertCard key={alert.id} alert={alert} />)}
        </section>}

        {tab === 'findings' && <section id="panel-findings" role="tabpanel" aria-labelledby="tab-findings" className="space-y-3">
          {selected ? <AlertCard alert={selected} expanded /> : feed.data && <p className="text-sm text-muted-foreground">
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
