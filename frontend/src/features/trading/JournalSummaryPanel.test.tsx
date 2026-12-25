import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { JournalSummaryPanel } from './JournalSummaryPanel';
import { api, ApiError } from '@/api/client';

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    api: {
      ...actual.api,
      get: vi.fn(),
    },
  };
});

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <JournalSummaryPanel />
    </QueryClientProvider>
  );
}

describe('JournalSummaryPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders counts, rejection mix, fees, and filters by date', async () => {
    vi.mocked(api.get).mockResolvedValue({
      account_id: 'auto_trial',
      session_day: null,
      total_events: 5,
      entries: 2,
      exits: 1,
      shadows: 1,
      rejections: 1,
      rejections_by_reason: { daily_limit: 1 },
      total_fees: 25,
      total_net_pnl: 190,
    } as never);

    renderPanel();
    expect(await screen.findByText('₹190')).toBeInTheDocument();
    expect(screen.getByText('daily limit: 1')).toBeInTheDocument();
    expect(screen.getByText('₹25')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Journal session date'), { target: { value: '2026-12-25' } });
    await waitFor(() => {
      expect(api.get).toHaveBeenCalledWith(
        '/paper/journal/summary',
        expect.objectContaining({ params: { account_id: 'auto_trial', session_day: '2026-12-25' } })
      );
    });
  });

  it('shows Connect API key button on 401', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(new ApiError('Unauthorized', 401));
    renderPanel();
    expect(await screen.findByRole('button', { name: 'Connect API key' })).toBeInTheDocument();
  });
});
