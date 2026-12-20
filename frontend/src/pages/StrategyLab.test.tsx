import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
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

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock);
  localStorage.removeItem('auth_token');
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
  localStorage.removeItem('auth_token');
});

it('connects after a 401, refreshes with the verified key and hides private data on expiry', async () => {
  expect(NAV_ITEMS).toContainEqual(expect.objectContaining({ label: 'Strategy Lab', path: '/strategy-lab' }));
  reply({}, 401);
  reply([ready]);
  reply({}, 401);
  render(<StrategyLab />);
  expect(screen.getByRole('heading', { name: 'Strategy Lab', level: 1 })).toBeVisible();
  fireEvent.change(await screen.findByLabelText('StockPulse API key'), { target: { value: 'secret' } });
  click('Connect Strategy Lab');
  expect(await screen.findByText(video.label)).toBeVisible();
  click('Refresh');
  expect(await screen.findByLabelText('StockPulse API key')).toBeVisible();
  expect(screen.queryByText(video.label)).toBeNull();
  expect(new Headers(fetchMock.mock.calls[2][1]?.headers).get('Authorization')).toBe('Bearer secret');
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
  reply([]);
  reply({ detail: 'invalid_url' }, 422);
  reply({ ...ready, ...reference, evidence: [reference], duplicate: true });
  render(<StrategyLab />);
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
  expect(fetchMock).toHaveBeenCalledTimes(3);
  expect(fetchMock).toHaveBeenLastCalledWith(expect.stringMatching(/\/strategy-lab\/references$/),
    expect.objectContaining({ method: 'POST', body: JSON.stringify({ url }) }));
});

it('sends the original file, inspects evidence and retries transient validation', async () => {
  reply([]);
  reply({ ...failed, duplicate: false });
  reply(failed);
  reply({ ...ready, duplicate: false });
  render(<StrategyLab />);
  const file = new File(['xyz'], video.label);
  fireEvent.change(await screen.findByLabelText('Video file'), { target: { files: [file] } });
  expect(button('Upload video')).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/permission to upload/i));
  expect(button('Upload video')).toBeEnabled();
  // Synthetic files don't satisfy jsdom's native required-file check.
  fireEvent.submit(screen.getByRole('form', { name: 'Upload video' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(/timed out/i);
  expect(fetchMock.mock.calls[1][1]?.body).toBe(file);
  expect(fetchMock.mock.calls[1][1]?.method).toBe('POST');
  expect(fetchMock.mock.calls[1][0]).toMatch(/\/strategy-lab\/uploads\?filename=test\+clip.mov$/);
  click(`Details for ${video.label}`);
  expect(await screen.findByText(video.sha256)).toBeVisible();
  expect(screen.getByText(/3 bytes/)).toBeVisible();
  expect(fetchMock.mock.calls[2][0]).toMatch(/\/sources\/42$/);
  click('Retry validation');
  expect(await screen.findByText('Ready')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Retry validation' })).toBeNull();
  expect(fetchMock).toHaveBeenLastCalledWith(expect.stringMatching(/\/sources\/42\/retry$/),
    expect.objectContaining({ method: 'POST' }));
});

it('refreshes after a permanent retry error and cleans failed evidence only after confirmation', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  reply([failed]);
  reply(failed);
  reply({ detail: 'invalid_video' }, 422);
  reply([{ ...failed, retryable: false, error: 'invalid_video' }]);
  reply({ count: 1 });
  reply([{ ...ready, status: 'cleaned', evidence: [] }]);
  render(<StrategyLab />);
  fireEvent.click(await screen.findByRole('button', { name: `Details for ${video.label}` }));
  fireEvent.click(await screen.findByRole('button', { name: 'Retry validation' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(/valid video/i);
  expect(screen.queryByRole('button', { name: 'Retry validation' })).toBeNull();
  click('Clean up failed imports');
  expect(confirm).toHaveBeenCalledWith(expect.stringMatching(/30 days/));
  expect(fetchMock).toHaveBeenCalledTimes(4);
  click('Clean up failed imports');
  expect(await screen.findByText('Cleaned')).toBeVisible();
  expect(screen.queryByText(video.sha256)).toBeNull();
  expect(screen.getByRole('status')).toHaveTextContent(/1/);
  expect(fetchMock.mock.calls[4][0]).toMatch(/\/strategy-lab\/cleanup$/);
  expect(fetchMock.mock.calls[4][1]?.method).toBe('POST');
});
