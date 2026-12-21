import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as client from '@/api/client';
import News from './News';

function openNews() {
  const query = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(<QueryClientProvider client={query}><News /></QueryClientProvider>);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Market News availability', () => {
  it('distinguishes an empty publisher feed from an unavailable feed', async () => {
    vi.spyOn(client, 'request').mockResolvedValueOnce({ items: [] }).mockRejectedValueOnce(new Error('Unavailable'));
    openNews();

    await screen.findByText('The publisher feed returned no headlines.');
    expect(screen.queryByRole('article')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }));
    await screen.findByText('News feed unavailable. Try again shortly.');
    expect(screen.queryByRole('article')).not.toBeInTheDocument();
  });

  it('keeps the original publisher timestamp on a failed refresh', async () => {
    const published = '2026-12-07T04:00:00.000Z';
    vi.spyOn(client, 'request')
      .mockResolvedValueOnce({
        items: [{ title: 'Real headline', source: 'News publisher', published }],
        updated_at: '2026-12-07T04:15:00Z',
      })
      .mockRejectedValueOnce(new Error('Unavailable'));
    openNews();

    await screen.findByText('Real headline');
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }));
    await screen.findByText(/Showing earlier headlines/);
    expect(screen.getByRole('article').querySelector('time')).toHaveAttribute('datetime', published);
    expect(screen.getByText('News publisher')).toBeVisible();
  });
});
