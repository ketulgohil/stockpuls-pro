import { describe, expect, it, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { GlobalApiKeyButton } from './GlobalApiKeyButton';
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

function renderWithClient() {
  const client = new QueryClient();
  const invalidateSpy = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <GlobalApiKeyButton />
    </QueryClientProvider>
  );
  return { invalidateSpy };
}

describe('GlobalApiKeyButton', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.clearAllMocks();
  });

  it('verifies and saves global API key and invalidates queries', async () => {
    vi.mocked(api.get).mockResolvedValueOnce({ status: 'ok' } as never);
    const { invalidateSpy } = renderWithClient();

    fireEvent.click(screen.getByRole('button', { name: /Connect StockPulse API key/i }));
    fireEvent.change(screen.getByLabelText('Global StockPulse API key'), { target: { value: 'my-secret-key' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save & verify' }));

    await waitFor(() => {
      expect(localStorage.getItem('auth_token')).toBe('my-secret-key');
    });
    expect(invalidateSpy).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: /connected/i })).toBeInTheDocument();
  });

  it('does not save rejected 401 key', async () => {
    vi.mocked(api.get).mockRejectedValueOnce(new ApiError('Unauthorized', 401));
    renderWithClient();

    fireEvent.click(screen.getByRole('button', { name: /Connect StockPulse API key/i }));
    fireEvent.change(screen.getByLabelText('Global StockPulse API key'), { target: { value: 'bad-key' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save & verify' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/rejected this API key/i);
    expect(localStorage.getItem('auth_token')).toBeNull();
  });

  it('clears an existing saved key', async () => {
    localStorage.setItem('auth_token', 'existing-key');
    const { invalidateSpy } = renderWithClient();

    fireEvent.click(screen.getByRole('button', { name: /Manage StockPulse API key/i }));
    fireEvent.click(screen.getByRole('button', { name: 'Clear saved key' }));

    expect(localStorage.getItem('auth_token')).toBeNull();
    expect(invalidateSpy).toHaveBeenCalled();
  });
});
