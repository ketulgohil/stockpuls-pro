import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { api } from '@/api/client';
import Sentinel from './Sentinel';

function openDesk(route = '/sentinel') {
  const client = new QueryClient();
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={[route]}><Sentinel /></MemoryRouter>
  </QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Sentinel live data', () => {
  it('resolves a saved alert by its real id and preserves a legacy timestamp', async () => {
    vi.spyOn(api, 'get').mockImplementation(async url => {
      if (url === '/sentinel/config') return { is_running: true, tracked_symbols: ['SBIN.NS'] } as never;
      expect(url).toBe('/sentinel/feed');
      return { alerts: [{
        id: 'alert_SBIN_42', symbol: 'SBIN.NS', severity: 'HIGH', created_at: '2026-12-07 12:30:00',
        title: 'SBIN volume alert',
        findings: [{ desk: 'ACTIVITY', headline: 'Reported volume surge', significance: 'HIGH' }],
      }] } as never;
    });

    openDesk('/sentinel?investigation=alert_SBIN_42');

    expect(await screen.findByText('Reported volume surge')).toBeVisible();
    expect(screen.getByText('2026-12-07 12:30:00 (timezone unrecorded)')).toBeVisible();
    expect(screen.getByRole('tab', { name: 'Desk findings' })).toHaveAttribute('aria-selected', 'true');
  });

  it('shows the configured schedule and a genuine empty digest feed', async () => {
    vi.spyOn(api, 'get').mockImplementation(async url => {
      if (url === '/sentinel/config') return {
        is_running: true, tracked_symbols: [], routine_schedule: { MIDDAY_PULSE: '12:30' },
      } as never;
      if (url === '/sentinel/feed') return { alerts: [] } as never;
      expect(url).toBe('/sentinel/digests');
      return { digests: [] } as never;
    });

    openDesk();
    await screen.findByText('No Sentinel alerts recorded.');
    fireEvent.click(screen.getByRole('tab', { name: 'Routine digests' }));
    expect(await screen.findByText('No sourced routine digests recorded yet.')).toBeVisible();
    expect(screen.getByText('12:30 IST · NSE trading days')).toBeVisible();
  });
});
