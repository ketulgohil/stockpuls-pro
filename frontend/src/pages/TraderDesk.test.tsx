import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { api } from '@/api/client';
import TraderDesk from './TraderDesk';

function openDesk(step: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={[`/traderdesk/${step}`]}>
      <Routes><Route path="/traderdesk/:subTab" element={<TraderDesk />} /></Routes>
    </MemoryRouter>
  </QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Trader Desk data sources', () => {
  it('opens an ORB entry check for the actual scanner symbol', async () => {
    vi.spyOn(api, 'get').mockImplementation(async url => {
      if (url === '/entry/history') return { entries: [] } as never;
      expect(url).toBe('/paper/auto-trial/discovery');
      return {
        last_session_date: '2026-12-04',
        setups: [{ symbol: 'SBIN', setup_tags: ['breakout_20d'], liquidity: { price: 800 } }],
      } as never;
    });
    const post = vi.spyOn(api, 'post').mockResolvedValue({
      symbol: 'SBIN', now: '2026-12-07 11:00:00', date: '2026-12-07',
      status: 'watching', reason: 'No breakout on completed candles',
    });

    openDesk('step-1');
    fireEvent.click(await screen.findByRole('button', { name: 'Analyze SBIN' }));
    expect(screen.getByLabelText('NSE symbol')).toHaveValue('SBIN');
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Check 15m ORB' }));
    await screen.findByText(/No breakout on completed candles/);
    expect(post).toHaveBeenCalledWith('/entry/check', {
      symbol: 'SBIN', setup: 'orb', or_minutes: 15,
    }, expect.anything());
  });

  it('labels saved sizing records as proposals without submitting orders', async () => {
    const get = vi.spyOn(api, 'get').mockResolvedValue({ orders: [{
      created_at: '2026-12-07T09:35:00+05:30', orders: [{
        id: 'proposal-1', symbol: 'SBIN', quantity: 4, limit_price: '800.00',
        total_loss_at_stop: '50.50', order_type: 'LIMIT', status: 'PROPOSED',
      }],
    }] });
    const post = vi.spyOn(api, 'post');

    openDesk('step-6');
    await screen.findByRole('cell', { name: 'PROPOSED' });
    expect(screen.getByText(/saved sizing proposals/)).toBeVisible();
    expect(get).toHaveBeenCalledWith('/budget/orders', expect.anything());
    expect(post).not.toHaveBeenCalled();
  });

  it('shows an empty saved-rule state without example alerts', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({ rules: [] });

    openDesk('step-10');

    await waitFor(() => expect(screen.getByText('No saved alert rules.')).toBeVisible());
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
  });
});
