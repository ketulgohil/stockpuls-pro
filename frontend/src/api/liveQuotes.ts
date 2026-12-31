import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import { resolveWsUrl } from '@/lib/wsUrl';

export const MARKET_INDEX_LABELS: Record<string, string> = {
  '^NSEI': 'NIFTY 50', '^BSESN': 'SENSEX', '^NSEBANK': 'NIFTY BANK',
  '^CNXIT': 'NIFTY IT', '^NSEMDCP50': 'NIFTY MIDCAP', '^INDIAVIX': 'INDIA VIX',
};

export interface LiveQuote {
  price: number;
  change: number;
  changePercent: number;
  timestamp?: string;
  tradeTimestamp?: string | null;
  receivedAt?: number;
  dayHigh?: number;
  dayLow?: number;
  open?: number;
  previousClose?: number;
  volume?: number;
  vwap?: number;
  sector?: string;
}

export function useLiveQuotes(symbols: readonly string[], streaming = false) {
  const client = useQueryClient();
  const keys = Array.from(new Set(symbols.map(symbol => symbol.trim().toUpperCase()).filter(Boolean))).sort();
  const subscription = keys.join(',');
  const [stream, setStream] = useState({ subscription: '', healthy: false, version: 0 });
  const streamingNow = streaming && stream.subscription === subscription && stream.healthy;
  const reconnectVersion = stream.subscription === subscription ? stream.version : 0;

  useEffect(() => {
    if (!streaming || !subscription) return;
    const requested = subscription.split(',');
    const queryKey = ['live-quotes', requested];
    let socket: WebSocket | undefined;
    let retry: number | undefined;
    let received = 0;
    let closed = false;
    let alive = false;
    let previouslyHealthy = false;
    const setHealth = (healthy: boolean) => {
      if (healthy === alive) return;
      alive = healthy;
      const reconnected = healthy && previouslyHealthy;
      previouslyHealthy ||= healthy;
      setStream(previous => ({
        subscription, healthy, version: previous.subscription === subscription ? previous.version + Number(reconnected) : 0,
      }));
    };
    const connect = () => {
      if (closed) return;
      received = Date.now();
      try {
        socket = new WebSocket(resolveWsUrl('/live-prices'));
      } catch {
        retry = window.setTimeout(connect, 10000);
        return;
      }
      socket.onopen = () => socket?.send(JSON.stringify({ symbols: requested }));
      socket.onmessage = event => {
        try {
          const frame = JSON.parse(String(event.data)) as { prices?: Record<string, LiveQuote> };
          const rows = Object.fromEntries(Object.entries(frame.prices ?? {}).filter(([symbol, quote]) =>
            requested.includes(symbol) && Number.isFinite(quote?.price) && quote.price > 0
          ));
          if (!Object.keys(rows).length) return;
          received = Date.now();
          client.setQueryData<Record<string, LiveQuote>>(queryKey, previous => {
            const next = { ...previous };
            for (const [symbol, quote] of Object.entries(rows)) {
              const before = Date.parse(previous?.[symbol]?.timestamp ?? '');
              const after = Date.parse(quote.timestamp ?? '');
              if (!(Number.isFinite(before) && Number.isFinite(after) && after < before)) next[symbol] = { ...previous?.[symbol], ...quote, receivedAt: received };
            }
            return next;
          });
          // A partial frame still needs the REST fallback for missing symbols.
          setHealth(requested.every(symbol => Object.hasOwn(rows, symbol)));
        } catch { /* Ignore malformed frames and let REST continue. */ }
      };
      socket.onclose = () => {
        if (closed) return;
        setHealth(false);
        retry = window.setTimeout(connect, 5000);
      };
    };
    connect();
    const watchdog = window.setInterval(() => {
      if (Date.now() - received <= 12000) return;
      setHealth(false);
      if (socket?.readyState === WebSocket.OPEN || socket?.readyState === WebSocket.CONNECTING) socket.close();
    }, 3000);
    return () => {
      closed = true;
      window.clearInterval(watchdog);
      window.clearTimeout(retry);
      if (socket) {
        socket.onopen = socket.onmessage = socket.onclose = null;
        socket.close();
      }
    };
  }, [client, streaming, subscription]);

  const query = useQuery({
    queryKey: ['live-quotes', keys],
    queryFn: async ({ signal }) => {
      const response = await api.get<{ prices: Record<string, LiveQuote> }>('/market/quotes', {
        params: { symbols: subscription }, signal, timeout: 8000,
      });
      const previous = client.getQueryData<Record<string, LiveQuote>>(['live-quotes', keys]) ?? {};
      const receivedAt = Date.now();
      const quotes = Object.fromEntries(Object.entries(response.prices).flatMap(([symbol, quote]) => {
        if (!(quote.price > 0)) return [];
        const before = Date.parse(previous[symbol]?.timestamp ?? '');
        const after = Date.parse(quote.timestamp ?? '');
        return [[symbol, Number.isFinite(before) && Number.isFinite(after) && after < before ? previous[symbol] : { ...previous[symbol], ...quote, receivedAt }]];
      })) as Record<string, LiveQuote>;
      if (!Object.keys(quotes).length) throw new Error('No quotes are available');
      return quotes;
    },
    enabled: keys.length > 0,
    refetchInterval: streamingNow ? false : 5000,
    staleTime: 4000,
    retry: false,
  });
  return { ...query, streaming: streamingNow, reconnectVersion };
}

export const formatQuotePrice = (value: number | null | undefined) =>
  !Number.isFinite(value) || value == null ? '—' : `₹${value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export const formatQuoteChange = (value: number | null | undefined) =>
  !Number.isFinite(value) || value == null ? '—' : `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;
