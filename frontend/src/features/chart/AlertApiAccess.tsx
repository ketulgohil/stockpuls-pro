import { useState } from 'react';
import { api, ApiError, setSessionToken } from '@/api/client';
import { notifyAuthTokenChanged } from '@/components/layout/GlobalApiKeyButton';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

interface Props<Rule> {
  onConnect: (rules: Rule) => void;
  endpoint?: string;
  submitLabel?: string;
  ariaLabel?: string;
}

export function AlertApiAccess<Rule = { rules: unknown[] }>({
  onConnect,
  endpoint = '/alerts/rules',
  submitLabel = 'Connect alerts',
  ariaLabel = 'Connect alert API',
}: Props<Rule>) {
  const [key, setKey] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  async function connect() {
    const credential = key.trim();
    if (!credential || pending) return;
    setPending(true);
    setError('');
    try {
      const result = await api.get<Rule>(endpoint, {
        skipAuth: true, headers: { Authorization: `Bearer ${credential}` },
      });
      localStorage.setItem('auth_token', credential);
      setSessionToken(credential);
      notifyAuthTokenChanged();
      setKey('');
      onConnect(result);
    } catch (error) {
      setError(error instanceof ApiError && error.status === 401
        ? 'The StockPulse server rejected this key.'
        : 'Could not connect or save the key in this browser. Try again.');
    } finally {
      setPending(false);
    }
  }

  return (
    <form className="w-full space-y-2 rounded border border-border p-2" aria-label={ariaLabel}
      onSubmit={event => {
        event.preventDefault();
        void connect();
      }}>
      <div className="flex flex-wrap items-end gap-2">
        <div className="w-full max-w-80">
          <Input label="StockPulse API key" type="password" autoComplete="off" required
            value={key} onChange={event => { setKey(event.target.value); setError(''); }}
            disabled={pending} />
        </div>
        <Button size="sm" type="submit" disabled={!key.trim() || pending}>
          {pending ? 'Checking key…' : submitLabel}
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Use your StockPulse server key (APP_API_KEY). A verified key is remembered in this browser.
      </p>
      {error && <p role="alert" className="text-sm text-warning">{error}</p>}
    </form>
  );
}
