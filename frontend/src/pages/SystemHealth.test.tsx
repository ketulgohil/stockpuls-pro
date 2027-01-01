import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import SystemHealth from './SystemHealth';

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>();
  return {
    ...actual,
    api: {
      ...actual.api,
      get: vi.fn(),
    },
  };
});

import { api, ApiError } from '@/api/client';

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SystemHealth />
    </QueryClientProvider>
  );
}

describe('SystemHealth page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders provider quotas and runtime metrics safely', async () => {
    vi.mocked(api.get).mockResolvedValueOnce({
      captured_at: '2027-01-01T12:00:00Z',
      providers: {
        neon_transfer: {
          provider: 'neon_transfer',
          unit: 'bytes',
          provider_reported: 1_000_000_000,
          app_estimated: 900_000_000,
          source: 'provider_reported',
          stale: false,
          observed_at: '2027-01-01T12:00:00Z',
        },
        upstash_redis: {
          provider: 'upstash_redis',
          unit: 'commands',
          provider_reported: null,
          app_estimated: 1200,
          source: 'app_estimated',
          stale: false,
          observed_at: '2027-01-01T12:00:00Z',
        },
      },
      forecasts: {
        neon_transfer: {
          resource: 'neon_transfer',
          unit: 'bytes',
          consumed: 1_000_000_000,
          monthly_allowance: 5_000_000_000,
          operating_target: 3_000_000_000,
          remaining: 4_000_000_000,
          utilization_ratio: 0.2,
          daily_burn_rate: 100_000_000,
          projected_month_end: 3_100_000_000,
          projected_month_end_ratio: 0.62,
          projected_exhaustion_date: '2027-02-10',
          days_until_exhaustion: 40,
          measurement_source: 'provider_reported',
        },
        upstash_redis: {
          resource: 'upstash_redis',
          unit: 'commands',
          consumed: 1200,
          monthly_allowance: 500_000,
          operating_target: 250_000,
          remaining: 498_800,
          utilization_ratio: 0.0024,
          daily_burn_rate: 1200,
          projected_month_end: 37200,
          projected_month_end_ratio: 0.0744,
          projected_exhaustion_date: null,
          days_until_exhaustion: null,
          measurement_source: 'app_estimated',
        },
      },
      policy: { states: { neon_transfer: 'healthy', upstash_redis: 'healthy' } },
      postgres: { queries_executed: 42, estimated_result_bytes: 2048, failed_queries: 0, duration_ms_avg: 3.2 },
      redis: {
        commands_total: 1200,
        lua_executions: 10,
        command_failures: 0,
        connection_failures: 0,
        cache_hits: 90,
        cache_misses: 10,
        cache_fallbacks: 0,
        commands_by_component: { cache_async: 1000, usage_tracker: 10 },
        shared_sync_circuit_breaker: { open: false, failures: 0, retry_in_seconds: 0, last_error_class: null },
      },
      inngest: { function_executions: 0, step_executions: 0, failed_runs: 0, retries: 0, queue_depth: 0 },
      runtime: {
        deployment_version: 'abc123def456',
        startup_duration_ms: 420,
        cpu_user_seconds: 1.5,
        cpu_system_seconds: 0.3,
        memory_rss_bytes: 128_000_000,
        worker_status: 'active',
        worker_is_owner: true,
        event_loop_lag: { last_lag_ms: 1.2, avg_lag_ms: 1.5, max_lag_ms: 3.4, samples: 10 },
      },
      observability_overhead: { record_calls: 100, flush_count: 2, last_flush_duration_ms: 0.8 },
    });

    renderPage();
    await waitFor(() => {
      expect(screen.getByText('System Health & Resource Usage')).toBeInTheDocument();
    });
    expect(screen.getByText('Neon Transfer')).toBeInTheDocument();
    expect(screen.getByText('Upstash Redis')).toBeInTheDocument();
    expect(screen.getByText('90.0%')).toBeInTheDocument();
    expect(screen.getByText('CLOSED')).toBeInTheDocument();
  });

  it('shows operator API key message on 401 without crashing', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(new ApiError('Unauthorized', 401, 'UNAUTHORIZED'));
    renderPage();
    await waitFor(() => {
      expect(
        screen.getByText('Operator API key required to view System Health & Resource Usage.')
      ).toBeInTheDocument();
    });
  });
});
