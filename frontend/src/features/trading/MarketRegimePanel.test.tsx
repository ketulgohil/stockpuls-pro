import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MarketRegimePanel } from './MarketRegimePanel';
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
      <MarketRegimePanel defaultSymbol="RELIANCE" />
    </QueryClientProvider>
  );
}

describe('MarketRegimePanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders regime snapshot with heuristic label and blocked strategies', async () => {
    vi.mocked(api.get).mockResolvedValueOnce({
      regime: 'STRONG_BULLISH_TREND',
      heuristic_score: 0.85,
      classifier_version: 'regime_v2',
      scope: 'instrument',
      instrument_id: 'RELIANCE',
      timeframe: '5m',
      trend_strength: 'strong',
      volatility_state: 'normal',
      data_quality: 'ok',
      reasons: ['ADX 28.0, 4/4 bullish trend signals'],
      eligible_strategy_ids: ['vwap_ema_trend'],
      blocked_reasons: [{ strategy_id: 'supertrend_trend', reason: 'approval_required' }],
    } as never);

    renderPanel();

    expect(await screen.findByText('STRONG BULLISH TREND')).toBeInTheDocument();
    expect(screen.getByText(/heuristic, uncalibrated/i)).toBeInTheDocument();
    expect(screen.getByText('vwap_ema_trend')).toBeInTheDocument();
    expect(screen.getByText(/Blocked \(needs approval\): supertrend_trend/i)).toBeInTheDocument();
  });

  it('shows Connect API key action on 401', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(new ApiError('Unauthorized', 401));
    renderPanel();

    expect(await screen.findByRole('button', { name: 'Connect API key' })).toBeInTheDocument();
  });

  it('refetches when symbol changes', async () => {
    vi.mocked(api.get).mockResolvedValue({
      regime: 'INSUFFICIENT_DATA',
      heuristic_score: 0,
      classifier_version: 'regime_v2',
      data_quality: 'insufficient',
      reasons: ['Fewer than 15 completed bars available'],
      eligible_strategy_ids: [],
      blocked_reasons: [],
    } as never);

    renderPanel();
    await screen.findByText('INSUFFICIENT DATA');

    fireEvent.change(screen.getByLabelText('Regime symbol'), { target: { value: 'INFY' } });
    fireEvent.click(screen.getByRole('button', { name: 'Check' }));

    await waitFor(() => {
      expect(api.get).toHaveBeenCalledWith(
        '/paper/auto-trial/regime',
        expect.objectContaining({ params: { symbol: 'INFY', timeframe: '5m' } })
      );
    });
  });
});
