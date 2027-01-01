import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { api } from '@/api/client';
import { Dashboard } from './Dashboard';

vi.mock('@/api/liveQuotes', async () => {
  const actual = await vi.importActual<typeof import('@/api/liveQuotes')>('@/api/liveQuotes');
  return {
    ...actual,
    useLiveQuotes: () => ({
      data: {
        RELIANCE: { price: 1550, change: 20, changePercent: 1.31 },
      },
      isError: false,
    }),
  };
});

const trialAccount = {
  enabled: true,
  status: 'scanning',
  initial_capital: 100_000,
  cash: 85_000,
  total_portfolio_value: 100_500,
  realized_pnl: 200,
  unrealized_pnl: 500,
  last_scan: '2027-01-01T04:00:00Z',
  max_entries: 5,
  position_cap: 20_000,
  strategies: [{ key: 'orb', label: 'ORB', mode: 'live' }],
  candidates: [],
  positions: [
    {
      id: 'pos-rel-1',
      symbol: 'RELIANCE',
      quantity: 10,
      signal_source: 'orb',
      status: 'OPEN',
      entry_price: 1500,
      current_price: 1550,
      stop_loss: 1470,
      target: 1590,
      unrealized_pnl: 500,
      realized_pnl: 0,
      exit_price: null,
      exit_reason: null,
    },
  ],
};

const portfolioPayload = {
  holdings: [
    {
      symbol: 'TCS',
      name: 'Tata Consultancy Services',
      sector: 'IT',
      quantity: 5,
      buyPrice: 3800,
      invested: 19_000,
      currentPrice: 4000,
      currentValue: 20_000,
      pnl: 1000,
      pnlPercent: 5.26,
      dayChange: 250,
      dayChangePercent: 1.27,
    },
  ],
  summary: {
    totalInvested: 19_000,
    totalValue: 20_000,
    totalPnl: 1000,
    totalReturn: 5.26,
    totalDayPnl: 250,
  },
};

function renderDashboard() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Dashboard portfolio tracking and manual paper sell', () => {
  beforeAll(() => {
    if (!HTMLDialogElement.prototype.showModal) {
      HTMLDialogElement.prototype.showModal = function showModal() {
        this.setAttribute('open', '');
      };
    }
    if (!HTMLDialogElement.prototype.close) {
      HTMLDialogElement.prototype.close = function close() {
        this.removeAttribute('open');
      };
    }
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('shows portfolio holdings with day change and allows manually selling an open paper auto-trade position', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (path) => {
      if (path === '/paper/auto-trial') return trialAccount as never;
      if (path === '/portfolio/live-pnl') return portfolioPayload as never;
      if (path === '/alerts/rules') return { rules: [] } as never;
      if (path === '/chart/workspace') return { workspace: { groups: [] } } as never;
      if (path === '/market/top-movers') return { gainers: [], losers: [] } as never;
      if (path === '/market/breadth') return { session_date: null, as_of: null, covered: 0, total: 0, advances: 0, declines: 0, unchanged: 0 } as never;
      if (path === '/market/pulse') return {} as never;
      return { alerts: [] } as never;
    });

    const post = vi.spyOn(api, 'post').mockResolvedValue({
      status: 'success',
      position: { ...trialAccount.positions[0], status: 'CLOSED', exit_price: 1550 },
      account: { ...trialAccount, positions: [], cash: 100_500, unrealized_pnl: 0, realized_pnl: 700 },
    } as never);

    renderDashboard();

    // Portfolio holdings table renders TCS with day change and P&L
    expect(await screen.findByText('Portfolio holdings')).toBeInTheDocument();
    expect(screen.getAllByText('TCS').length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\+1\.27%/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\+5\.26%/).length).toBeGreaterThan(0);

    // Paper auto-trade renders RELIANCE with manual Sell button
    const sellButtons = await screen.findAllByRole('button', { name: /Sell RELIANCE paper position/i });
    fireEvent.click(sellButtons[0]);

    // Confirm dialog appears
    const confirmBtn = await screen.findByRole('button', { name: 'Sell paper position' });
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(post).toHaveBeenCalledWith(
        '/paper/auto-trial/order',
        expect.objectContaining({
          symbol: 'RELIANCE',
          side: 'SELL',
          quantity: 10,
          price: 1550,
          tag: 'Manual dashboard exit',
          idempotency_key: expect.any(String),
        }),
      );
    });

    expect(await screen.findByText(/Sold 10 RELIANCE/i)).toBeInTheDocument();
  });

  it('shows Reconcile & Resume button when execution is suspended and calls reconcile-resume endpoint', async () => {
    vi.spyOn(api, 'get').mockImplementation(async (path) => {
      if (path === '/paper/auto-trial') {
        return { ...trialAccount, status: 'persistence_suspended', execution_suspended: true } as never;
      }
      if (path === '/portfolio/live-pnl') return portfolioPayload as never;
      if (path === '/alerts/rules') return { rules: [] } as never;
      if (path === '/chart/workspace') return { workspace: { groups: [] } } as never;
      if (path === '/market/top-movers') return { gainers: [], losers: [] } as never;
      if (path === '/market/breadth') return { session_date: null, as_of: null, covered: 0, total: 0, advances: 0, declines: 0, unchanged: 0 } as never;
      if (path === '/market/pulse') return {} as never;
      return { alerts: [] } as never;
    });

    const post = vi.spyOn(api, 'post').mockResolvedValue({
      ...trialAccount,
      status: 'scanning',
      execution_suspended: false,
    } as never);

    renderDashboard();

    const resumeBtn = await screen.findByRole('button', { name: 'Reconcile & Resume' });
    fireEvent.click(resumeBtn);

    await waitFor(() => {
      expect(post).toHaveBeenCalledWith('/paper/auto-trial/reconcile-resume');
    });
    expect(await screen.findByText(/reconciled and resumed/i)).toBeInTheDocument();
  });
});
