import "@fontsource-variable/instrument-sans";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-600.css";
import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ReactQueryDevtools } from '@tanstack/react-query-devtools';
import App from './App';
import './styles/globals.css';
import { getEnv, setSessionToken } from '@/api/client';

// Hydrate shared StockPulse API key before the first query fires
if (typeof window !== 'undefined') {
  try {
    const savedToken = localStorage.getItem('auth_token')?.trim();
    if (savedToken) setSessionToken(savedToken);
  } catch {
    // Ignore storage access errors
  }
}

// Validate environment variables on startup
const env = getEnv();
console.log('[App] Environment:', env.VITE_APP_ENV);
console.log('[App] API URL:', env.VITE_API_URL);
console.log('[App] WS URL:', env.VITE_WS_URL);

// Configure React Query
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5 minutes
      retry: (failureCount, error) => {
        // Don't retry on 4xx errors
        if (error instanceof Response && error.status >= 400 && error.status < 500) {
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
});

// Global error handler for unhandled promise rejections
if (typeof window !== 'undefined') {
  window.addEventListener('unhandledrejection', (event) => {
    console.error('[App] Unhandled Promise Rejection:', event.reason);
    // Prevent default browser behavior
    event.preventDefault();
  });

  window.addEventListener('error', (event) => {
    console.error('[App] Global Error:', event.error);
  });
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
      {/* React Query DevTools - only in development */}
      {env.VITE_APP_ENV === 'development' && <ReactQueryDevtools initialIsOpen={false} />}
    </QueryClientProvider>
  </React.StrictMode>
);