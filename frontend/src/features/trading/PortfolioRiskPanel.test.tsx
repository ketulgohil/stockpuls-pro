import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { PortfolioRiskPanel } from './PortfolioRiskPanel';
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
      <PortfolioRiskPanel />
    </QueryClientProvider>
  );
}

describe('PortfolioRiskPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders equity, exposure, breaches, and switches accounts independently', async () => {
    vi.mocked(api.get).mockResolvedValue({
      account_id: 'auto_trial',
      free_cash: 40000,
      total_equity: 50000,
      gross_exposure: 10000,
      net_exposure: 10000,
      utilization_pct: 20,
      open_positions_count: 1,
      planned_stop_risk: 500,
      planned_stop_note: 'Planned stop distance is NOT guaranteed maximum loss.',
      high_water_equity: 52000,
      drawdown_amount: 2000,
      drawdown_pct: 3.85,
      instrument_exposure: { RELIANCE: 10000 },
      sector_exposure: { UNKNOWN: 10000 },
      missing_marks: [],
      missing_stops: ['RELIANCE'],
      unknown_sector_symbols: ['RELIANCE'],
      limits: {
        max_capital_utilization_pct: 80,
        max_exposure_per_instrument_pct: 15,
        max_total_drawdown_pct: 10,
      },
      limit_breaches: ['instrument_exposure_exceeded:RELIANCE'],
    } as never);

    renderPanel();
    expect(await screen.findByText('₹50,000')).toBeInTheDocument();
    expect(screen.getByText(/instrument exposure exceeded:RELIANCE/i)).toBeInTheDocument();
    expect(screen.getByText(/Missing stops: RELIANCE/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Manual Desk' }));
    await waitFor(() => {
      expect(api.get).toHaveBeenCalledWith(
        '/paper/risk-summary',
        expect.objectContaining({ params: { account_id: 'manual_desk' } })
      );
    });
  });

  it('shows Connect API key button on 401', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(new ApiError('Unauthorized', 401));
    renderPanel();
    expect(await screen.findByRole('button', { name: 'Connect API key' })).toBeInTheDocument();
  });
});
