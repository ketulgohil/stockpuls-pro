import type { QueryClientConfig } from '@tanstack/react-query';
import { ApiError } from './client';

export function createQueryClientConfig(): QueryClientConfig {
  return {
    defaultOptions: {
      queries: {
        staleTime: 600_000,
        refetchInterval: false,
        refetchIntervalInBackground: false,
        retry: (failureCount, error) => {
          if (error instanceof Response && error.status >= 400 && error.status < 500) {
            return false;
          }
          if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
            return false;
          }
          return failureCount < 1;
        },
        refetchOnWindowFocus: false,
        refetchOnReconnect: 'always',
      },
      mutations: {
        retry: 0,
      },
    },
  };
}
