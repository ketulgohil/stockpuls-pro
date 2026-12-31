import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { clearSessionToken } from '@/api/client';
import { NAV_ITEMS } from '@/config/navigation';
import StrategyLab from './StrategyLab';

const fetchMock = vi.fn<Parameters<typeof fetch>, ReturnType<typeof fetch>>();
const url = 'https://www.instagram.com/reel/abc/';
const video = { kind: 'upload', label: 'test clip.mov', size_bytes: 3, sha256: 'ab'.repeat(32) };
const failed = {
  ...video, id: '42', created_at: '2026-01-01T12:00:00Z', status: 'failed',
  error: 'validation_timeout', retryable: true, evidence: [video],
};
const ready = { ...failed, status: 'ready', retryable: false, error: null };
const button = (name: string) => screen.getByRole('button', { name });
const click = (name: string) => fireEvent.click(button(name));
const reply = (data: unknown, status = 200) => fetchMock.mockResolvedValueOnce(
  new Response(JSON.stringify(data), { status }),
);

async function connectWithPageKey() {
  localStorage.setItem('auth_token', 'global');
  render(<StrategyLab />);
  fireEvent.change(await screen.findByLabelText('StockPulse API key'), { target: { value: 'page' } });
  click('Connect Strategy Lab');
}

function expectPageAuth() {
  for (const [, init] of fetchMock.mock.calls.slice(1)) {
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer page');
  }
}

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock);
  clearSessionToken();
  localStorage.removeItem('auth_token');
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
  clearSessionToken();
  localStorage.removeItem('auth_token');
});

it('connects after a 401, saves the shared key, refreshes with it and hides private data on expiry', async () => {
  localStorage.setItem('auth_token', 'existing');
  expect(NAV_ITEMS).toContainEqual(expect.objectContaining({ label: 'Strategy Lab', path: '/strategy-lab' }));
  reply({}, 401);
  reply([ready]);
  reply({}, 401);
  render(<StrategyLab />);
  expect(screen.getByRole('heading', { name: 'Strategy Lab', level: 1 })).toBeVisible();
  fireEvent.change(await screen.findByLabelText('StockPulse API key'), { target: { value: 'secret' } });
  click('Connect Strategy Lab');
  expect(await screen.findByText(video.label)).toBeVisible();
  expect(localStorage.getItem('auth_token')).toBe('secret');
  expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get('Authorization')).toBeNull();
  click('Refresh');
  expect(await screen.findByLabelText('StockPulse API key')).toHaveValue('');
  expect(screen.queryByText(video.label)).toBeNull();
  expect(new Headers(fetchMock.mock.calls[2][1]?.headers).get('Authorization')).toBe('Bearer secret');
});

it('clears a rejected credential and keeps a verified shared credential across remounts', async () => {
  reply({}, 401);
  reply({}, 401);
  reply([failed]);
  reply(failed);
  reply([]);
  const page = render(<StrategyLab />);
  const key = await screen.findByLabelText('StockPulse API key');
  fireEvent.change(key, { target: { value: 'wrong' } });
  click('Connect Strategy Lab');
  expect(await screen.findByRole('alert')).toHaveTextContent(/rejected/i);
  expect(key).toHaveValue('');
  expect(localStorage.getItem('auth_token')).toBeNull();
  fireEvent.change(key, { target: { value: 'verified' } });
  click('Connect Strategy Lab');
  fireEvent.click(await screen.findByRole('button', { name: `Details for ${video.label}` }));
  await screen.findByText(video.sha256);
  expect(new Headers(fetchMock.mock.calls[3][1]?.headers).get('Authorization')).toBe('Bearer verified');
  expect(localStorage.getItem('auth_token')).toBe('verified');
  page.unmount();
  render(<StrategyLab />);
  await screen.findByText(/No imports yet/);
  expect(new Headers(fetchMock.mock.calls[4][1]?.headers).get('Authorization')).toBe('Bearer verified');
});

it('aborts the initial history request on unmount', async () => {
  fetchMock.mockImplementationOnce((_url, init) => new Promise((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
  }));
  const page = render(<StrategyLab />);
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
  const signal = fetchMock.mock.calls[0][1]?.signal;
  expect(signal?.aborted).toBe(false);
  page.unmount();
  expect(signal?.aborted).toBe(true);
});

it('links each disclosure to its own stable evidence panel across refreshes', async () => {
  const other = { ...ready, id: '43', label: 'other.mov' };
  reply([failed, other]);
  reply(failed);
  reply([other, failed]);
  render(<StrategyLab />);
  const details = await screen.findByRole('button', { name: `Details for ${video.label}` });
  const id = details.getAttribute('aria-controls');
  expect(id).toBeTruthy();
  expect(button('Details for other.mov').getAttribute('aria-controls')).not.toBe(id);
  const panel = document.getElementById(id!);
  expect(panel).not.toBeVisible();
  fireEvent.click(details);
  await screen.findByText(video.sha256);
  expect(panel).toBeVisible();
  expect(details).toHaveAttribute('aria-expanded', 'true');
  click('Refresh');
  await waitFor(() => expect(button('Refresh')).toBeEnabled());
  expect(details).toHaveAttribute('aria-controls', id);
  fireEvent.click(details);
  expect(panel).not.toBeVisible();
});

it('preserves both drafts and consent through cleanup and a delayed history refresh', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  reply([failed]);
  reply({ count: 1 });
  let finish!: (response: Response) => void;
  fetchMock.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
  render(<StrategyLab />);
  fireEvent.change(await screen.findByLabelText('Instagram permalink'), { target: { value: url } });
  fireEvent.click(screen.getByLabelText(/permission to save/i));
  const file = new File(['xyz'], 'draft.mov');
  fireEvent.change(screen.getByLabelText('Video file'), { target: { files: [file] } });
  fireEvent.click(screen.getByLabelText(/permission to upload/i));
  click('Clean up failed imports');
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
  finish(new Response('[]'));
  await screen.findByText(/No imports yet/);
  expect(screen.getByLabelText('Instagram permalink')).toHaveValue(url);
  expect(screen.getByLabelText('Video file')).toHaveProperty('files.0', file);
  expect(button('Save reference')).toBeEnabled();
  expect(button('Upload video')).toBeEnabled();
});

it('offers refresh after a history error without presenting an empty inbox', async () => {
  reply({ detail: 'not_found' }, 404);
  reply([]);
  render(<StrategyLab />);
  expect(await screen.findByRole('alert')).toHaveTextContent(/refresh/i);
  expect(screen.queryByText(/No imports yet/)).toBeNull();
  click('Refresh');
  expect(await screen.findByText(/No imports yet/)).toBeVisible();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('requires permission, explains invalid links and reports duplicates without visiting URLs', async () => {
  const reference = { kind: 'reference', label: url, sha256: null, size_bytes: url.length };
  reply({}, 401);
  reply([]);
  reply({ detail: 'invalid_url' }, 422);
  reply({ ...ready, ...reference, evidence: [reference], duplicate: true });
  await connectWithPageKey();
  expect(await screen.findByText(/No imports yet/)).toBeVisible();
  expect(screen.getByText(/reference only/i)).toBeVisible();
  const input = screen.getByLabelText('Instagram permalink');
  fireEvent.change(input, { target: { value: 'https://example.com' } });
  expect(button('Save reference')).toBeDisabled();
  const consent = screen.getByLabelText(/permission to save/i);
  fireEvent.click(consent);
  click('Save reference');
  expect(input).toBeDisabled();
  expect(await screen.findByRole('alert')).toHaveTextContent(/direct Instagram/i);
  fireEvent.change(input, { target: { value: url } });
  expect(consent).not.toBeChecked();
  fireEvent.click(consent);
  click('Save reference');
  expect(await screen.findByRole('status')).toHaveTextContent(/already/i);
  expect(screen.getByText(url)).toBeVisible();
  expect(screen.queryByRole('link')).toBeNull();
  expect(fetchMock).toHaveBeenCalledTimes(4);
  expectPageAuth();
  expect(fetchMock).toHaveBeenLastCalledWith(expect.stringMatching(/\/strategy-lab\/references$/),
    expect.objectContaining({ method: 'POST', body: JSON.stringify({ url }) }));
});

it('sends the original file, inspects evidence and retries transient validation', async () => {
  reply({}, 401);
  reply([]);
  reply({ ...failed, duplicate: false });
  reply(failed);
  reply({ ...ready, duplicate: false });
  await connectWithPageKey();
  const file = new File(['xyz'], video.label);
  fireEvent.change(await screen.findByLabelText('Video file'), { target: { files: [file] } });
  expect(button('Upload video')).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/permission to upload/i));
  expect(button('Upload video')).toBeEnabled();
  // Synthetic files don't satisfy jsdom's native required-file check.
  fireEvent.submit(screen.getByRole('form', { name: 'Upload video' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(/timed out/i);
  expect(fetchMock.mock.calls[2][1]?.body).toBe(file);
  expect(fetchMock.mock.calls[2][1]?.method).toBe('POST');
  expect(fetchMock.mock.calls[2][0]).toMatch(/\/strategy-lab\/uploads\?filename=test\+clip.mov$/);
  click(`Details for ${video.label}`);
  expect(await screen.findByText(video.sha256)).toBeVisible();
  expect(screen.getByText(/3 bytes/)).toBeVisible();
  expect(fetchMock.mock.calls[3][0]).toMatch(/\/sources\/42$/);
  click('Retry validation');
  expect(await screen.findByText('Ready')).toBeVisible();
  expectPageAuth();
  expect(screen.queryByRole('button', { name: 'Retry validation' })).toBeNull();
  expect(fetchMock).toHaveBeenLastCalledWith(expect.stringMatching(/\/sources\/42\/retry$/),
    expect.objectContaining({ method: 'POST' }));
});

it('refreshes after a permanent retry error and cleans failed evidence only after confirmation', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  reply({}, 401);
  reply([failed]);
  reply(failed);
  reply({ detail: 'invalid_video' }, 422);
  reply([{ ...failed, retryable: false, error: 'invalid_video' }]);
  reply({ count: 1 });
  reply([{ ...ready, status: 'cleaned', evidence: [] }]);
  await connectWithPageKey();
  fireEvent.click(await screen.findByRole('button', { name: `Details for ${video.label}` }));
  fireEvent.click(await screen.findByRole('button', { name: 'Retry validation' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(/valid video/i);
  expect(screen.queryByRole('button', { name: 'Retry validation' })).toBeNull();
  click('Clean up failed imports');
  expect(confirm).toHaveBeenCalledWith(expect.stringMatching(/30 days/));
  expect(fetchMock).toHaveBeenCalledTimes(5);
  click('Clean up failed imports');
  expect(await screen.findByText('Cleaned')).toBeVisible();
  expect(screen.queryByText(video.sha256)).toBeNull();
  expect(screen.getByRole('status')).toHaveTextContent(/1/);
  expect(fetchMock.mock.calls[5][0]).toMatch(/\/strategy-lab\/cleanup$/);
  expect(fetchMock.mock.calls[5][1]?.method).toBe('POST');
  expectPageAuth();
});

it('shows shadow-only approval gate with explicit decision reason and audit history', async () => {
  const pendingExtraction = {
    status: 'complete',
    desktop_available: true,
    artifacts: { 'summary.json': 120 },
    frame_count: 6,
    summary: {
      labels: ['RSI'],
      ocr_highlights: ['RSI 14'],
      approval_status: 'pending',
      paper_execution_allowed: false,
      execution_mode: 'shadow',
    },
  };
  const approvedExtraction = {
    ...pendingExtraction,
    summary: {
      ...pendingExtraction.summary,
      approval_status: 'approved',
      decision_reason: 'OCR checked manually',
      approval_history: [
        { decision: 'approved', reason: 'OCR checked manually', decided_by: 'operator', at: '2026-12-25T04:00:00Z' },
      ],
    },
  };

  reply([ready]);
  reply(ready);
  reply(pendingExtraction);
  reply({ ok: true });
  reply(approvedExtraction);

  render(<StrategyLab />);
  fireEvent.click(await screen.findByRole('button', { name: `Details for ${video.label}` }));
  expect(await screen.findByText(/source approval never activates paper trading/i)).toBeVisible();
  expect(screen.getByText(/Paper execution:/)).toBeVisible();
  expect(screen.getByText('blocked')).toBeVisible();

  fireEvent.change(screen.getByLabelText('Decision reason'), { target: { value: 'OCR checked manually' } });
  click('Approve Draft (Shadow Only)');

  expect(await screen.findByText('Approved (shadow-only draft)')).toBeVisible();
  expect(screen.getByText('Reason: OCR checked manually')).toBeVisible();
  expect(screen.getByText('Audit history: 1 decision')).toBeVisible();

  const approveCall = fetchMock.mock.calls[3];
  expect(String(approveCall[0])).toMatch(/\/sources\/42\/approve$/);
  expect(JSON.parse(String(approveCall[1]?.body))).toEqual({ reason: 'OCR checked manually' });
});
