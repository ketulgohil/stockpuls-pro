import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { api, ApiError } from '@/api/client';
import { OrderTerminal } from './OrderTerminal';

vi.mock('@/api/liveQuotes', async () => {
  const actual = await vi.importActual<typeof import('@/api/liveQuotes')>('@/api/liveQuotes');
  return {
    ...actual,
    useLiveQuotes: () => ({
      data: {
        RELIANCE: { price: 100, change: 1, changePercent: 1 },
      },
      isError: false,
    }),
  };
});

const trialAccount = {
  enabled: true,
  status: 'waiting',
  initial_capital: 100_000,
  cash: 100_000,
  total_portfolio_value: 100_000,
  realized_pnl: 0,
  unrealized_pnl: 0,
  last_scan: null,
  max_entries: null,
  position_cap: 0,
  candidates: [],
  positions: [],
};

function renderTerminal() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <OrderTerminal />
    </QueryClientProvider>,
  );
}

function mockApi() {
  const get = vi.spyOn(api, 'get').mockImplementation(async (path) => {
    if (path === '/paper/auto-trial') return trialAccount as never;
    if (path === '/api/stocks') return [] as never;
    return {} as never;
  });
  const post = vi.spyOn(api, 'post');
  return { get, post };
}

async function submitOrder(quantity: string) {
  fireEvent.change(screen.getByLabelText('Quantity'), { target: { value: quantity } });
  fireEvent.click(screen.getByRole('button', { name: 'Review paper order' }));
  const confirm = await screen.findByRole('button', { name: 'Place paper order' });
  fireEvent.click(confirm);
}

function idempotencyKey(call: unknown[] | undefined) {
  const body = call?.[1] as Record<string, unknown> | undefined;
  return body?.idempotency_key;
}

describe('OrderTerminal idempotency keys', () => {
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

  it('reuses the same key when retrying a failed order and generates a fresh key after success', async () => {
    const { post } = mockApi();
    post
      .mockRejectedValueOnce(new ApiError('Service unavailable', 503))
      .mockResolvedValue({
        status: 'success',
        position: { id: 'pos-1', symbol: 'RELIANCE' },
        account: trialAccount,
      });

    renderTerminal();
    await screen.findByText('Unified paper cash');

    await submitOrder('1');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(api.post).toHaveBeenCalledWith(
      '/paper/auto-trial/order',
      expect.objectContaining({ idempotency_key: expect.any(String) }),
    );
    const firstKey = idempotencyKey(post.mock.calls[0]);
    expect(firstKey).toBeTruthy();

    await submitOrder('1');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(idempotencyKey(post.mock.calls[1])).toBe(firstKey);

    await screen.findByText(/unified balance updated/i);

    await submitOrder('1');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(3));
    const nextKey = idempotencyKey(post.mock.calls[2]);
    expect(nextKey).toBeTruthy();
    expect(nextKey).not.toBe(firstKey);
  });

  it('generates a new key when the order parameters change after an error', async () => {
    const { post } = mockApi();
    post
      .mockRejectedValueOnce(new ApiError('Service unavailable', 503))
      .mockResolvedValue({
        status: 'success',
        position: { id: 'pos-2', symbol: 'RELIANCE' },
        account: trialAccount,
      });

    renderTerminal();
    await screen.findByText('Unified paper cash');

    await submitOrder('1');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    const firstKey = idempotencyKey(post.mock.calls[0]);

    await submitOrder('2');
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(idempotencyKey(post.mock.calls[1])).toBeTruthy();
    expect(idempotencyKey(post.mock.calls[1])).not.toBe(firstKey);
  });
});
