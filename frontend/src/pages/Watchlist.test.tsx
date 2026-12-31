import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { api } from '@/api/client';
import Watchlist from './Watchlist';

function openWatchlist() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(<QueryClientProvider client={client}><MemoryRouter><Watchlist /></MemoryRouter></QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('saved watchlist', () => {
  it('adds an instrument returned by stock search', async () => {
    let rows: Array<{ symbol: string; name: string }> = [];
    const stock = { symbol: 'SBIN.NS', name: 'State Bank of India' };
    vi.spyOn(api, 'get').mockImplementation(async url => {
      if (url === '/watchlist') return { watchlist: rows } as never;
      if (url === '/stocks/search') return [stock] as never;
      if (url === '/signals/daily') return { signals: [], session_date: '2026-12-04' } as never;
      return { prices: { 'SBIN.NS': { price: 800 } } } as never;
    });
    const post = vi.spyOn(api, 'post').mockImplementation(async () => {
      rows = [stock];
      return stock as never;
    });

    openWatchlist();
    await screen.findByText('No stocks in this watchlist yet');
    fireEvent.change(screen.getByLabelText('Find a stock to add'), { target: { value: 'sbin' } });
    fireEvent.click(screen.getByRole('button', { name: 'Find' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Add SBIN' }));

    await screen.findByRole('cell', { name: /State Bank of India/ });
    expect(post).toHaveBeenCalledWith('/watchlist', stock);
  });

  it('requires confirmation and shows empty after removing the final stock', async () => {
    let rows = [{ symbol: 'SBIN.NS', name: 'State Bank of India' }];
    vi.spyOn(api, 'get').mockImplementation(async url => {
      if (url === '/watchlist') return { watchlist: rows } as never;
      if (url === '/signals/daily') return { signals: [], session_date: '2026-12-04' } as never;
      return { prices: { 'SBIN.NS': { price: 800 } } } as never;
    });
    const remove = vi.spyOn(api, 'delete').mockImplementation(async () => {
      rows = [];
      return {} as never;
    });

    openWatchlist();
    fireEvent.click((await screen.findAllByRole('button', { name: 'Remove SBIN' }))[0]);
    expect(remove).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByRole('button', { name: 'Confirm' })[0]);

    await screen.findByText('No stocks in this watchlist yet');
    expect(remove).toHaveBeenCalledWith('/watchlist/SBIN.NS');
  });
});
