import { describe, expect, it } from 'vitest';
import { formatPaperModeLabel } from './paperAutoTrial';

describe('formatPaperModeLabel', () => {
  it('labels internal live mode as Paper active to avoid misleading live badges', () => {
    expect(formatPaperModeLabel('live')).toBe('Paper active');
    expect(formatPaperModeLabel('shadow')).toBe('Shadow');
    expect(formatPaperModeLabel(undefined)).toBe('Shadow');
  });
});
