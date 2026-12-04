import { describe, expect, it } from 'vitest';
import { comparisonTrend } from './comparisonTrend';

describe('comparisonTrend', () => {
  it('starts every series at 100 on the first common date and retains gaps', () => {
    const result = comparisonTrend([
      { symbol: 'A', history: [{ date: '01', close: 10 }, { date: '02', close: 20 }, { date: '04', close: 30 }] },
      { symbol: 'B', history: [{ date: '02', close: 50 }, { date: '03', close: 55 }, { date: '04', close: 60 }] },
    ]);
    expect(result.rows).toEqual([
      { date: '02', A: 100, B: 100 },
      { date: '03', B: 110 },
      { date: '04', A: 150, B: 120 },
    ]);
  });

  it('returns no comparison when the series share no date', () => {
    const result = comparisonTrend([
      { symbol: 'A', history: [{ date: '01', close: 10 }, { date: '02', close: 20 }] },
      { symbol: 'B', history: [{ date: '03', close: 55 }, { date: '04', close: 60 }] },
    ]);
    expect(result.rows).toEqual([]);
  });
});
