import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { MarketStatusBadge, type MarketStatusResponse } from './MarketStatusBadge';

const mockGet = vi.fn();
vi.mock('@/api/client', () => ({
  api: {
    get: (...args: unknown[]) => mockGet(...args),
  },
}));

function renderBadge() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MarketStatusBadge />
    </QueryClientProvider>
  );
}

describe('MarketStatusBadge', () => {
  beforeEach(() => {
    mockGet.mockReset();
  });

  it('shows holiday label when market is off for a holiday', async () => {
    const payload: MarketStatusResponse = {
      status: 'HOLIDAY',
      isOpen: false,
      message: 'Market closed (Christmas)',
      holidayName: 'Christmas',
      nextOpen: 'Mon, 28 Dec · 09:15 AM IST',
      currentTime: '2026-12-25 09:20:00 IST',
      marketOpen: '09:15 AM IST',
      marketClose: '03:30 PM IST',
    };
    mockGet.mockResolvedValueOnce(payload);

    renderBadge();

    const badge = await screen.findByRole('status');
    expect(badge).toHaveTextContent('Market Off');
    expect(badge).toHaveTextContent('Christmas');
    expect(badge).toHaveAttribute('aria-label', expect.stringContaining('Market closed (Christmas)'));
  });

  it('shows Market Open when session is active', async () => {
    const payload: MarketStatusResponse = {
      status: 'OPEN',
      isOpen: true,
      message: 'Market is open for trading',
      currentTime: '2026-12-28 10:30:00 IST',
      marketOpen: '09:15 AM IST',
      marketClose: '03:30 PM IST',
    };
    mockGet.mockResolvedValueOnce(payload);

    renderBadge();

    const badge = await screen.findByRole('status');
    expect(badge).toHaveTextContent('Market Open');
  });
});
