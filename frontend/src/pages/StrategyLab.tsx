import { useEffect, useState } from 'react';
import { FlaskConical, Inbox, Link2, RefreshCw, Upload } from 'lucide-react';
import { api, ApiError, request } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { AlertApiAccess } from '@/features/chart/AlertApiAccess';

interface Evidence {
  kind: 'reference' | 'upload';
  label: string;
  size_bytes: number;
  sha256: string | null;
}

interface Source extends Evidence {
  id: string;
  created_at: string;
  status: 'ready' | 'failed' | 'cleaned';
  error: string | null;
  retryable: boolean;
  evidence: Evidence[];
  duplicate?: boolean;
}

const sources = '/strategy-lab/sources';
const errors: Record<string, string> = {
  invalid_url: 'Use a direct Instagram reel or post permalink without redirects or tracking parameters.',
  invalid_filename: 'Use a short, plain filename starting with a letter or number.',
  unsupported_type: 'Choose an MP4, MOV or AVI video.',
  empty_upload: 'The selected file is empty.',
  too_large: 'The import is too large. Videos must be at most 64 MiB and links at most 16 KiB.',
  invalid_video: 'Choose a valid video with a decodable frame.',
  validation_timeout: 'Video validation timed out.',
  validator_unavailable: 'The video validator is unavailable.',
  not_retryable: 'This import can no longer be retried.',
  not_found: 'This source was not found. Refresh the history.',
  unsafe_storage: 'Check the privacy and location of the Strategy Lab storage directory.',
  unsupported_schema: 'The inbox database version is unsupported.',
  storage_error: 'The inbox database is unavailable. Check server storage.',
};

function explain(error: unknown) {
  const code = error instanceof ApiError && (error.details as { detail?: string })?.detail;
  return (code && errors[code]) || 'Request failed. Refresh history to check what was saved.';
}

function ImportForm({ upload, pending, submit }: {
  upload: boolean;
  pending: boolean;
  submit: (input: File | string, reset: () => void) => void;
}) {
  const [input, setInput] = useState<File | string>('');
  const [allowed, setAllowed] = useState(false);
  const Icon = upload ? Upload : Link2;
  const title = upload ? 'Upload video' : 'Save reference';
  function change(value: File | string) {
    setInput(value);
    setAllowed(false);
  }

  return (
    <Card className="min-w-0 p-5">
      <form aria-label={title} className="flex h-full flex-col gap-4" onSubmit={event => {
        event.preventDefault();
        if (!input || !allowed || pending) return;
        const form = event.currentTarget;
        submit(input, () => { form.reset(); change(''); });
      }}>
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <Icon aria-hidden="true" className="size-5 text-primary" />
          {upload ? 'Local video' : 'Instagram link'}
        </h2>
        {upload ? (
          <Input type="file" label="Video file" required disabled={pending} accept=".mp4,.mov,.avi"
            className="py-2 file:text-primary" helperText="MP4, MOV or AVI · Up to 64 MiB. Use a non-sensitive filename."
            onChange={event => change(event.target.files?.[0] ?? '')} />
        ) : (
          <Input type="url" label="Instagram permalink" required disabled={pending}
            placeholder="https://www.instagram.com/reel/…" autoComplete="off"
            helperText="Reference only. We save the link without fetching the post or video."
            onChange={event => change(event.target.value.trim())} />
        )}
        <label className="mt-auto flex items-center gap-2 text-sm">
          <input type="checkbox" required disabled={pending} checked={allowed}
            className="size-4 shrink-0 accent-primary" onChange={event => setAllowed(event.target.checked)} />
          {upload ? 'I have permission to upload this video.' : 'I have permission to save this link.'}
        </label>
        <Button type="submit" className="self-start" disabled={pending || !input || !allowed}>{title}</Button>
      </form>
    </Card>
  );
}

export default function StrategyLab() {
  const [history, setHistory] = useState<Source[] | null>(null);
  const [locked, setLocked] = useState(false);
  const [selected, setSelected] = useState('');
  const [pending, setPending] = useState('Loading history…');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  function handleError(reason: unknown) {
    if (reason instanceof ApiError && reason.status === 401) {
      setLocked(true);
      setHistory(null);
      setSelected('');
      setMessage('');
    } else {
      setError(explain(reason));
    }
  }

  useEffect(() => {
    let active = true;
    api.get<Source[]>(sources).then(
      rows => { if (active) setHistory(rows); },
      reason => { if (active) handleError(reason); },
    ).finally(() => { if (active) setPending(''); });
    return () => { active = false; };
  }, []);

  async function run(label: string, action: () => Promise<void>) {
    if (pending) return;
    setPending(label);
    setError('');
    setMessage('');
    try {
      await action();
    } catch (reason) {
      handleError(reason);
    } finally {
      setPending('');
    }
  }

  async function refresh() {
    setHistory(await api.get<Source[]>(sources));
  }

  function update(record: Source) {
    setHistory(rows => rows?.some(row => row.id === record.id)
      ? rows.map(row => row.id === record.id ? record : row)
      : [record, ...(rows ?? [])]);
  }

  function report(record: Source) {
    update(record);
    const duplicate = record.duplicate ? 'Already in history. ' : '';
    if (record.status === 'failed') {
      setError(`${duplicate}${errors[record.error ?? ''] ?? 'Validation failed.'} Open Details to review.`);
    } else {
      setMessage(duplicate || 'Import ready.');
    }
  }

  function submit(input: File | string, reset: () => void) {
    void run('Saving import…', async () => {
      const record = typeof input === 'string'
        ? await api.post<Source>('/strategy-lab/references', { url: input })
        : await request<Source>('/strategy-lab/uploads', {
          method: 'POST', params: { filename: input.name }, body: input, timeout: 90000,
        });
      reset();
      report(record);
    });
  }

  function retry(id: string) {
    void run('Validating video…', async () => {
      try {
        report(await api.post<Source>(`${sources}/${id}/retry`));
      } catch (reason) {
        // A permanent decoder verdict changes retryability even on HTTP 422.
        if (reason instanceof ApiError && [409, 422].includes(reason.status)) {
          setSelected('');
          await refresh();
        }
        throw reason;
      }
    });
  }

  function cleanup() {
    if (!window.confirm('Permanently remove evidence for failed imports last updated at least 30 days ago? History and ready imports are kept.')) return;
    void run('Cleaning up…', async () => {
      const { count } = await api.post<{ count: number }>('/strategy-lab/cleanup');
      setMessage(`Failed imports cleaned: ${count}.`);
      setSelected('');
      setHistory(null);
      await refresh();
    });
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <header className="space-y-1">
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <FlaskConical aria-hidden="true" className="text-primary" /> Strategy Lab
        </h1>
        <p className="text-sm text-muted-foreground">Manual imports for review. Nothing here runs strategies or places trades.</p>
      </header>
      {locked ? (
        <AlertApiAccess<Source[]> endpoint={sources} ariaLabel="Connect Strategy Lab" submitLabel="Connect Strategy Lab"
          onConnect={rows => { setHistory(rows); setLocked(false); }} />
      ) : (
        <>
          {history && (
            <div className="grid gap-4 md:grid-cols-2">
              <ImportForm upload={false} pending={!!pending} submit={submit} />
              <ImportForm upload pending={!!pending} submit={submit} />
            </div>
          )}
          {(pending || message) && <p role="status" className="text-sm">{pending || message}</p>}
          {error && <p role="alert" className="rounded-md border border-warning p-3 text-sm">{error}</p>}
          <Card className="p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-lg font-semibold">Import history</h2>
              <Button variant="outline" size="sm" disabled={!!pending} onClick={() => void run('Refreshing…', refresh)}>
                <RefreshCw aria-hidden="true" className="size-4" /> Refresh
              </Button>
            </div>
            {history?.length === 0 && (
              <p className="py-8 text-center text-sm text-muted-foreground">
                <Inbox aria-hidden="true" className="mx-auto mb-2 size-7" />
                No imports yet. Save a link or upload a video to begin.
              </p>
            )}
            <ul className="mt-3 divide-y divide-border">
              {history?.map(row => (
                <li key={row.id} className="space-y-3 py-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <div className="min-w-0 flex-1 basis-56">
                      <p className="break-all text-sm font-medium">{row.label}</p>
                      <p className="text-xs text-muted-foreground">
                        {row.kind === 'reference' ? 'Reference' : 'Video'} · {new Date(row.created_at).toLocaleString()}
                      </p>
                    </div>
                    <span className="rounded-full bg-muted px-3 py-1 text-xs font-medium">
                      {{ ready: 'Ready', failed: 'Failed', cleaned: 'Cleaned' }[row.status]}
                    </span>
                    <Button size="sm" variant="outline" disabled={!!pending} aria-expanded={selected === row.id}
                      aria-label={`Details for ${row.label}`} onClick={() => {
                        if (selected === row.id) setSelected('');
                        else void run('Loading details…', async () => {
                          update(await api.get<Source>(`${sources}/${row.id}`));
                          setSelected(row.id);
                        });
                      }}>Details</Button>
                  </div>
                  {selected === row.id && (
                    <div className="space-y-2 rounded-md bg-muted p-4 text-sm">
                      <h3 className="font-semibold">Evidence</h3>
                      {row.evidence.length === 0 && <p>Evidence removed by cleanup.</p>}
                      {row.evidence.map(item => (
                        <div key={item.label} className="break-all">
                          <p>{item.label} · {item.size_bytes.toLocaleString()} bytes</p>
                          {item.sha256 && <p>SHA-256: <code className="text-xs">{item.sha256}</code></p>}
                        </div>
                      ))}
                      {row.error && <p>{errors[row.error] ?? 'Validation failed.'}</p>}
                      {row.retryable && <Button size="sm" disabled={!!pending} onClick={() => retry(row.id)}>Retry validation</Button>}
                    </div>
                  )}
                </li>
              ))}
            </ul>
            {history?.some(row => row.status === 'failed') && (
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
                <p className="text-sm text-muted-foreground">Only failed evidence unchanged for 30 days is eligible.</p>
                <Button variant="outline" size="sm" disabled={!!pending} onClick={cleanup}>Clean up failed imports</Button>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
