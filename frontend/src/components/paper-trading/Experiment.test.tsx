import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { api } from '@/api/client';
import { Experiment } from './Experiment';

it('separates replay from forward trading and requires an explicit audited change', async () => {
  const get = vi.spyOn(api, 'get').mockImplementation(async path => {
    const fixture: Record<string, unknown> = {
      status: {
        mode: 'replay', strategy_version: 'exp-v1', live: { label: 'Closed' },
        session: { date: '2026-12-18' }, worker: {}, metrics: {}, alerts: [],
      },
      portfolio: { initialized: true, positions: [] },
      today: { fills: [], pending_orders: [], decisions: [] },
      performance: { metrics: {}, equity_curve: [] },
      controls: { controls: { paused_entries: false, flatten_locked: false }, history: [] },
    };
    return { data: fixture[path.split('/')[2].split('?')[0]] };
  });
  const post = vi.spyOn(api, 'post').mockResolvedValue({});
  try {
    render(<Experiment />);
    await screen.findByText('REPLAY · synthetic data');
    expect(screen.getByText('PAPER · exp-v1')).toBeTruthy();
    const pause = screen.getByText('Pause entries');
    fireEvent.change(screen.getByLabelText('Operator'), { target: { value: 'desk' } });
    fireEvent.click(pause);
    expect(post).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: ' review ' } });
    fireEvent.click(pause);
    await screen.findByText(/Change saved/);
    await waitFor(() => expect(get).toHaveBeenCalledTimes(12));
    await waitFor(() => expect(post).toHaveBeenCalledWith('/experiment/controls/pause-entries',
      { operator: 'desk', reason: 'review', paused: true }));
  } finally {
    get.mockRestore();
    post.mockRestore();
  }
});
