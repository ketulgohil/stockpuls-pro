import { useCallback, useEffect, useRef, useState } from 'react';
import { FlaskConical, Inbox, Link2, RefreshCw, Upload } from 'lucide-react';
import { api, ApiError, request, setSessionToken } from '@/api/client';
import { notifyAuthTokenChanged } from '@/components/layout/authEvents';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';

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

interface ExtractionSummary {
  auto_generated: boolean;
  approval_status?: 'pending' | 'approved' | 'rejected';
  language?: string | null;
  language_probability?: number | null;
  transcript_text?: string;
  ocr_highlights: string[];
  labels: string[];
  direction?: string | null;
  instrument?: string | null;
  entry?: number | null;
  stop?: number | null;
  target?: number | null;
  confidence?: number | null;
  matched_strategy?: {
    key: string;
    label: string;
    paper_trading_status: string;
  } | null;
  registered_strategy?: {
    slug: string;
    name: string;
    created: boolean;
  } | null;
  registered_indicator?: {
    slug: string;
    name: string;
    chart_kind: string | null;
    created: boolean;
  } | null;
  mentioned_stocks?: string[];
  uncertainties?: string[];
  paper_execution_allowed?: boolean;
  execution_mode?: string;
  decision_reason?: string | null;
  approval_history?: Array<{
    decision: string;
    reason?: string;
    decided_by?: string;
    at: string;
    paper_execution_allowed?: boolean;
    execution_mode?: string;
  }>;
}

interface ExtractionStatus {
  status: 'not_started' | 'running' | 'complete' | 'failed' | 'unavailable';
  stage?: 'idle' | 'frames' | 'ocr' | 'transcribing' | 'finalizing' | 'complete' | 'failed';
  desktop_available: boolean;
  artifacts: Record<string, number>;
  frame_count?: number;
  elapsed_seconds?: number;
  device?: string;
  summary?: ExtractionSummary;
}

const extractionLabels: Record<ExtractionStatus['status'], string> = {
  not_started: 'Not started',
  running: 'Running…',
  complete: 'Complete',
  failed: 'Failed',
  unavailable: 'Desktop extractor unavailable',
};

const stageProgress: Record<NonNullable<ExtractionStatus['stage']>, { label: string; pct: number }> = {
  idle: { label: 'Ready to extract', pct: 0 },
  frames: { label: 'Extracting video frames…', pct: 20 },
  ocr: { label: 'Frames done — running OCR…', pct: 50 },
  transcribing: { label: 'OCR done — transcribing audio (Whisper CPU, ~90s)…', pct: 75 },
  finalizing: { label: 'Writing final report…', pct: 92 },
  complete: { label: 'Extraction complete', pct: 100 },
  failed: { label: 'Extraction failed', pct: 0 },
};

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
  const key = useRef('');
  const skipNextAuthReload = useRef(false);
  const lifetime = useRef<AbortController | null>(null);
  const [history, setHistory] = useState<Source[] | null>(null);
  const [locked, setLocked] = useState(false);
  const [selected, setSelected] = useState('');
  const [extractions, setExtractions] = useState<Record<string, ExtractionStatus>>({});
  const [decisionReasons, setDecisionReasons] = useState<Record<string, string>>({});
  const [pending, setPending] = useState('Loading history…');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const config = useCallback(() => {
    const signal = lifetime.current?.signal;
    return key.current
      ? { signal, skipAuth: true, headers: { Authorization: `Bearer ${key.current}` } }
      : { signal };
  }, []);

  function handleError(reason: unknown, connecting = false) {
    if (reason instanceof ApiError && reason.status === 401) {
      key.current = '';
      if (connecting) setError('The StockPulse server rejected this key.');
      setLocked(true);
      setHistory(null);
      setSelected('');
      setMessage('');
    } else {
      setError(connecting ? 'Could not connect to Strategy Lab. Try again.' : explain(reason));
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    const { signal } = controller;
    const load = () => {
      api.get<Source[]>(sources, { signal }).then(
        rows => {
          if (signal.aborted) return;
          setHistory(rows);
          setLocked(false);
          setError('');
        },
        reason => { if (!signal.aborted) handleError(reason); },
      ).finally(() => { if (!signal.aborted) setPending(''); });
    };
    load();
    const onAuthChanged = () => {
      if (skipNextAuthReload.current) {
        skipNextAuthReload.current = false;
        return;
      }
      if (!signal.aborted) load();
    };
    window.addEventListener('stockpulse-auth-changed', onAuthChanged);
    return () => {
      window.removeEventListener('stockpulse-auth-changed', onAuthChanged);
      key.current = '';
      controller.abort();
    };
  }, []);

  async function run(label: string, action: () => Promise<void>) {
    if (pending) return;
    setPending(label);
    setError('');
    setMessage('');
    try {
      await action();
    } catch (reason) {
      if (locked) key.current = '';
      handleError(reason, locked);
    } finally {
      setPending('');
    }
  }

  async function refresh() {
    setHistory(await api.get<Source[]>(sources, config()));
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
        ? await api.post<Source>('/strategy-lab/references', { url: input }, config())
        : await request<Source>('/strategy-lab/uploads', {
          ...config(),
          method: 'POST', params: { filename: input.name }, body: input, timeout: 90000,
        });
      reset();
      report(record);
    });
  }

  function retry(id: string) {
    void run('Validating video…', async () => {
      try {
        report(await api.post<Source>(`${sources}/${id}/retry`, undefined, config()));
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

  const loadExtraction = useCallback(async (id: string) => {
    const data = await api.get<ExtractionStatus>(`${sources}/${id}/extraction`, config());
    setExtractions(current => ({ ...current, [id]: data }));
  }, [config]);

  const extractionStatus = selected ? extractions[selected]?.status : undefined;
  useEffect(() => {
    if (!selected || extractionStatus !== 'running') return;
    const timer = window.setInterval(() => {
      void loadExtraction(selected).catch(() => {});
    }, 3000);
    return () => window.clearInterval(timer);
  }, [selected, extractionStatus, loadExtraction]);

  function startExtraction(id: string) {
    void run('Starting extraction…', async () => {
      await api.post(`${sources}/${id}/extract`, undefined, config());
      await loadExtraction(id);
      setMessage('Desktop extraction started in the background.');
    });
  }

  function approveExtraction(id: string) {
    const reason = (decisionReasons[id] ?? '').trim();
    void run('Approving shadow-only draft…', async () => {
      await api.post(`${sources}/${id}/approve`, { reason: reason || undefined }, config());
      await loadExtraction(id);
      setMessage('Approved as shadow-only draft — paper execution remains blocked until validation and version approval.');
    });
  }

  function rejectExtraction(id: string) {
    const reason = (decisionReasons[id] ?? '').trim();
    void run('Rejecting candidate…', async () => {
      await api.post(`${sources}/${id}/reject`, { reason: reason || undefined }, config());
      await loadExtraction(id);
      setMessage('Candidate rejected — nothing was added.');
    });
  }

  function cleanup() {
    if (!window.confirm('Permanently remove evidence for failed imports last updated at least 30 days ago? History and ready imports are kept.')) return;
    void run('Cleaning up…', async () => {
      const { count } = await api.post<{ count: number }>('/strategy-lab/cleanup', undefined, config());
      setMessage(`Failed imports cleaned: ${count}.`);
      setSelected('');
      await refresh();
    });
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <header className="space-y-1">
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <FlaskConical aria-hidden="true" className="text-primary" /> Strategy Lab
        </h1>
        <p className="text-sm text-muted-foreground">
          Manual imports &amp; auto-intake folder (<code>~/.stockpulse/strategy-lab/inbox/</code>). Nothing is added to strategies, indicators, or paper trading until you approve it.
        </p>
      </header>
      {locked ? (
        <Card className="max-w-lg p-5">
          <form aria-label="Connect Strategy Lab" className="space-y-4" onSubmit={event => {
            event.preventDefault();
            const form = event.currentTarget;
            const credential = String(new FormData(form).get('key') ?? '').trim();
            form.reset();
            if (!credential || pending) return;
            void run('Checking key…', async () => {
              key.current = credential;
              await refresh();
              try {
                localStorage.setItem('auth_token', credential);
              } catch {
                // Ignore storage access errors
              }
              setSessionToken(credential);
              key.current = '';
              skipNextAuthReload.current = true;
              notifyAuthTokenChanged();
              setLocked(false);
            });
          }}>
            <Input name="key" label="StockPulse API key" type="password" autoComplete="off"
              required pattern=".*\S.*" disabled={!!pending}
              helperText="A verified key is remembered in this browser and shared across all sections." />
            <Button type="submit" disabled={!!pending}>Connect Strategy Lab</Button>
            {pending && <p role="status">{pending}</p>}
            {error && <p role="alert">{error}</p>}
          </form>
        </Card>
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
                    <Button size="sm" variant="outline" className="min-h-[44px] sm:min-h-0" disabled={!!pending} aria-expanded={selected === row.id}
                      aria-controls={`lab-evidence-${row.id}`}
                      aria-label={`Details for ${row.label}`} onClick={() => {
                        if (selected === row.id) setSelected('');
                        else {
                          setSelected(row.id);
                          void run('Loading details…', async () => {
                            const detail = await api.get<Source>(`${sources}/${row.id}`, config());
                            update(detail);
                            if (detail.kind === 'upload' && detail.status === 'ready') {
                              await loadExtraction(row.id).catch(() => {});
                            }
                          });
                        }
                      }}>Details</Button>
                  </div>
                  <div id={`lab-evidence-${row.id}`} hidden={selected !== row.id}>
                    {selected === row.id && <div className="space-y-2 rounded-md bg-muted p-4 text-sm">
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
                      {row.kind === 'upload' && row.status === 'ready' && (() => {
                        const ext = extractions[row.id];
                        const artifactEntries = ext ? Object.entries(ext.artifacts) : [];
                        return (
                          <div className="space-y-2 border-t border-border pt-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <h4 className="font-semibold">Desktop extraction</h4>
                              {ext && (
                                <span className="rounded-full bg-background px-2.5 py-0.5 text-xs font-medium">
                                  {extractionLabels[ext.status]}
                                </span>
                              )}
                            </div>
                            {ext && ext.stage && ext.stage !== 'idle' && (
                              <div className="space-y-1.5">
                                <div className="flex items-center justify-between text-xs text-muted-foreground">
                                  <span>{stageProgress[ext.stage].label}</span>
                                  <span>
                                    {ext.elapsed_seconds !== undefined ? `${ext.elapsed_seconds}s elapsed · ` : ''}
                                    {stageProgress[ext.stage].pct}%
                                  </span>
                                </div>
                                <div className="h-1.5 w-full overflow-hidden rounded-full bg-background">
                                  <div
                                    className="h-full rounded-full bg-primary transition-all duration-500"
                                    style={{ width: `${stageProgress[ext.stage].pct}%` }}
                                  />
                                </div>
                              </div>
                            )}
                            {ext?.frame_count !== undefined && ext.frame_count > 0 && (
                              <p className="text-xs text-muted-foreground">
                                Frames extracted: {ext.frame_count}{ext.device ? ` · Device: ${ext.device}` : ''}
                              </p>
                            )}
                            {ext?.summary && (
                              <div className="space-y-2 rounded-md border border-border bg-background p-3 text-xs">
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <span className="font-semibold">Auto analysis</span>
                                  {ext.summary.matched_strategy ? (
                                    <span className="rounded-full bg-primary/15 px-2.5 py-0.5 font-medium text-primary">
                                      Matched: {ext.summary.matched_strategy.key.toUpperCase()}
                                    </span>
                                  ) : (
                                    <span className="text-muted-foreground">No matching engine yet</span>
                                  )}
                                </div>
                                {ext.summary.matched_strategy && (
                                  <p className="text-muted-foreground">
                                    {ext.summary.matched_strategy.label} — {ext.summary.matched_strategy.paper_trading_status}
                                  </p>
                                )}
                                {ext.summary.registered_strategy && (
                                  <p className="text-muted-foreground">
                                    <span className="font-medium text-foreground">Strategy saved:</span> {ext.summary.registered_strategy.name} (<code>{ext.summary.registered_strategy.slug}</code>)
                                  </p>
                                )}
                                {ext.summary.registered_indicator && (
                                  <p className="text-muted-foreground">
                                    <span className="font-medium text-foreground">Indicator saved:</span> {ext.summary.registered_indicator.name}
                                    {ext.summary.registered_indicator.chart_kind && (
                                      <> · Selectable on Chart as <span className="font-medium text-primary">{ext.summary.registered_indicator.chart_kind}</span></>
                                    )}
                                  </p>
                                )}
                                {ext.summary.mentioned_stocks && ext.summary.mentioned_stocks.length > 0 && (
                                  <div className="space-y-1">
                                    <p className="font-medium">Next-day watchlist (Paper Auto-Trade)</p>
                                    <div className="flex flex-wrap gap-1.5">
                                      {ext.summary.mentioned_stocks.map(sym => (
                                        <span key={sym} className="rounded bg-primary/10 px-2 py-0.5 font-mono text-[11px] text-primary">{sym}</span>
                                      ))}
                                    </div>
                                  </div>
                                )}
                                {ext.summary.labels.length > 0 && (
                                  <p className="text-muted-foreground">
                                    Keywords: {ext.summary.labels.join(', ')}
                                    {ext.summary.direction ? ` · Direction: ${ext.summary.direction}` : ''}
                                  </p>
                                )}
                                {ext.summary.ocr_highlights.length > 0 && (
                                  <div>
                                    <p className="font-medium">Detected on screen</p>
                                    <p className="text-muted-foreground">{ext.summary.ocr_highlights.join(' · ')}</p>
                                  </div>
                                )}
                                {ext.summary.transcript_text && (
                                  <div>
                                    <p className="font-medium">
                                      Transcript{ext.summary.language ? ` (${ext.summary.language})` : ''}
                                    </p>
                                    <p className="line-clamp-3 text-muted-foreground">{ext.summary.transcript_text}</p>
                                  </div>
                                )}
                                <div className="space-y-2 border-t border-border pt-2">
                                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                                    <span>Source SHA-256: <code>{row.sha256 ? row.sha256.slice(0, 12) : 'unavailable'}</code></span>
                                    <span>·</span>
                                    <span>Mode: <code>{ext.summary.execution_mode ?? 'shadow'}</code></span>
                                    <span>·</span>
                                    <span>Paper execution: <code>{ext.summary.paper_execution_allowed ? 'allowed' : 'blocked'}</code></span>
                                  </div>
                                  {(!ext.summary.approval_status || ext.summary.approval_status === 'pending') ? (
                                    <div className="space-y-2">
                                      <Input
                                        name={`decision-reason-${row.id}`}
                                        label="Decision reason"
                                        value={decisionReasons[row.id] ?? ''}
                                        onChange={e => setDecisionReasons(curr => ({ ...curr, [row.id]: e.target.value }))}
                                        placeholder="Optional note for approval or rejection audit trail"
                                        disabled={!!pending}
                                      />
                                      <div className="flex flex-wrap items-center gap-2">
                                        <Button size="sm" disabled={!!pending} onClick={() => approveExtraction(row.id)}>
                                          Approve Draft (Shadow Only)
                                        </Button>
                                        <Button size="sm" variant="outline" disabled={!!pending} onClick={() => rejectExtraction(row.id)}>
                                          Reject
                                        </Button>
                                        <span className="text-[11px] text-muted-foreground">Pending your approval — source approval never activates paper trading.</span>
                                      </div>
                                    </div>
                                  ) : (
                                    <div className="space-y-1">
                                      <span className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                                        ext.summary.approval_status === 'approved'
                                          ? 'bg-success/15 text-success'
                                          : 'bg-muted text-muted-foreground'
                                      }`}>
                                        {ext.summary.approval_status === 'approved' ? 'Approved (shadow-only draft)' : 'Rejected (ignored)'}
                                      </span>
                                      {ext.summary.decision_reason && (
                                        <p className="text-[11px] text-muted-foreground">Reason: {ext.summary.decision_reason}</p>
                                      )}
                                      {ext.summary.approval_history && ext.summary.approval_history.length > 0 && (
                                        <p className="text-[11px] text-muted-foreground">
                                          Audit history: {ext.summary.approval_history.length} decision{ext.summary.approval_history.length === 1 ? '' : 's'}
                                        </p>
                                      )}
                                    </div>
                                  )}
                                </div>
                              </div>
                            )}
                            {artifactEntries.length > 0 && (
                              <p className="text-xs text-muted-foreground">
                                Artifacts: {artifactEntries.map(([name, size]) => `${name} (${size.toLocaleString()} B)`).join(', ')}
                              </p>
                            )}
                            <div className="flex flex-wrap gap-2">
                              {ext?.desktop_available !== false && ext?.status !== 'running' && (
                                <Button size="sm" disabled={!!pending} onClick={() => startExtraction(row.id)}>
                                  {ext?.status === 'complete' ? 'Re-run extraction' : 'Run extraction'}
                                </Button>
                              )}
                              <Button size="sm" variant="outline" disabled={!!pending}
                                onClick={() => void run('Refreshing extraction…', () => loadExtraction(row.id))}>
                                Refresh status
                              </Button>
                            </div>
                          </div>
                        );
                      })()}
                    </div>}
                  </div>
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
