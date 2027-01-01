import { describe, expect, it } from 'vitest';
import { ApiError } from './client';
import { createQueryClientConfig } from './queryClient';

describe('query client defaults', () => {
  it('uses a longer shared cache window and avoids unnecessary background polling', () => {
    const config = createQueryClientConfig();
    const queries = config.defaultOptions?.queries;
    expect(queries?.staleTime).toBe(600_000);
    expect(queries?.refetchInterval).toBe(false);
    expect(queries?.refetchIntervalInBackground).toBe(false);
    expect(queries?.refetchOnWindowFocus).toBe(false);
    expect(queries?.refetchOnReconnect).toBe('always');
    expect(queries?.retry).toBeTypeOf('function');
  });

  it('does not retry 4xx responses or ApiError and retries other failures once', () => {
    const config = createQueryClientConfig();
    const retry = config.defaultOptions?.queries?.retry;
    expect(typeof retry).toBe('function');
    if (typeof retry !== 'function') return;
    expect(retry(0, new Response(null, { status: 404 }) as unknown as Error)).toBe(false);
    expect(retry(0, new ApiError('Unauthorized', 401, 'UNAUTHORIZED'))).toBe(false);
    expect(retry(0, new ApiError('Server Error', 503, 'UNAVAILABLE'))).toBe(true);
    expect(retry(0, new Error('network'))).toBe(true);
    expect(retry(1, new Error('network'))).toBe(false);
  });
});
