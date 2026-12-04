import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getChartWS } from './websocket';

class FakeWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;

  static instances: FakeWebSocket[] = [];

  readyState = FakeWebSocket.CONNECTING;
  sent: string[] = [];
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;

  constructor(public url: string, public protocols?: string | string[]) {
    FakeWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  open() {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.(new Event('open'));
  }

  close(code = 1000, reason = '') {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code, reason } as CloseEvent);
  }
}

describe('websocket manager', () => {
  beforeEach(() => {
    FakeWebSocket.instances = [];
    vi.stubGlobal('WebSocket', FakeWebSocket);
  });

  afterEach(() => {
    getChartWS().disconnect();
    vi.unstubAllGlobals();
  });

  it('drops a subscription cancelled before the socket opens', async () => {
    const ws = getChartWS();
    const connected = ws.connect();
    const socket = FakeWebSocket.instances.at(-1)!;

    const id = ws.subscribe({ type: 'subscribe', symbol: 'TCS', timeframe: '15m' });
    ws.unsubscribe(id);

    socket.open();
    await connected;

    const frames = socket.sent.map((frame) => JSON.parse(frame));
    expect(frames).toHaveLength(0);
  });

  it('sends subscribe frames immediately once the socket is open', async () => {
    const ws = getChartWS();
    const connected = ws.connect();
    const socket = FakeWebSocket.instances.at(-1)!;
    socket.open();
    await connected;

    ws.subscribe({ type: 'subscribe', symbol: 'INFY', timeframe: '5m', channel: 'quotes' });

    expect(socket.sent).toHaveLength(1);
    expect(JSON.parse(socket.sent[0])).toMatchObject({
      type: 'subscribe',
      symbol: 'INFY',
      timeframe: '5m',
      channel: 'quotes',
    });
  });

  it('flushes pending subscriptions on reconnect', async () => {
    const ws = getChartWS();
    const connected = ws.connect();
    const socket = FakeWebSocket.instances.at(-1)!;

    ws.subscribe({ type: 'subscribe', symbol: 'SBIN', timeframe: '1m' });
    socket.open();
    await connected;

    expect(socket.sent).toHaveLength(1);
    expect(JSON.parse(socket.sent[0])).toMatchObject({ symbol: 'SBIN', timeframe: '1m' });
  });
});
