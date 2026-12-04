import { describe, expect, it } from 'vitest';
import { calculatePaperRisk } from './paperRisk';

describe('paper position risk and reward', () => {
  it('uses average entry and position size for a long', () => {
    expect(calculatePaperRisk({ type: 'LONG', quantity: 10, entryPrice: 100 }, 120, 92))
      .toEqual({ risk: 80, reward: 200, rewardToRisk: 2.5 });
  });

  it('reverses the levels for a short', () => {
    expect(calculatePaperRisk({ type: 'SHORT', quantity: 5, entryPrice: 100 }, 80, 105))
      .toEqual({ risk: 25, reward: 100, rewardToRisk: 4 });
  });

  it('rejects reversed, flat, empty, and unavailable positions', () => {
    const position = { type: 'LONG' as const, quantity: 10, entryPrice: 100 };
    expect(calculatePaperRisk(position, 91, 80)).toBeNull();
    expect(calculatePaperRisk(position, 120, 100)).toBeNull();
    expect(calculatePaperRisk(position, 120, NaN)).toBeNull();
    expect(calculatePaperRisk({ ...position, quantity: 0 }, 120, 80)).toBeNull();
  });
});
