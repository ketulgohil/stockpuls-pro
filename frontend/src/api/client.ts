import { z } from 'zod';

/**
 * API Client - Centralized fetch wrapper with interceptors,
 * error handling, and request/response transformation.
 */

// Environment validation schema
const urlOrPath = z.string().url().or(z.string().regex(/^\/(?!\/)/));

const envSchema = z.object({
  VITE_API_URL: urlOrPath.default('http://localhost:8000/api'),
  VITE_WS_URL: urlOrPath.default('ws://localhost:8000/ws'),
  VITE_APP_ENV: z.enum(['development', 'staging', 'production']).default('development'),
  VITE_API_KEY: z.string().optional(),
  VITE_SENTRY_DSN: z.string().url().or(z.literal('')).optional().transform(val => val === '' ? undefined : val),
});

let validatedEnv: z.infer<typeof envSchema> | null = null;

const LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '[::1]']);

function resolveLocalDevUrl(rawUrl: string): string {
  if (typeof window === 'undefined') return rawUrl;
  const currentHost = window.location.hostname;
  if (!currentHost || LOOPBACK_HOSTS.has(currentHost)) return rawUrl;
  try {
    const parsed = new URL(rawUrl);
    if (LOOPBACK_HOSTS.has(parsed.hostname)) {
      const isHttps = window.location.protocol === 'https:';
      const isWs = parsed.protocol === 'ws:' || parsed.protocol === 'wss:';
      parsed.hostname = currentHost;
      if (isHttps || !window.location.port) {
        parsed.protocol = isHttps ? (isWs ? 'wss:' : 'https:') : (isWs ? 'ws:' : 'http:');
        parsed.port = window.location.port;
      }
      return parsed.toString().replace(/\/$/, '');
    }
  } catch {
    // Ignore malformed URLs; validation handles defaults.
  }
  return rawUrl;
}

export function getEnv() {
  if (!validatedEnv) {
    const result = envSchema.safeParse(import.meta.env);
    const base = result.success
      ? result.data
      : (() => {
          console.error('[API] Invalid environment variables:', result.error.flatten().fieldErrors);
          return envSchema.parse({
            VITE_API_URL: 'http://localhost:8000/api',
            VITE_WS_URL: 'ws://localhost:8000/ws',
            VITE_APP_ENV: 'development',
          });
        })();
    validatedEnv = {
      ...base,
      VITE_API_URL: resolveLocalDevUrl(base.VITE_API_URL),
      VITE_WS_URL: resolveLocalDevUrl(base.VITE_WS_URL),
    };
  }
  return validatedEnv;
}

// Types
export interface RequestConfig extends RequestInit {
  params?: Record<string, string | number | boolean | undefined | (string | number | boolean)[]>;
  timeout?: number;
  retries?: number;
  skipAuth?: boolean;
}

export interface PaginatedResponse<T> {
  data: T[];
  meta: {
    page: number;
    limit: number;
    total: number;
    totalPages: number;
  };
}

// Error classes
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code?: string,
    public details?: unknown
  ) {
    super(message);
    this.name = 'ApiError';
  }

  static fromResponse(response: Response, data: unknown): ApiError {
    const message = (data as { message?: string })?.message || response.statusText;
    return new ApiError(message, response.status, (data as { code?: string })?.code, data);
  }
}

export class NetworkError extends Error {
  constructor(message: string, public originalError: Error) {
    super(message);
    this.name = 'NetworkError';
  }
}

export class TimeoutError extends Error {
  constructor(timeout: number) {
    super(`Request timed out after ${timeout}ms`);
    this.name = 'TimeoutError';
  }
}

// Interceptor types
type RequestInterceptor = (config: RequestConfig) => RequestConfig | Promise<RequestConfig>;
type ResponseInterceptor<T> = (response: T) => T | Promise<T>;
type ErrorInterceptor = (error: Error) => Error | Promise<Error>;

// Interceptor storage
const requestInterceptors: RequestInterceptor[] = [];
const responseInterceptors: ResponseInterceptor<Response>[] = [];
const errorInterceptors: ErrorInterceptor[] = [];

export function addRequestInterceptor(interceptor: RequestInterceptor) {
  requestInterceptors.push(interceptor);
}

export function addResponseInterceptor<T>(interceptor: ResponseInterceptor<T>) {
  responseInterceptors.push(interceptor as unknown as ResponseInterceptor<Response>);
}

export function addErrorInterceptor(interceptor: ErrorInterceptor) {
  errorInterceptors.push(interceptor);
}

// In-memory session token (preferred over localStorage; HttpOnly cookie is default)
let inMemorySessionToken: string | null = null;

export function setSessionToken(token: string | null): void {
  inMemorySessionToken = token;
}

export function getSessionToken(): string | null {
  return inMemorySessionToken;
}

export function clearSessionToken(): void {
  inMemorySessionToken = null;
}

// Default interceptors
addRequestInterceptor((config) => {
  const headers = new Headers(config.headers);
  headers.set('Content-Type', 'application/json');
  headers.set('Accept', 'application/json');

  if (!config.skipAuth) {
    if (inMemorySessionToken) {
      headers.set('Authorization', `Bearer ${inMemorySessionToken}`);
    } else {
      const apiKey = getEnv().VITE_API_KEY;
      if (apiKey) {
        headers.set('X-API-Key', apiKey);
      }
    }
  }

  return {
    ...config,
    headers,
    credentials: config.credentials ?? 'include',
  };
});

addResponseInterceptor(async (response: Response) => {
  if (!response.ok) {
    let data: unknown;
    try {
      data = await response.json();
    } catch {
      data = { message: response.statusText };
    }
    throw ApiError.fromResponse(response, data);
  }
  return response;
});

addErrorInterceptor((error) => {
  // Log errors in development
  if (getEnv().VITE_APP_ENV === 'development') {
    console.error('[API] Error:', error);
  }
  return error;
});

// Core request function
export async function request<T>(url: string, config: RequestConfig = {}): Promise<T> {
  const {
    params,
    timeout = 30000,
    retries = 0,
    signal: externalSignal,
    ...fetchConfig
  } = config;

  const env = getEnv();
  const baseUrl = env.VITE_API_URL.replace(/\/$/, '');
  let resolvedUrl: string;
  if (/^https?:\/\//i.test(url)) {
    resolvedUrl = url;
  } else {
    const cleanUrl = url.startsWith('/') ? url : `/${url}`;
    if (baseUrl.endsWith('/api') && cleanUrl.startsWith('/api/')) {
      resolvedUrl = `${baseUrl}${cleanUrl.slice(4)}`;
    } else {
      resolvedUrl = `${baseUrl}${cleanUrl}`;
    }
  }
  const fullUrl = new URL(resolvedUrl, typeof window !== 'undefined' ? window.location.origin : undefined);

  if (params) {
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null) {
        fullUrl.searchParams.append(key, String(value));
      }
    });
  }

  // Apply request interceptors
  let finalConfig: RequestConfig = { ...fetchConfig, signal: externalSignal };
  for (const interceptor of requestInterceptors) {
    finalConfig = await interceptor(finalConfig);
  }

  let lastError: Error;

  for (let attempt = 0; attempt <= retries; attempt++) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeout);

    // Combine external signal with timeout signal
    const signal = externalSignal
      ? AbortSignal.any([externalSignal, controller.signal])
      : controller.signal;

    try {
      const response = await fetch(fullUrl.toString(), {
        ...finalConfig,
        signal,
      });

      clearTimeout(timeoutId);

      // Apply response interceptors
      let finalResponse = response;
      for (const interceptor of responseInterceptors) {
        finalResponse = await interceptor(finalResponse);
      }

      // Handle empty responses
      if (response.status === 204 || response.headers.get('content-length') === '0') {
        return undefined as T;
      }

      return (await finalResponse.json()) as T;
    } catch (error) {
      clearTimeout(timeoutId);
      const err = error as Error;
      lastError = err;

      // Don't retry on abort or client errors (4xx)
      if (error instanceof DOMException && error.name === 'AbortError') {
        throw new TimeoutError(timeout);
      }
      if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
        throw error;
      }

      // Apply error interceptors
      let finalError = err;
      for (const interceptor of errorInterceptors) {
        finalError = await interceptor(finalError);
      }

      if (attempt < retries) {
        // Exponential backoff with jitter
        const delay = Math.min(1000 * Math.pow(2, attempt) + Math.random() * 1000, 10000);
        await new Promise((resolve) => setTimeout(resolve, delay));
        continue;
      }
      throw finalError;
    }
  }

  throw lastError!;
}

// HTTP methods
export const api = {
  get: <T>(url: string, config?: RequestConfig) => request<T>(url, { ...config, method: 'GET' }),

  post: <T>(url: string, data?: unknown, config?: RequestConfig) =>
    request<T>(url, { ...config, method: 'POST', body: JSON.stringify(data) }),

  put: <T>(url: string, data?: unknown, config?: RequestConfig) =>
    request<T>(url, { ...config, method: 'PUT', body: JSON.stringify(data) }),

  patch: <T>(url: string, data?: unknown, config?: RequestConfig) =>
    request<T>(url, { ...config, method: 'PATCH', body: JSON.stringify(data) }),

  delete: <T>(url: string, config?: RequestConfig) =>
    request<T>(url, { ...config, method: 'DELETE' }),
};

// React Query helpers
export function createQueryOptions<T>(key: readonly unknown[], url: string, config?: RequestConfig) {
  return {
    queryKey: key,
    queryFn: () => request<T>(url, config),
  };
}

export function createQueryOptionsWithSelect<T, TSelected = T>(key: readonly unknown[], url: string, config?: RequestConfig & { select?: (data: T) => TSelected }) {
  const { select, ...restConfig } = config || {};
  return {
    queryKey: key,
    queryFn: () => api.get<T>(url, restConfig),
    select: select,
  };
}

export function createMutationOptions<TData, TVariables>(
  url: string,
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE' = 'POST'
) {
  return {
    mutationFn: (variables: TVariables) => api[method.toLowerCase() as keyof typeof api]<TData>(url, variables as unknown as RequestConfig),
  };
}