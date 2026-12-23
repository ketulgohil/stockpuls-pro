import { getEnv } from '@/api/client';

/**
 * Resolve the WebSocket base URL.
 *
 * Supports both absolute values (`ws://localhost:8000/ws`) and same-origin
 * relative values (`/ws`). Relative values are resolved against the current
 * page origin so the app also works behind nginx or any custom host.
 */
export function resolveWsUrl(path = ''): string {
  const configured = getEnv().VITE_WS_URL.replace(/\/$/, '');
  const base = configured.startsWith('/')
    ? `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}${configured}`
    : configured.replace(/^http/, 'ws');
  return `${base}${path}`;
}
