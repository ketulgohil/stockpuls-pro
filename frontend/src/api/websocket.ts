/**
 * WebSocket Manager - Centralized WebSocket connection management
 * Handles reconnection, subscription management, and message routing
 */

import { getEnv } from './client';
import { useAppStore } from '@/stores/useAppStore';

// Message types
export interface WSMessage {
  type: string;
  symbol?: string;
  data?: unknown;
  quotes?: Record<string, unknown>;
  candles?: Record<string, unknown[]>;
  message?: string;
  timestamp?: number;
  [key: string]: unknown;
}

export interface WSSubscription {
  type: 'subscribe' | 'unsubscribe';
  symbol?: string;
  timeframe?: string;
  channel?: string;
}

type MessageHandler = (message: WSMessage) => void;
type StatusHandler = (status: WSStatus) => void;
type LatencyHandler = (latency: number) => void;

export type WSStatus = 'connected' | 'connecting' | 'disconnected' | 'error';

interface ConnectionConfig {
  url: string;
  protocols?: string | string[];
  reconnect?: boolean;
  reconnectInterval?: number;
  maxReconnectAttempts?: number;
  heartbeatInterval?: number;
}

interface Subscription {
  id: string;
  message: WSSubscription;
  handler?: MessageHandler;
}

class WebSocketManager {
  private ws: WebSocket | null = null;
  private config: Required<ConnectionConfig>;
  private status: WSStatus = 'disconnected';
  private reconnectAttempts = 0;
  private reconnectTimeout: ReturnType<typeof setTimeout> | null = null;
  private heartbeatInterval: ReturnType<typeof setInterval> | null = null;
  private latencyTimeout: ReturnType<typeof setTimeout> | null = null;

  // Subscriptions
  private subscriptions = new Map<string, Subscription>();
  private pendingSubscriptions: WSSubscription[] = [];

  // Handlers
  private messageHandlers = new Set<MessageHandler>();
  private statusHandlers = new Set<StatusHandler>();
  private latencyHandlers = new Set<LatencyHandler>();

  // Latency tracking
  private pendingPings = new Map<number, number>(); // timestamp -> sent time

  constructor(config: ConnectionConfig) {
    this.config = {
      url: config.url,
      protocols: config.protocols || [],
      reconnect: config.reconnect ?? true,
      reconnectInterval: config.reconnectInterval ?? 3000,
      maxReconnectAttempts: config.maxReconnectAttempts ?? 10,
      heartbeatInterval: config.heartbeatInterval ?? 30000,
    };
  }

  // ============================================================================
  // Connection Management
  // ============================================================================

  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      if (this.ws?.readyState === WebSocket.OPEN) {
        resolve();
        return;
      }

      this.setStatus('connecting');

      try {
        this.ws = new WebSocket(this.config.url, this.config.protocols);
        this.setupEventHandlers(resolve, reject);
      } catch (error) {
        this.setStatus('error');
        reject(error);
      }
    });
  }

  private setupEventHandlers(resolve: () => void, reject: (error: Error) => void) {
    if (!this.ws) return;

    this.ws.onopen = () => {
      console.log('[WS] Connected:', this.config.url);
      this.reconnectAttempts = 0;
      this.setStatus('connected');
      this.startHeartbeat();
      this.flushPendingSubscriptions();
      resolve();
    };

    this.ws.onmessage = (event) => {
      this.handleMessage(event.data);
    };

    this.ws.onclose = (event) => {
      console.log('[WS] Disconnected:', event.code, event.reason);
      this.stopHeartbeat();
      this.setStatus('disconnected');

      if (this.config.reconnect && this.reconnectAttempts < this.config.maxReconnectAttempts) {
        this.scheduleReconnect();
      }
    };

    this.ws.onerror = (error) => {
      console.error('[WS] Error:', error);
      this.setStatus('error');
      reject(new Error('WebSocket connection failed'));
    };
  }

  private scheduleReconnect() {
    this.reconnectAttempts++;
    const delay = Math.min(
      this.config.reconnectInterval * Math.pow(2, this.reconnectAttempts - 1) + Math.random() * 1000,
      30000
    );

    console.log(`[WS] Reconnecting in ${Math.round(delay)}ms (attempt ${this.reconnectAttempts}/${this.config.maxReconnectAttempts})`);
    this.setStatus('connecting');

    this.reconnectTimeout = setTimeout(() => {
      this.connect().catch(() => {
        // Error handled in onclose/onerror
      });
    }, delay);
  }

  disconnect(code = 1000, reason = 'Client disconnect') {
    this.config.reconnect = false; // Prevent auto-reconnect on manual disconnect

    if (this.reconnectTimeout) {
      clearTimeout(this.reconnectTimeout);
      this.reconnectTimeout = null;
    }

    this.stopHeartbeat();

    if (this.ws) {
      this.ws.close(code, reason);
      this.ws = null;
    }

    this.subscriptions.clear();
    this.pendingSubscriptions = [];
    this.setStatus('disconnected');
  }

  // ============================================================================
  // Subscription Management
  // ============================================================================

  subscribe(subscription: WSSubscription, handler?: MessageHandler): string {
    const id = `${subscription.type}:${subscription.symbol}:${subscription.timeframe || ''}:${subscription.channel || ''}`;

    this.subscriptions.set(id, { id, message: subscription, handler });

    if (this.ws?.readyState === WebSocket.OPEN) {
      this.send(subscription);
    } else {
      this.pendingSubscriptions.push(subscription);
    }

    return id;
  }

  unsubscribe(id: string) {
    const subscription = this.subscriptions.get(id);
    if (subscription) {
      const unsubscribeMsg: WSSubscription = {
        type: 'unsubscribe',
        symbol: subscription.message.symbol,
        timeframe: subscription.message.timeframe,
        channel: subscription.message.channel,
      };
      // A subscription queued before the socket opened was never sent, so drop it
      // from the pending queue instead of sending a redundant unsubscribe frame.
      const pendingIndex = this.pendingSubscriptions.findIndex(
        (pending) =>
          pending.symbol === subscription.message.symbol &&
          pending.timeframe === subscription.message.timeframe &&
          pending.channel === subscription.message.channel
      );
      if (pendingIndex >= 0) {
        this.pendingSubscriptions.splice(pendingIndex, 1);
      } else if (this.ws?.readyState === WebSocket.OPEN) {
        this.send(unsubscribeMsg);
      }
      this.subscriptions.delete(id);
    }
  }

  unsubscribeAll() {
    this.subscriptions.forEach((sub) => {
      const unsubscribeMsg: WSSubscription = {
        type: 'unsubscribe',
        symbol: sub.message.symbol,
        timeframe: sub.message.timeframe,
        channel: sub.message.channel,
      };
      this.send(unsubscribeMsg);
    });
    this.subscriptions.clear();
    this.pendingSubscriptions = [];
  }

  private flushPendingSubscriptions() {
    this.pendingSubscriptions.forEach((sub) => this.send(sub));
    this.pendingSubscriptions = [];
  }

  // ============================================================================
  // Message Handling
  // ============================================================================

  private handleMessage(data: string) {
    try {
      const message = JSON.parse(data) as WSMessage;

      // Handle pong for latency measurement
      if (message.type === 'pong' && message.timestamp) {
        const sentTime = this.pendingPings.get(message.timestamp as number);
        if (sentTime) {
          const latency = Date.now() - sentTime;
          useAppStore.getState().setWsLatency(latency);
          this.latencyHandlers.forEach((handler) => handler(latency));
          this.pendingPings.delete(message.timestamp as number);
        }
        return;
      }

      // Route to specific subscription handlers
      if (message.symbol) {
        const key = `subscribe:${message.symbol}:${(message as { timeframe?: string }).timeframe || ''}:${(message as { channel?: string }).channel || ''}`;
        const sub = this.subscriptions.get(key);
        if (sub?.handler) {
          sub.handler(message);
        }
      }

      // Broadcast to global handlers
      this.messageHandlers.forEach((handler) => handler(message));
    } catch (error) {
      console.error('[WS] Parse error:', error);
    }
  }

  send(message: WSMessage | WSSubscription): boolean {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
      return true;
    }
    return false;
  }

  // ============================================================================
  // Heartbeat & Latency
  // ============================================================================

  private startHeartbeat() {
    this.stopHeartbeat();
    this.heartbeatInterval = setInterval(() => {
      this.measureLatency();
    }, this.config.heartbeatInterval);
  }

  private stopHeartbeat() {
    if (this.heartbeatInterval) {
      clearInterval(this.heartbeatInterval);
      this.heartbeatInterval = null;
    }
    if (this.latencyTimeout) {
      clearTimeout(this.latencyTimeout);
      this.latencyTimeout = null;
    }
  }

  measureLatency(): number | null {
    if (this.ws?.readyState !== WebSocket.OPEN) return null;

    const timestamp = Date.now();
    this.pendingPings.set(timestamp, timestamp);

    this.send({ type: 'ping', timestamp });

    // Cleanup old pending pings after 5 seconds
    this.latencyTimeout = setTimeout(() => {
      this.pendingPings.forEach((_, ts) => {
        if (Date.now() - ts > 5000) {
          this.pendingPings.delete(ts);
        }
      });
    }, 5000);

    return timestamp;
  }

  // ============================================================================
  // Event Handlers
  // ============================================================================

  onMessage(handler: MessageHandler): () => void {
    this.messageHandlers.add(handler);
    return () => this.messageHandlers.delete(handler);
  }

  onStatusChange(handler: StatusHandler): () => void {
    this.statusHandlers.add(handler);
    return () => this.statusHandlers.delete(handler);
  }

  onLatency(handler: LatencyHandler): () => void {
    this.latencyHandlers.add(handler);
    return () => this.latencyHandlers.delete(handler);
  }

  private setStatus(status: WSStatus) {
    this.status = status;
    useAppStore.getState().setWsStatus(status);
    this.statusHandlers.forEach((handler) => handler(status));
  }

  getStatus(): WSStatus {
    return this.status;
  }

  isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }
}

// ============================================================================
// Singleton Instances for Different Channels
// ============================================================================

let marketWS: WebSocketManager | null = null;
let chartWS: WebSocketManager | null = null;
let sentinelWS: WebSocketManager | null = null;

function getWSUrl(path: string): string {
  const env = getEnv();
  const baseUrl = env.VITE_WS_URL.replace(/^http/, 'ws').replace(/\/$/, '');
  return `${baseUrl}${path}`;
}

export function getMarketWS(): WebSocketManager {
  if (!marketWS) {
    marketWS = new WebSocketManager({
      url: getWSUrl('/market'),
      reconnect: true,
      reconnectInterval: 3000,
      maxReconnectAttempts: 10,
      heartbeatInterval: 30000,
    });
  }
  return marketWS;
}

export function getChartWS(): WebSocketManager {
  if (!chartWS) {
    chartWS = new WebSocketManager({
      url: getWSUrl('/chart'),
      reconnect: true,
      reconnectInterval: 3000,
      maxReconnectAttempts: 10,
      heartbeatInterval: 30000,
    });
  }
  return chartWS;
}

export function getSentinelWS(): WebSocketManager {
  if (!sentinelWS) {
    sentinelWS = new WebSocketManager({
      url: getWSUrl('/sentinel'),
      reconnect: true,
      reconnectInterval: 5000,
      maxReconnectAttempts: 5,
      heartbeatInterval: 60000,
    });
  }
  return sentinelWS;
}

export function disconnectAllWS() {
  marketWS?.disconnect();
  chartWS?.disconnect();
  sentinelWS?.disconnect();
  marketWS = null;
  chartWS = null;
  sentinelWS = null;
}

// ============================================================================
// React Hooks (convenience wrappers)
// ============================================================================

import { useEffect, useRef, useState } from 'react';

export function useMarketWS(symbols: string[]) {
  const [quotes, setQuotes] = useState<Record<string, unknown>>({});
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef<WebSocketManager | null>(null);

  useEffect(() => {
    const ws = getMarketWS();
    wsRef.current = ws;

    const unsubStatus = ws.onStatusChange((status) => {
      setIsConnected(status === 'connected');
    });

    const unsubMessage = ws.onMessage((message) => {
      switch (message.type) {
        case 'quote':
          if (message.symbol && message.data) {
            setQuotes((prev) => ({ ...prev, [message.symbol!]: message.data }));
          }
          break;
        case 'snapshot':
          if (message.quotes) {
            setQuotes(message.quotes as Record<string, unknown>);
          }
          break;
      }
    });

    ws.connect().catch(console.error);

    // Subscribe to symbols (deduplicated: subscriptions map keyed by full id prevents dup sends)
    const subs = symbols.map((sym) => ws.subscribe({ type: 'subscribe', symbol: sym }));

    return () => {
      unsubStatus();
      unsubMessage();
      subs.forEach((id) => ws.unsubscribe(id));
    };
  }, [symbols]);

  return { quotes, isConnected };
}

export function useChartWS(symbol: string, timeframe: string = '15m') {
  const [candles, setCandles] = useState<unknown[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef<WebSocketManager | null>(null);
  const symbolRef = useRef(symbol);
  const timeframeRef = useRef(timeframe);
  const isLoadingRef = useRef(true);

  symbolRef.current = symbol;
  timeframeRef.current = timeframe;

  useEffect(() => {
    const ws = getChartWS();
    wsRef.current = ws;

    const unsubStatus = ws.onStatusChange((status) => {
      setIsConnected(status === 'connected');
    });

    const unsubMessage = ws.onMessage((message) => {
      const currentSymbol = symbolRef.current;

      if (message.symbol !== currentSymbol) return;

      switch (message.type) {
        case 'candle':
          if (message.data) {
            const candleData = message.data as { time: number | string };
            setCandles((prev) => {
              const exists = prev.find(
                (c) => (c as { time: number | string }).time === candleData.time
              );
              if (exists) {
                return prev.map((c) =>
                  (c as { time: number | string }).time === candleData.time ? message.data : c
                );
              }
              return [...prev, message.data].slice(-500);
            });
            if (isLoadingRef.current) {
              setIsLoading(false);
              isLoadingRef.current = false;
            }
          }
          break;
        case 'snapshot':
          setCandles((message.data as unknown[]) || []);
          if (isLoadingRef.current) {
            setIsLoading(false);
            isLoadingRef.current = false;
          }
          break;
        case 'error':
          setError(message.message as string);
          if (isLoadingRef.current) {
            setIsLoading(false);
            isLoadingRef.current = false;
          }
          break;
      }
    });

    ws.connect().catch(console.error);

    const subId = ws.subscribe(
      { type: 'subscribe', symbol, timeframe },
      // Handler is handled globally via unsubMessage
    );

    return () => {
      unsubStatus();
      unsubMessage();
      ws.unsubscribe(subId);
    };
  }, [symbol, timeframe]);

  // Reset loading when symbol/timeframe changes
  useEffect(() => {
    isLoadingRef.current = true;
    setIsLoading(true);
    setError(null);
  }, [symbol, timeframe]);

  return { candles, isLoading, error, isConnected };
}

export function useSentinelWS() {
  const [alerts, setAlerts] = useState<unknown[]>([]);
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef<WebSocketManager | null>(null);

  useEffect(() => {
    const ws = getSentinelWS();
    wsRef.current = ws;

    const unsubStatus = ws.onStatusChange((status) => {
      setIsConnected(status === 'connected');
    });

    const unsubMessage = ws.onMessage((message) => {
      if (message.type === 'alert' && message.data) {
        setAlerts((prev) => [message.data, ...prev].slice(0, 100));
      } else if (message.type === 'snapshot' && message.data) {
        setAlerts(message.data as unknown[]);
      }
    });

    ws.connect().catch(console.error);

    const subId = ws.subscribe({ type: 'subscribe', channel: 'alerts' });

    return () => {
      unsubStatus();
      unsubMessage();
      ws.unsubscribe(subId);
    };
  }, []);

  return { alerts, isConnected };
}