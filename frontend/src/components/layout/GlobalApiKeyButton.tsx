import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useQueryClient } from '@tanstack/react-query';
import { KeyRound, X } from 'lucide-react';
import { api, ApiError, clearSessionToken, setSessionToken } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Tooltip } from '@/components/ui/tooltip';
import { cn } from '@/components/ui/cn';

const AUTH_CHANGED_EVENT = 'stockpulse-auth-changed';
const OPEN_MODAL_EVENT = 'stockpulse-open-api-key-modal';

function hasStoredKey(): boolean {
  try {
    return Boolean(localStorage.getItem('auth_token')?.trim());
  } catch {
    return false;
  }
}

export function openGlobalApiKeyModal() {
  window.dispatchEvent(new Event(OPEN_MODAL_EVENT));
}

export function notifyAuthTokenChanged() {
  window.dispatchEvent(new Event(AUTH_CHANGED_EVENT));
}

export function GlobalApiKeyButton() {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [connected, setConnected] = useState(hasStoredKey);
  const [key, setKey] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const sync = () => setConnected(hasStoredKey());
    const openHandler = () => {
      setError('');
      setOpen(true);
    };
    window.addEventListener('storage', sync);
    window.addEventListener(AUTH_CHANGED_EVENT, sync);
    window.addEventListener(OPEN_MODAL_EVENT, openHandler);
    return () => {
      window.removeEventListener('storage', sync);
      window.removeEventListener(AUTH_CHANGED_EVENT, sync);
      window.removeEventListener(OPEN_MODAL_EVENT, openHandler);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open]);

  async function saveKey() {
    const credential = key.trim();
    if (!credential || pending) return;
    setPending(true);
    setError('');
    try {
      await api.get('/paper/auto-trial', {
        skipAuth: true,
        headers: { Authorization: `Bearer ${credential}` },
      });
      localStorage.setItem('auth_token', credential);
      setSessionToken(credential);
      setKey('');
      setConnected(true);
      notifyAuthTokenChanged();
      await queryClient.invalidateQueries();
      setOpen(false);
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? 'The StockPulse server rejected this API key.'
          : 'Could not verify the API key. Check that the backend server is running.'
      );
    } finally {
      setPending(false);
    }
  }

  function clearKey() {
    try {
      localStorage.removeItem('auth_token');
    } catch {
      // ignore storage errors
    }
    clearSessionToken();
    setKey('');
    setError('');
    setConnected(false);
    notifyAuthTokenChanged();
    void queryClient.invalidateQueries();
    setOpen(false);
  }

  return (
    <>
      <Tooltip content={connected ? 'StockPulse API key connected' : 'Connect StockPulse API key'} side="bottom">
        <Button
          variant="ghost"
          size="icon"
          onClick={() => {
            setError('');
            setOpen(true);
          }}
          aria-label={connected ? 'Manage StockPulse API key (connected)' : 'Connect StockPulse API key'}
          className="relative h-10 w-10 sm:h-8 sm:w-8 text-muted-foreground hover:text-foreground"
        >
          <KeyRound className="h-4 w-4" aria-hidden="true" />
          <span
            aria-hidden="true"
            className={cn(
              'absolute right-1.5 top-1.5 h-2 w-2 rounded-full',
              connected ? 'bg-bullish' : 'bg-warning'
            )}
          />
        </Button>
      </Tooltip>

      {open &&
        createPortal(
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-background/80 p-4 backdrop-blur-sm"
            role="dialog"
            aria-modal="true"
            aria-labelledby="global-api-key-title"
            onClick={event => {
              if (event.target === event.currentTarget) setOpen(false);
            }}
          >
            <div className="w-full max-w-md rounded-lg border border-border bg-card p-5 shadow-lg">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 id="global-api-key-title" className="text-base font-semibold text-foreground">
                    StockPulse API Key
                  </h2>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Set once here to unlock Paper Trading, Portfolio, Strategy Lab, Backtest, Alerts, and AI Desk across this browser.
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Close API key dialog"
                  className="h-11 w-11 shrink-0 text-muted-foreground hover:text-foreground sm:h-7 sm:w-7"
                  onClick={() => setOpen(false)}
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>

              <form
                className="mt-4 space-y-3"
                onSubmit={event => {
                  event.preventDefault();
                  void saveKey();
                }}
              >
                <Input
                  label="Global StockPulse API key"
                  type="password"
                  autoComplete="off"
                  autoFocus
                  required
                  value={key}
                  onChange={event => {
                    setKey(event.target.value);
                    setError('');
                  }}
                  disabled={pending}
                  placeholder={connected ? 'Enter a new key to replace current key' : 'Paste APP_API_KEY'}
                />

                {error && (
                  <p role="alert" className="text-xs text-warning">
                    {error}
                  </p>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  {connected ? (
                    <Button type="button" variant="outline" size="sm" className="min-h-[44px] sm:min-h-0" onClick={clearKey} disabled={pending}>
                      Clear saved key
                    </Button>
                  ) : (
                    <span className="text-xs text-muted-foreground">Stored in this browser as <code>auth_token</code>.</span>
                  )}
                  <div className="flex items-center gap-2">
                    <Button type="button" variant="ghost" size="sm" className="min-h-[44px] sm:min-h-0" onClick={() => setOpen(false)} disabled={pending}>
                      Cancel
                    </Button>
                    <Button type="submit" size="sm" className="min-h-[44px] sm:min-h-0" disabled={!key.trim() || pending}>
                      {pending ? 'Verifying…' : 'Save & verify'}
                    </Button>
                  </div>
                </div>
              </form>
            </div>
          </div>,
          document.body
        )}
    </>
  );
}
