import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

interface TelegramStatus {
  configured: boolean;
  paper_trades_enabled: boolean;
}

type TelegramAction =
  | { type: 'save'; token: string; chat: string }
  | { type: 'toggle'; enabled: boolean }
  | { type: 'test' };

const PATH = '/advanced/telegram';
const KEY = ['paper-telegram-settings'] as const;

function telegramErrorMessage(error: unknown) {
  if (error instanceof ApiError) {
    const detail = (error.details as { detail?: unknown } | null)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Could not complete the Telegram request. Try again.';
}

export function PaperTelegramSettings() {
  const client = useQueryClient();
  const [token, setToken] = useState('');
  const [chat, setChat] = useState('');
  const [feedback, setFeedback] = useState('');
  const [editing, setEditing] = useState(false);
  const settings = useQuery({
    queryKey: KEY,
    queryFn: ({ signal }) => api.get<TelegramStatus>(PATH + '/config', { signal }),
    retry: false,
  });
  const action = useMutation({
    gcTime: 0,
    onMutate: () => setFeedback(''),
    mutationFn: async (request: TelegramAction): Promise<TelegramStatus | undefined> => {
      switch (request.type) {
        case 'save':
          return api.post<TelegramStatus>(PATH + '/config', { bot_token: request.token, chat_id: request.chat });
        case 'toggle':
          return api.put<TelegramStatus>(PATH + '/paper-trades', { enabled: request.enabled });
        case 'test':
          await api.post(PATH + '/test');
          return;
      }
    },
    onSuccess: (result, request) => {
      if (request.type === 'test') {
        setFeedback('Test message sent. Check your Telegram chat.');
        return;
      }
      if (result) client.setQueryData(KEY, result);
      if (request.type === 'save') {
        setToken('');
        setChat('');
        setEditing(false);
        setFeedback('Destination saved. Send a test message to check delivery.');
      } else {
        setFeedback(request.enabled ? 'Telegram alerts enabled for new paper events.' : 'Paper trade Telegram alerts paused.');
      }
    },
  });

  const configured = settings.data?.configured;
  const enabled = settings.data?.paper_trades_enabled;
  return (
    <section className="space-y-4 rounded-lg border border-border bg-card p-4 sm:p-5" aria-labelledby="paper-telegram-title">
      <div>
        <h3 id="paper-telegram-title" className="font-semibold">Telegram notifications</h3>
        <p className="text-sm text-muted-foreground">Get a message when a paper entry fills or a position closes. Alerts cover new events after you enable them.</p>
      </div>
      {settings.isPending && <p role="status" className="text-sm text-muted-foreground">Loading Telegram settings…</p>}
      {settings.isError && <>
        <p role="alert" className="text-sm text-warning">Could not load Telegram settings.</p>
        <Button size="sm" variant="outline" onClick={() => void settings.refetch()}>Retry</Button>
      </>}
      {settings.data && !settings.isError && <>
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-auto text-sm font-medium">{enabled ? 'Paper alerts on' : configured ? 'Paper alerts off' : 'Telegram setup required'}</span>
          {configured && <>
            <Button size="sm" variant="outline" disabled={action.isPending || editing}
              onClick={() => action.mutate({ type: 'test' })}>Send test message</Button>
            <Button size="sm" variant={enabled ? 'outline' : 'primary'} disabled={action.isPending || editing}
              onClick={() => action.mutate({ type: 'toggle', enabled: !enabled })}>{enabled ? 'Pause paper alerts' : 'Enable paper alerts'}</Button>
            {!editing && <Button size="sm" variant="ghost" disabled={action.isPending} onClick={() => {
              action.reset();
              setFeedback('');
              setEditing(true);
            }}>Change destination</Button>}
          </>}
        </div>
        {(!configured || editing) && <form className="max-w-xl space-y-3" onSubmit={event => {
          event.preventDefault();
          if (token.trim() && chat.trim()) action.mutate({ type: 'save', token: token.trim(), chat: chat.trim() });
        }}>
          <p className="text-sm text-muted-foreground">
            Start the bot in Telegram or add it to the destination chat before sending a test. This destination is shared with Sentinel alerts.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Input label="Bot token" type="password" value={token} onChange={event => setToken(event.target.value)} autoComplete="off" required />
            <Input label="Chat ID" placeholder="Numeric ID or @channel" value={chat} onChange={event => setChat(event.target.value)} required />
          </div>
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={action.isPending || !token.trim() || !chat.trim()}>Save destination</Button>
            {editing && <Button type="button" size="sm" variant="ghost" disabled={action.isPending} onClick={() => {
              setToken('');
              setChat('');
              action.reset();
              setEditing(false);
            }}>Cancel</Button>}
          </div>
        </form>}
      </>}
      {action.isError && <p className="text-sm text-warning" role="alert">{telegramErrorMessage(action.error)}</p>}
      {feedback && <p className="text-sm text-muted-foreground" role="status">{feedback}</p>}
    </section>
  );
}
