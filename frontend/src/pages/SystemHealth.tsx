import { useQuery } from '@tanstack/react-query';
import { RefreshCw, Server, Database, Activity, AlertTriangle } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { Badge, type BadgeProps } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { Spinner } from '@/components/ui/spinner';

interface ProviderMetric {
  provider: string;
  unit: string;
  provider_reported: number | null;
  app_estimated: number;
  source: string;
  stale: boolean;
  observed_at: string | null;
  error?: string | null;
  applicable?: boolean;
}

interface DeploymentInfo {
  hosting_provider?: string;
  database_provider?: string;
  redis_provider?: string;
  mode?: string;
  uses_local_db?: boolean;
  uses_local_redis?: boolean;
  is_self_hosted?: boolean;
}

interface LocalResources {
  overall_status?: string;
  observed_at?: string | null;
  stale?: boolean;
  temperature_c?: number | null;
  cpu?: { source?: string; utilization_pct?: number | null; cores?: number | null };
  memory?: {
    container?: { source?: string; used_bytes?: number | null; limit_bytes?: number | null; utilization_pct?: number | null } | null;
    host?: { source?: string; total_bytes?: number | null; available_bytes?: number | null; utilization_pct?: number | null } | null;
    utilization_pct?: number | null;
  };
  disk?: { path?: string; source?: string; total_bytes?: number | null; free_bytes?: number | null; utilization_pct?: number | null };
  postgres?: { source?: string; database_size_bytes?: number | null; active_connections?: number | null; max_connections?: number | null; utilization_pct?: number | null };
  redis?: { source?: string; connected?: boolean | null; used_memory_bytes?: number | null; maxmemory_bytes?: number | null; utilization_pct?: number | null; evicted_keys?: number | null; rejected_connections?: number | null };
  component_states?: Record<string, string>;
}

interface BudgetForecast {
  resource: string;
  unit: string;
  consumed: number;
  monthly_allowance: number;
  operating_target: number;
  remaining: number;
  utilization_ratio: number;
  daily_burn_rate: number;
  projected_month_end: number;
  projected_month_end_ratio: number;
  projected_exhaustion_date: string | null;
  days_until_exhaustion: number | null;
  measurement_source: string;
  target_utilization_ratio?: number;
  dynamic_daily_budget?: number;
  days_remaining?: number;
  billing_period_reset_at?: string | null;
  conservation_mode?: string;
  plan?: string;
}

interface ResourceStatusResponse {
  captured_at: string;
  deployment?: DeploymentInfo;
  local_resources?: LocalResources;
  providers: Record<string, ProviderMetric>;
  forecasts: Record<string, BudgetForecast | null>;
  policy: {
    states: Record<string, string>;
  };
  postgres: {
    queries_executed: number;
    estimated_result_bytes: number;
    failed_queries: number;
    duration_ms_avg: number;
    pools?: Record<string, { pool_size?: number; active_connections?: number; idle_connections?: number; overflow_connections?: number }>;
  };
  redis: {
    commands_total: number;
    lua_executions: number;
    command_failures: number;
    connection_failures: number;
    cache_hits: number;
    cache_misses: number;
    cache_fallbacks: number;
    commands_by_component: Record<string, number>;
    commands_by_type?: Record<string, number>;
    shared_sync_circuit_breaker: {
      open: boolean;
      failures: number;
      retry_in_seconds: number;
      last_error_class: string | null;
    };
  };
  inngest: {
    function_executions: number;
    step_executions: number;
    failed_runs: number;
    retries: number;
    queue_depth: number;
    enabled?: boolean;
    monthly_budget?: number;
    scheduler_owner?: Record<string, string>;
    workflow_enabled?: Record<string, boolean>;
    effective_owners?: Record<string, string>;
    enabled_workflows?: string[];
    workflows?: {
      succeeded: number;
      deferred: number;
      last_success_at: number | null;
      last_duration_ms: number;
    };
  };
  railway?: {
    plan?: string;
    available_credits_usd?: number | null;
    reported_spend_usd?: number | null;
  };
  paper_safety?: {
    execution_suspended?: boolean;
    requires_reconciliation?: boolean;
    last_successful_sync_at?: string | null;
    authoritative_loaded?: boolean;
    status?: string;
  };
  runtime: {
    deployment_version: string;
    startup_duration_ms: number | null;
    cpu_user_seconds: number;
    cpu_system_seconds: number;
    memory_rss_bytes: number | null;
    worker_status: string;
    worker_is_owner: boolean;
    event_loop_lag: {
      last_lag_ms: number;
      avg_lag_ms: number;
      max_lag_ms: number;
      samples: number;
    } | null;
  };
  observability_overhead: {
    record_calls: number;
    flush_count: number;
    last_flush_duration_ms: number;
  };
}

function policyBadgeVariant(state?: string): BadgeProps['variant'] {
  if (state === 'healthy') return 'success';
  if (state === 'conservation' || state === 'warning' || state === 'unknown') return 'warning';
  if (state === 'restricted' || state === 'critical' || state === 'unavailable') return 'destructive';
  return 'default';
}

function formatAmount(value: number, unit: string): string {
  if (unit === 'bytes') {
    if (value >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)} GB`;
    if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)} MB`;
    if (value >= 1_000) return `${(value / 1_000).toFixed(1)} KB`;
    return `${Math.round(value)} B`;
  }
  if (unit === 'usd') return `$${value.toFixed(2)}`;
  if (unit === 'cu_hours') return `${value.toFixed(1)} CU-h`;
  return Math.round(value).toLocaleString();
}

const PROVIDER_LABELS: Record<string, string> = {
  neon_transfer: 'Neon Transfer',
  neon_compute: 'Neon Compute',
  neon_storage: 'Neon Storage',
  upstash_redis: 'Upstash Redis',
  inngest: 'Inngest Executions',
  railway: 'Railway Credits',
};

export default function SystemHealth() {
  const query = useQuery<ResourceStatusResponse>({
    queryKey: ['system-health', 'resources-status'],
    queryFn: () => api.get<ResourceStatusResponse>('/resources/status'),
    staleTime: 30_000,
    refetchInterval: (q) =>
      q.state.error instanceof ApiError && (q.state.error.status === 401 || q.state.error.status === 403)
        ? false
        : 60_000,
  });

  if (query.isLoading) {
    return (
      <Card>
        <CardBody className="flex items-center justify-center gap-2 py-12" role="status">
          <Spinner size="md" />
          <span>Loading system health metrics…</span>
        </CardBody>
      </Card>
    );
  }

  if (query.isError) {
    const isAuth =
      query.error instanceof ApiError && (query.error.status === 401 || query.error.status === 403);
    return (
      <Card>
        <CardBody className="flex flex-col items-center gap-3 py-10 text-center">
          <AlertTriangle className="h-6 w-6 text-warning" />
          <p className="font-medium">
            {isAuth
              ? 'Operator API key required to view System Health & Resource Usage.'
              : 'System health metrics are currently unavailable.'}
          </p>
          {!isAuth && (
            <Button variant="outline" size="sm" onClick={() => query.refetch()}>
              Retry
            </Button>
          )}
        </CardBody>
      </Card>
    );
  }

  const data = query.data;
  if (!data) return null;

  const totalCacheLookups = data.redis.cache_hits + data.redis.cache_misses;
  const cacheHitRatio = totalCacheLookups > 0
    ? ((data.redis.cache_hits / totalCacheLookups) * 100).toFixed(1)
    : '0.0';

  return (
    <div className="space-y-6 p-4 md:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">System Health &amp; Resource Usage</h1>
          <p className="text-sm text-muted-foreground">
            Operator view • Version {data.runtime.deployment_version}
            {data.deployment?.mode ? ` • Mode: ${data.deployment.mode}` : ''} • Captured{' '}
            {new Date(data.captured_at).toLocaleTimeString()}
          </p>
          {data.deployment && (
            <div className="mt-1.5 flex flex-wrap gap-1.5 text-xs">
              <Badge variant="default" size="sm">Hosting: {data.deployment.hosting_provider ?? 'railway'}</Badge>
              <Badge variant="default" size="sm">DB: {data.deployment.database_provider ?? 'neon'}</Badge>
              <Badge variant="default" size="sm">Redis: {data.deployment.redis_provider ?? 'upstash'}</Badge>
            </div>
          )}
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => query.refetch()}
          disabled={query.isFetching}
          className="gap-2"
        >
          <RefreshCw className={`h-4 w-4 ${query.isFetching ? 'animate-spin' : ''}`} />
          Refresh
        </Button>
      </div>

      {(data.deployment?.is_self_hosted || data.deployment?.uses_local_db || data.deployment?.uses_local_redis) && data.local_resources && (
        <section aria-label="Local Infrastructure" className="grid gap-4 md:grid-cols-3">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2 font-medium">
              <span>Host &amp; Container</span>
              <Badge variant={policyBadgeVariant(data.local_resources.overall_status)} size="sm">
                {(data.local_resources.overall_status ?? 'unavailable').toUpperCase()}
              </Badge>
            </CardHeader>
            <CardBody className="space-y-1.5 text-sm">
              <div className="flex justify-between">
                <span className="text-muted-foreground">CPU</span>
                <span>{data.local_resources.cpu?.utilization_pct != null ? `${data.local_resources.cpu.utilization_pct.toFixed(1)}%` : 'Unavailable'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Container RAM</span>
                <span>{data.local_resources.memory?.container?.utilization_pct != null ? `${data.local_resources.memory.container.utilization_pct.toFixed(1)}%` : 'N/A'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Host RAM</span>
                <span>{data.local_resources.memory?.host?.utilization_pct != null ? `${data.local_resources.memory.host.utilization_pct.toFixed(1)}%` : 'Unavailable'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Disk</span>
                <span>{data.local_resources.disk?.utilization_pct != null ? `${data.local_resources.disk.utilization_pct.toFixed(1)}%` : 'Unavailable'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">CPU Temp</span>
                <span>{data.local_resources.temperature_c != null ? `${data.local_resources.temperature_c.toFixed(1)}°C` : 'Unavailable'}</span>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2 font-medium">
              <span>Local PostgreSQL</span>
              <Badge variant={policyBadgeVariant(data.local_resources.component_states?.pg_connections)} size="sm">
                {(data.local_resources.component_states?.pg_connections ?? 'unavailable').toUpperCase()}
              </Badge>
            </CardHeader>
            <CardBody className="space-y-1.5 text-sm">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Database Size</span>
                <span>{data.local_resources.postgres?.database_size_bytes != null ? formatAmount(data.local_resources.postgres.database_size_bytes, 'bytes') : 'Unavailable'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Connections</span>
                <span>
                  {data.local_resources.postgres?.active_connections != null && data.local_resources.postgres?.max_connections != null
                    ? `${data.local_resources.postgres.active_connections} / ${data.local_resources.postgres.max_connections}`
                    : 'Unavailable'}
                </span>
              </div>
              <div className="flex justify-between text-xs text-muted-foreground pt-1 border-t">
                <span>Freshness</span>
                <span>{data.local_resources.stale ? 'Stale' : 'Current'}</span>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2 font-medium">
              <span>Local Redis</span>
              <Badge variant={policyBadgeVariant(data.local_resources.component_states?.redis_memory)} size="sm">
                {(data.local_resources.component_states?.redis_memory ?? 'unavailable').toUpperCase()}
              </Badge>
            </CardHeader>
            <CardBody className="space-y-1.5 text-sm">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Memory Used</span>
                <span>{data.local_resources.redis?.used_memory_bytes != null ? formatAmount(data.local_resources.redis.used_memory_bytes, 'bytes') : 'Unavailable'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Maxmemory</span>
                <span>{data.local_resources.redis?.maxmemory_bytes != null ? formatAmount(data.local_resources.redis.maxmemory_bytes, 'bytes') : 'Unbounded'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Evictions / Rejected</span>
                <span>{data.local_resources.redis?.evicted_keys ?? 'N/A'} / {data.local_resources.redis?.rejected_connections ?? 'N/A'}</span>
              </div>
            </CardBody>
          </Card>
        </section>
      )}

      <section aria-label="Provider Quotas" className="grid gap-4 md:grid-cols-3">
        {(['neon_transfer', 'neon_compute', 'neon_storage', 'upstash_redis', 'inngest', 'railway'] as const).map((key) => {
          const metric = data.providers[key];
          const forecast = data.forecasts[key];
          const policyState = data.policy.states[key] ?? 'unknown';
          if (!metric || metric.applicable === false || metric.source === 'not_applicable' || policyState === 'not_applicable') return null;
          if (!forecast) {
            return (
              <Card key={key}>
                <CardHeader className="flex flex-row items-center justify-between pb-2">
                  <span className="font-medium">{PROVIDER_LABELS[key] ?? key}</span>
                  <Badge variant={policyBadgeVariant(policyState)} size="sm">
                    {policyState.toUpperCase()}
                  </Badge>
                </CardHeader>
                <CardBody className="space-y-1.5 text-sm">
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">Usage</span>
                    <span className="font-medium text-muted-foreground">Unknown</span>
                  </div>
                  <div className="flex justify-between text-xs text-muted-foreground pt-1 border-t">
                    <span>Source: {metric.source}</span>
                    <span>{metric.stale ? 'Stale' : 'Unavailable'}</span>
                  </div>
                </CardBody>
              </Card>
            );
          }
          const pct = (forecast.utilization_ratio * 100).toFixed(1);
          const resetLabel = forecast.billing_period_reset_at
            ? new Date(forecast.billing_period_reset_at).toLocaleDateString()
            : 'N/A';
          return (
            <Card key={key}>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <div>
                  <span className="font-medium">{PROVIDER_LABELS[key] ?? key}</span>
                  {forecast.plan && (
                    <span className="ml-2 text-xs text-muted-foreground uppercase">{forecast.plan}</span>
                  )}
                </div>
                <Badge variant={policyBadgeVariant(policyState)} size="sm">
                  {policyState.toUpperCase()}
                </Badge>
              </CardHeader>
              <CardBody className="space-y-1.5 text-sm">
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Consumed ({pct}%)</span>
                  <span className="font-medium">{formatAmount(forecast.consumed, forecast.unit)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Target / Hard Quota</span>
                  <span>
                    {formatAmount(forecast.operating_target, forecast.unit)} / {formatAmount(forecast.monthly_allowance, forecast.unit)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Remaining</span>
                  <span>{formatAmount(forecast.remaining, forecast.unit)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Daily Burn / Budget</span>
                  <span>
                    {formatAmount(forecast.daily_burn_rate, forecast.unit)} / {formatAmount(forecast.dynamic_daily_budget ?? 0, forecast.unit)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Projected / Exhaustion</span>
                  <span>
                    {formatAmount(forecast.projected_month_end, forecast.unit)} ({forecast.projected_exhaustion_date ?? 'Safe'})
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Billing Reset</span>
                  <span>{resetLabel}</span>
                </div>
                <div className="flex justify-between text-xs text-muted-foreground pt-1 border-t">
                  <span>Source: {metric.source}</span>
                  <span>{metric.stale ? 'Stale' : 'Current'} • {forecast.conservation_mode ?? 'normal'}</span>
                </div>
              </CardBody>
            </Card>
          );
        })}
      </section>

      <section aria-label="Operational Metrics" className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader className="flex flex-row items-center gap-2 pb-2 font-medium">
            <Database className="h-4 w-4 text-info" />
            PostgreSQL (App-Estimated)
          </CardHeader>
          <CardBody className="space-y-1.5 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Queries</span>
              <span>{data.postgres.queries_executed.toLocaleString()}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Est. Bytes</span>
              <span>{formatAmount(data.postgres.estimated_result_bytes, 'bytes')}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Failed Queries</span>
              <span>{data.postgres.failed_queries}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Avg Duration</span>
              <span>{data.postgres.duration_ms_avg.toFixed(2)} ms</span>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center gap-2 pb-2 font-medium">
            <Activity className="h-4 w-4 text-bullish" />
            Redis &amp; Cache Health
          </CardHeader>
          <CardBody className="space-y-1.5 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Commands / Lua</span>
              <span>
                {data.redis.commands_total} / {data.redis.lua_executions}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Cache Hit Ratio</span>
              <span>{cacheHitRatio}%</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Fallbacks / Failures</span>
              <span>
                {data.redis.cache_fallbacks} / {data.redis.command_failures}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Circuit Breaker</span>
              <Badge variant={data.redis.shared_sync_circuit_breaker.open ? 'destructive' : 'success'} size="sm">
                {data.redis.shared_sync_circuit_breaker.open ? 'OPEN' : 'CLOSED'}
              </Badge>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center gap-2 pb-2 font-medium">
            <Server className="h-4 w-4 text-warning" />
            Runtime &amp; Workers
          </CardHeader>
          <CardBody className="space-y-1.5 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Worker Status</span>
              <span>
                {data.runtime.worker_status} ({data.runtime.worker_is_owner ? 'owner' : 'standby'})
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Startup Duration</span>
              <span>
                {data.runtime.startup_duration_ms != null
                  ? `${data.runtime.startup_duration_ms.toFixed(0)} ms`
                  : 'N/A'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Event-Loop Lag (avg/max)</span>
              <span>
                {data.runtime.event_loop_lag
                  ? `${data.runtime.event_loop_lag.avg_lag_ms.toFixed(1)} / ${data.runtime.event_loop_lag.max_lag_ms.toFixed(1)} ms`
                  : 'N/A'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">RSS Memory</span>
              <span>
                {data.runtime.memory_rss_bytes != null
                  ? formatAmount(data.runtime.memory_rss_bytes, 'bytes')
                  : 'N/A'}
              </span>
            </div>
          </CardBody>
        </Card>
      </section>

      <section aria-label="Workflows and Safety" className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-2 font-medium">
            <span>Inngest Workflows</span>
            <Badge variant={data.inngest.enabled ? 'info' : 'default'} size="sm">
              {data.inngest.enabled ? 'ENABLED' : 'DISABLED'}
            </Badge>
          </CardHeader>
          <CardBody className="space-y-1.5 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Executions / Steps</span>
              <span>
                {data.inngest.function_executions} / {data.inngest.step_executions}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Deferred / Failed / Retried</span>
              <span>
                {data.inngest.workflows?.deferred ?? 0} / {data.inngest.failed_runs} / {data.inngest.retries}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Effective Owners (Inngest)</span>
              <span>
                {data.inngest.enabled_workflows?.length
                  ? data.inngest.enabled_workflows.join(', ')
                  : 'legacy'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Last Success</span>
              <span>
                {data.inngest.workflows?.last_success_at
                  ? new Date(data.inngest.workflows.last_success_at * 1000).toLocaleTimeString()
                  : 'Never'}
              </span>
            </div>
            {data.railway?.available_credits_usd != null && (
              <div className="flex justify-between pt-1 border-t">
                <span className="text-muted-foreground">Railway Credits</span>
                <span>${data.railway.available_credits_usd.toFixed(2)}</span>
              </div>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-2 font-medium">
            <span>Paper Execution Safety</span>
            <Badge
              variant={data.paper_safety?.execution_suspended ? 'destructive' : 'success'}
              size="sm"
            >
              {data.paper_safety?.execution_suspended ? 'SUSPENDED' : 'ACTIVE'}
            </Badge>
          </CardHeader>
          <CardBody className="space-y-1.5 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Reconciliation Required</span>
              <span>{data.paper_safety?.requires_reconciliation ? 'Yes' : 'No'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Last Auth Sync</span>
              <span>
                {data.paper_safety?.last_successful_sync_at
                  ? new Date(data.paper_safety.last_successful_sync_at).toLocaleTimeString()
                  : 'N/A'}
              </span>
            </div>
          </CardBody>
        </Card>
      </section>
    </div>
  );
}
