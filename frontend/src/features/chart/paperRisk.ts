import type { Position } from '@/api/endpoints';

export function calculatePaperRisk(
  position: Pick<Position, 'type' | 'quantity' | 'entryPrice'>,
  target: number,
  stop: number,
) {
  const { type, quantity, entryPrice } = position;
  if (![entryPrice, quantity, target, stop].every(value => Number.isFinite(value) && value > 0)) return null;
  const direction = type === 'LONG' ? 1 : -1;
  const riskPerShare = (entryPrice - stop) * direction;
  const rewardPerShare = (target - entryPrice) * direction;
  if (riskPerShare <= 0 || rewardPerShare <= 0) return null;
  const risk = riskPerShare * quantity;
  const reward = rewardPerShare * quantity;
  const rewardToRisk = rewardPerShare / riskPerShare;
  return [risk, reward, rewardToRisk].every(Number.isFinite) ? { risk, reward, rewardToRisk } : null;
}

export const paperRiskLevelHint = (side: Position['type']) => side === 'LONG'
  ? 'For a long position, the target must be above entry and the stop below entry.'
  : 'For a short position, the target must be below entry and the stop above entry.';
