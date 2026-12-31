import { describe, expect, it } from 'vitest';
import { formatPaperModeLabel, paperAutoTrialOptions, summarizeTrialModes, type Trial } from './paperAutoTrial';

describe('paperAutoTrialOptions', () => {
  it('reduces redundant fetches while keeping paper trading state fresh and non-retrying', () => {
    expect(paperAutoTrialOptions.staleTime).toBe(10_000);
    expect(paperAutoTrialOptions.retry).toBe(false);
  });
});

describe('formatPaperModeLabel', () => {
  it('labels internal live mode as Paper active to avoid misleading live badges', () => {
    expect(formatPaperModeLabel('live')).toBe('Paper active');
    expect(formatPaperModeLabel('shadow')).toBe('Shadow');
    expect(formatPaperModeLabel(undefined)).toBe('Shadow');
  });

  it('summarizes paper-active, shadow, blocked, and kill-switch state accurately', () => {
    const trial = {
      status: 'no_fresh_quotes',
      kill_switch: { active: true, reason: 'stale_feed', triggered_at: null },
      strategies: [
        { key: 'a', label: 'A', mode: 'live' },
        { key: 'b', label: 'B', mode: 'shadow' },
        { key: 'c', label: 'C', mode: 'shadow' },
      ],
      candidates: [
        { symbol: 'RELIANCE', strategy: 'a', source: 'x', mode: 'live', score: 80, result: 'blocked', proposed_quantity: 10, approved_quantity: 0, rejection_reason: 'stale_quote' },
        { symbol: 'INFY', strategy: 'b', source: 'x', mode: 'shadow', score: 75, result: 'shadow', proposed_quantity: 0, approved_quantity: 0, rejection_reason: null },
      ],
    } as unknown as Trial;

    expect(summarizeTrialModes(trial)).toEqual({
      paperActive: 1,
      shadow: 2,
      blocked: 1,
      killSwitchActive: true,
      statusLabel: 'Waiting for fresh Upstox quotes',
    });
    expect(summarizeTrialModes(undefined).statusLabel).toBe('Unavailable');
  });
});
