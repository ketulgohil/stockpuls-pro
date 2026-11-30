
/**
 * @deprecated Use `@/api/websocket` instead
 * This file is kept for backward compatibility only.
 * New code should use the centralized WebSocket manager in `@/api/websocket`.
 */

import { useEffect, useRef, useState, useCallback } from 'react';
import { useAppStore } from '@/stores/useAppStore';

interface WebSocketMessage {
  type: string;
  symbol?: string;
  data?: unknown;
  quotes?: Record<string, unknown>;
  candles?: Record<string, unknown[]>;
  message?: string;
  timestamp?: number;
  [key: string]: unknown;
}

interface UseWebSocketOptions {
  url: string;
  onMessage?: (message: WebSocketMessage) => void;
  onOpen?: () => void;
  onClose?: () => void;
  onError?: (error: Event) => void;
  reconnect?: boolean;
  reconnectInterval?: number;
  maxReconnectAttempts?: number;
}

/**
 * Legacy hook - use `@/api/websocket` for new code
 * Added exponential backoff with jitter for reconnection
 */
export function useWebSocket({
  url,
  onMessage,
  onOpen,
  onClose,
  onError,
  reconnect = true,
  reconnectInterval = 3000,
  maxReconnectAttempts = 10,
}: UseWebSocketOptions) {
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectAttemptsRef = useRef(0);
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [isConnected, setIsConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<WebSocketMessage | null>(null);

  const { setWsStatus, setWsLatency } = useAppStore();

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return;

    try {
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        console.log('[WS] Connected:', url);
        setIsConnected(true);
        reconnectAttemptsRef.current = 0;
        setWsStatus('connected');
        onOpen?.();
      };

      ws.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          setLastMessage(message);
          onMessage?.(message);
        } catch (err) {
          console.error('[WS] Parse error:', err);
        }
      };

      ws.onclose = (event) => {
        console.log('[WS] Disconnected:', event.code, event.reason);
        setIsConnected(false);
        setWsStatus('disconnected');
        onClose?.();

        if (reconnect && reconnectAttemptsRef.current < maxReconnectAttempts) {
          reconnectAttemptsRef.current++;
          // Exponential backoff with jitter
          const delay = Math.min(
            reconnectInterval * Math.pow(2, reconnectAttemptsRef.current - 1) + Math.random() * 1000,
            30000
          );
          console.log(`[WS] Reconnecting in ${Math.round(delay)}ms (attempt ${reconnectAttemptsRef.current}/${maxReconnectAttempts})`);
          setWsStatus('connecting');
          reconnectTimeoutRef.current = setTimeout(() => {
            connect();
          }, delay);
        }
      };

      ws.onerror = (error) => {
        console.error('[WS] Error:', error);
        setWsStatus('error');
        onError?.(error);
      };
    } catch (err) {
      console.error('[WS] Connection failed:', err);
      setWsStatus('error');
    }
  }, [url, onMessage, onOpen, onClose, onError, reconnect, reconnectInterval, maxReconnectAttempts, setWsStatus]);

  const disconnect = useCallback(() => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }
    if (wsRef.current) {
      wsRef.current.close(1000, 'Client disconnect');
      wsRef.current = null;
    }
    setIsConnected(false);
    setWsStatus('disconnected');
  }, [setWsStatus]);

  const send = useCallback((message: WebSocketMessage) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(message));
      return true;
    }
    return false;
  }, []);

  // Measure latency
  const measureLatency = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      const start = performance.now();
      wsRef.current.send(JSON.stringify({ type: 'ping', timestamp: start }));

      const handlePong = (event: MessageEvent) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === 'pong' && msg.timestamp) {
            const latency = Math.round(performance.now() - msg.timestamp);
            setWsLatency(latency);
            wsRef.current?.removeEventListener('message', handlePong);
          }
        } catch {
          // Ignore parse errors for pong messages
        }
      };

      wsRef.current.addEventListener('message', handlePong);

      // Timeout after 2s
      setTimeout(() => {
        wsRef.current?.removeEventListener('message', handlePong);
      }, 2000);
    }
  }, [setWsLatency]);

  // Auto-connect on mount
  useEffect(() => {
    connect();
    return () => disconnect();
  }, [connect, disconnect]);

  // Periodic latency check
  useEffect(() => {
    if (!isConnected) return;
    const interval = setInterval(measureLatency, 10000);
    return () => clearInterval(interval);
  }, [isConnected, measureLatency]);

  return {
    isConnected,
    lastMessage,
    send,
    connect,
    disconnect,
    measureLatency,
  };
}

// Specialized hook for market data
export function useMarketWebSocket(symbols: string[]) {
  const [quotes, setQuotes] = useState<Record<string, unknown>>({});
  const [candles, setCandles] = useState<Record<string, unknown[]>>({});

  const wsUrl = `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}/ws/market`;

  const handleMessage = useCallback((message: WebSocketMessage) => {
    switch (message.type) {
      case 'quote':
        if (message.symbol && message.data) {
          const sym: string = message.symbol;
          setQuotes(prev => ({ ...prev, [sym]: message.data }));
        }
        break;
      case 'candle':
        if (message.symbol && message.data) {
          const sym: string = message.symbol;
          setCandles(prev => ({
            ...prev,
            [sym]: [...((prev[sym] as unknown[]) || []), message.data].slice(-500)
          }));
        }
        break;
      case 'snapshot':
        if (message.quotes) {
          setQuotes(message.quotes as Record<string, unknown>);
        }
        if (message.candles) {
          setCandles(message.candles as Record<string, unknown[]>);
        }
        break;
    }
  }, []);

  const { send, isConnected } = useWebSocket({
    url: wsUrl,
    onMessage: handleMessage,
    onOpen: () => {
      // Subscribe to symbols
      symbols.forEach(sym => {
        send({ type: 'subscribe', symbol: sym });
      });
    },
  });

  // Resubscribe when symbols change
  useEffect(() => {
    if (!isConnected) return;
    symbols.forEach(sym => {
      send({ type: 'subscribe', symbol: sym });
    });
    return () => {
      symbols.forEach(sym => {
        send({ type: 'unsubscribe', symbol: sym });
      });
    };
  }, [symbols, send, isConnected]);

  return { quotes, candles, isConnected };
}

// Chart-specific hook with candlestick data
export function useChartData(symbol: string, timeframe: string = '15m') {
  const [candles, setCandles] = useState<unknown[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Ref to track if we've already set loading to false
  const isLoadingRef = useRef(true);

  const wsUrl = `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}/ws/chart`;

  // Use refs for symbol/timeframe to avoid recreating handleMessage
  const symbolRef = useRef(symbol);
  const timeframeRef = useRef(timeframe);
  symbolRef.current = symbol;
  timeframeRef.current = timeframe;

  // Reset loading ref when symbol/timeframe changes
  useEffect(() => {
    isLoadingRef.current = true;
    setIsLoading(true);
    setError(null);
  }, [symbol, timeframe]);

  const handleMessage = useCallback((message: WebSocketMessage) => {
    const currentSymbol = symbolRef.current;
    if (message.type === 'candle' && message.symbol === currentSymbol && message.data) {
      const candleData = message.data as { time: number | string };
      setCandles(prev => {
        const exists = prev.find(c => (c as { time: number | string }).time === candleData.time);
        if (exists) {
          return prev.map(c => (c as { time: number | string }).time === candleData.time ? message.data : c);
        }
        return [...prev, message.data].slice(-500);
      });
      // Only set loading false once - use ref to track
      if (isLoadingRef.current) {
        setIsLoading(false);
        isLoadingRef.current = false;
      }
    } else if (message.type === 'snapshot' && message.symbol === currentSymbol) {
      setCandles((message.data as unknown[]) || []);
      if (isLoadingRef.current) {
        setIsLoading(false);
        isLoadingRef.current = false;
      }
    } else if (message.type === 'error' && message.symbol === currentSymbol) {
      setError(message.message as string);
      if (isLoadingRef.current) {
        setIsLoading(false);
        isLoadingRef.current = false;
      }
    }
  }, []); // No dependencies - uses refs

  const { send, isConnected } = useWebSocket({
    url: wsUrl,
    onMessage: handleMessage,
    onOpen: () => {
      send({ type: 'subscribe', symbol, timeframe });
    },
  });

  // Only resubscribe when symbol/timeframe actually change - avoid duplicate subscriptions
  useEffect(() => {
    if (!isConnected) return;
    send({ type: 'subscribe', symbol, timeframe });
    return () => {
      send({ type: 'unsubscribe', symbol, timeframe });
    };
  }, [symbol, timeframe, send, isConnected]);

  return { candles, isLoading, error, isConnected };
}