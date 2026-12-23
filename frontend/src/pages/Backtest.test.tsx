import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { api } from '@/api/client';
import Backtest from './Backtest';

function openBacktest() {
  const client = new QueryClient();
  render(<MemoryRouter><QueryClientProvider client={client}><Backtest /></QueryClientProvider></MemoryRouter>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Strategy Backtest provider requests', () => {
  it('renders actual daily coverage and zero fills from the server', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({
      symbol: 'RELIANCE', strategy: 'RSI (30/70)',
      coverage: { from_date: '2026-09-01', to_date: '2026-12-04', candles: 65,
        evaluated_from: '2026-09-21', open_shares: 0 },
      initial_capital: 50000, final_equity: 50000, total_return: 0,
      total_trades: 0, win_rate: 0, equity_curve: [], trades: [],
    });
    openBacktest();
    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));

    expect(await screen.findByText(/65 daily candles/)).toHaveTextContent('2026-12-04');
    expect(screen.getByText('No fills in the evaluated sessions.')).toBeVisible();
    expect(post).toHaveBeenCalledWith('/backtest',
      expect.objectContaining({ strategy: 'rsi', symbol: 'RELIANCE', initial_capital: 50000 }),
      expect.anything());
  });

  it('sends the selected intraday strategy and dates to Time Machine', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({
      sessions: ['2026-12-01', '2026-12-04'], starting_capital: 50000, slippage_rate: 0.0005,
      strategies: { orb: {
        label: 'Opening-range breakout', ending_capital: 50100, gross_pnl: 120,
        estimated_costs: 20, net_pnl: 100, max_drawdown: 5, fills: 1, skips: 0, equity_curve: [], trades: [],
      } }, walk_forward: null,
    });
    openBacktest();
    fireEvent.change(screen.getByLabelText('Strategy'), { target: { value: 'orb' } });
    fireEvent.change(screen.getByLabelText('From date (optional)'), { target: { value: '2026-12-01' } });
    fireEvent.change(screen.getByLabelText('To date (optional)'), { target: { value: '2026-12-04' } });
    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));

    expect(await screen.findByText(/2 available sessions/)).toBeVisible();
    expect(screen.getByText('Estimated fees')).toBeVisible();
    expect(post).toHaveBeenCalledWith('/timemachine/replay', {
      symbols: ['RELIANCE'], strategies: ['orb'], starting_capital: 50000,
      from_date: '2026-12-01', to_date: '2026-12-04',
    }, expect.anything());
  });
});
