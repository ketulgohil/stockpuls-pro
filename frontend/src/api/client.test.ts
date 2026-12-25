import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, clearSessionToken, request, setSessionToken } from './client';

const originalFetch = globalThis.fetch;

describe('api client', () => {
  beforeEach(() => {
    clearSessionToken();
    localStorage.clear();
  });

  afterEach(() => {
    clearSessionToken();
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('adds auth, credentials, and JSON headers when an in-memory session token is set', async () => {
    setSessionToken('test-token');
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const headers = new Headers(init?.headers);
      expect(headers.get('Authorization')).toBe('Bearer test-token');
      expect(headers.get('Content-Type')).toBe('application/json');
      expect(init?.credentials).toBe('include');
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const result = await request<{ ok: boolean }>('/health');
    expect(result).toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('does not read auth tokens from localStorage and includes cookies', async () => {
    localStorage.setItem('auth_token', 'legacy-localstorage-token');
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const headers = new Headers(init?.headers);
      expect(headers.get('Authorization')).toBeNull();
      expect(init?.credentials).toBe('include');
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await request<{ ok: boolean }>('/health');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('appends query params and strips a duplicate /api prefix', async () => {
    const fetchMock = vi.fn(async (url: string) => {
      const parsed = new URL(url);
      expect(parsed.pathname).toBe('/api/screen');
      expect(parsed.searchParams.get('limit')).toBe('10');
      return new Response(JSON.stringify({ results: [] }), { status: 200 });
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await request('/api/screen', { params: { limit: 10, skipped: undefined } });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('returns undefined for empty 204 responses', async () => {
    globalThis.fetch = vi.fn(async () => new Response(null, { status: 204 })) as unknown as typeof fetch;
    await expect(request('/empty')).resolves.toBeUndefined();
  });

  it('throws an ApiError for 4xx responses without retrying', async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ message: 'Not found' }), { status: 404 })
    );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await expect(request('/missing', { retries: 2 })).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
