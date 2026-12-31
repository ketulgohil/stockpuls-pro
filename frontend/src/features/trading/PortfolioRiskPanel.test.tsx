import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { PortfolioRiskPanel, type PortfolioRiskSummary } from './PortfolioRiskPanel';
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

function riskSummary(overrides: Partial<PortfolioRiskSummary> = {}): PortfolioRiskSummary {
  return {
    account_id: 'auto_trial',
    free_cash: 1000,
    total_equity: 1000,
    gross_exposure: 0,
    net_exposure: 0,
    utilization_pct: 0,
    open_positions_count: 0,
    planned_stop_risk: 0,
    high_water_equity: 1000,
    high_water_equity_persisted: true,
    high_water_equity_legacy_initialized: false,
    equity_high_water_mark_at: '2026-12-25T10:00:00Z',
    drawdown_amount: 0,
    drawdown_pct: 0,
    instrument_exposure: {},
    sector_exposure: {},
    missing_marks: [],
    missing_stops: [],
    unknown_sector_symbols: [],
    stale_marks: [],
    mark_data_quality: {
      status: 'available',
      missing_symbols: [],
      invalid_symbols: [],
      stale_symbols: [],
      missing_timestamp_symbols: [],
      future_symbols: [],
      reasons: [],
    },
    sector_data_quality: { status: 'available', unknown_symbols: [] },
    correlation: { status: 'unavailable', reason: 'no_returns', observation_count: 0, pairs: [] },
    portfolio_data_quality: { status: 'available', reasons: [] },
    limits: {
      max_capital_utilization_pct: 80,
      max_exposure_per_instrument_pct: 15,
      max_total_drawdown_pct: 10,
    },
    limit_breaches: [],
    ...overrides,
  };
}

describe('PortfolioRiskPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders equity, exposure, breaches, and switches accounts independently', async () => {
    vi.mocked(api.get).mockResolvedValue(riskSummary({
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
    }));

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

  it('shows data quality, sector, correlation, HWM, and breach status separately', async () => {
    vi.mocked(api.get).mockResolvedValue(riskSummary({
      account_id: 'auto_trial',
      as_of: '2026-12-25T10:00:00Z',
      free_cash: 40000,
      total_equity: 50000,
      gross_exposure: 10000,
      net_exposure: 10000,
      utilization_pct: 20,
      open_positions_count: 1,
      planned_stop_risk: 500,
      high_water_equity: 55000,
      drawdown_amount: 5000,
      drawdown_pct: 9.09,
      instrument_exposure: { RELIANCE: 10000 },
      sector_exposure: { Energy: 10000, UNKNOWN: 0 },
      missing_marks: ['TCS'],
      stale_marks: ['RELIANCE'],
      missing_stops: [],
      unknown_sector_symbols: ['TCS'],
      mark_data_quality: {
        status: 'unavailable',
        stale_symbols: ['RELIANCE'],
        missing_timestamp_symbols: ['TCS'],
      },
      sector_data_quality: { status: 'unavailable', unknown_symbols: ['TCS'] },
      correlation: {
        status: 'available',
        observation_count: 24,
        pairs: [{ symbols: ['RELIANCE', 'TCS'], correlation: 0.84, observation_count: 24 }],
      },
      portfolio_data_quality: { status: 'degraded', reasons: ['marks_unavailable', 'sectors_unavailable'] },
      limits: {
        max_capital_utilization_pct: 80,
        max_exposure_per_instrument_pct: 15,
        max_total_drawdown_pct: 10,
      },
      limit_breaches: ['max_total_drawdown_exceeded'],
    }));

    renderPanel();

    expect(await screen.findByText('High-water mark')).toBeInTheDocument();
    expect(screen.getByText(/₹55,000/)).toBeInTheDocument();
    expect(screen.getByText(/stale marks/i)).toBeInTheDocument();
    expect(screen.getByText('Stale marks: RELIANCE')).toBeInTheDocument();
    expect(screen.getByText(/unknown sector/i)).toBeInTheDocument();
    expect(screen.getByText(/Energy/i)).toBeInTheDocument();
    expect(screen.getByText(/0\.84/)).toBeInTheDocument();
    expect(screen.getByText(/24 observations/i)).toBeInTheDocument();
    expect(screen.getByText(/max total drawdown exceeded/i)).toBeInTheDocument();
    expect(screen.getByText(/data quality degraded/i)).toBeInTheDocument();
  });

  it('states when correlation is unavailable instead of fabricating a value', async () => {
    vi.mocked(api.get).mockResolvedValue(riskSummary({
      account_id: 'auto_trial',
      free_cash: 1000,
      total_equity: 1000,
      gross_exposure: 0,
      net_exposure: 0,
      utilization_pct: 0,
      open_positions_count: 0,
      planned_stop_risk: 0,
      high_water_equity: 1000,
      drawdown_amount: 0,
      drawdown_pct: 0,
      instrument_exposure: {},
      sector_exposure: {},
      missing_marks: [],
      stale_marks: [],
      missing_stops: [],
      unknown_sector_symbols: [],
      mark_data_quality: { status: 'available', stale_symbols: [], missing_timestamp_symbols: [] },
      sector_data_quality: { status: 'available', unknown_symbols: [] },
      correlation: { status: 'unavailable', reason: 'insufficient_observations', observation_count: 2, pairs: [] },
      portfolio_data_quality: { status: 'available', reasons: [] },
      limits: { max_capital_utilization_pct: 80, max_exposure_per_instrument_pct: 15, max_total_drawdown_pct: 10 },
      limit_breaches: [],
    }));

    renderPanel();

    expect(await screen.findByText(/correlation unavailable/i)).toBeInTheDocument();
    expect(screen.getByText(/insufficient observations/i)).toBeInTheDocument();
  });

  it('renders persisted HWM metadata and drawdown status', async () => {
    vi.mocked(api.get).mockResolvedValue(riskSummary({
      total_equity: 900,
      high_water_equity: 1200,
      high_water_equity_persisted: false,
      high_water_equity_legacy_initialized: true,
      equity_high_water_mark_at: '2026-12-25T09:00:00Z',
      drawdown_amount: 300,
      drawdown_pct: 25,
    }));

    renderPanel();

    expect(await screen.findByText(/HWM legacy-initialized/i)).toBeInTheDocument();
    expect(screen.getByText(/Persisted at 2026-12-25T09:00:00Z/i)).toBeInTheDocument();
    expect(screen.getByText(/25\.00%/)).toBeInTheDocument();
  });

  it('normalizes nested-only mark symbols and renders all quality reasons', async () => {
    vi.mocked(api.get).mockResolvedValue(riskSummary({
      mark_data_quality: {
        status: 'unavailable',
        missing_symbols: ['MISSING'],
        stale_symbols: ['STALE'],
        missing_timestamp_symbols: ['UNTIMED'],
        future_symbols: ['FUTURE'],
        reasons: ['stale_quote', 'future_timestamp'],
      },
    }));

    renderPanel();

    expect(await screen.findByText(/Missing live marks: MISSING/i)).toBeInTheDocument();
    expect(screen.getByText(/Stale marks: STALE/i)).toBeInTheDocument();
    expect(screen.getByText(/Missing mark timestamps: UNTIMED/i)).toBeInTheDocument();
    expect(screen.getByText(/Future marks: FUTURE/i)).toBeInTheDocument();
    expect(screen.getByText(/Reasons: stale quote, future timestamp/i)).toBeInTheDocument();
  });

  it('marks an unavailable quality response and breach alert accessibly', async () => {
    vi.mocked(api.get).mockResolvedValue(riskSummary({
      mark_data_quality: {
        status: 'unavailable',
        missing_symbols: [],
        stale_symbols: [],
        missing_timestamp_symbols: [],
        future_symbols: [],
        reasons: ['invalid_now'],
      },
      portfolio_data_quality: { status: 'degraded', reasons: ['marks_unavailable'] },
      limit_breaches: ['max_total_drawdown_exceeded'],
    }));

    renderPanel();

    expect(await screen.findByText(/Mark quality unavailable/i)).toBeInTheDocument();
    expect(screen.getByText(/Reasons: invalid now/i)).toBeInTheDocument();
    expect(screen.getByRole('alert', { name: 'Blocking portfolio risk breaches' })).toBeInTheDocument();
  });

  it('renders invalid mark symbols and their backend reason', async () => {
    vi.mocked(api.get).mockResolvedValue(riskSummary({
      mark_data_quality: {
        status: 'unavailable',
        missing_symbols: ['MISSING'],
        invalid_symbols: ['ZERO', 'NAN'],
        stale_symbols: [],
        missing_timestamp_symbols: [],
        future_symbols: [],
        reasons: ['invalid_current_price'],
      },
    }));

    renderPanel();

    expect(await screen.findByText(/Invalid marks: ZERO, NAN/i)).toBeInTheDocument();
    expect(screen.getByText(/Reasons: invalid current price/i)).toBeInTheDocument();
  });
});
