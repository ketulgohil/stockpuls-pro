/**
 * Mock Equity Curve Data
 * Used for development and testing
 */

import type { EquityPoint } from '@/api/endpoints';

export function generateMockEquityCurve(
  days: number = 30,
  initialCapital: number = 1000000
): EquityPoint[] {
  const data: EquityPoint[] = [];
  let equity = initialCapital;
  let cash = initialCapital;
  const now = Date.now();

  for (let i = days; i >= 0; i--) {
    const timestamp = now - i * 86400000;
    // Slight positive drift with volatility
    const dailyChange = (Math.random() - 0.48) * 25000;
    equity += dailyChange;
    cash = equity - 50000; // Approx positions value
    const drawdown = Math.max(0, initialCapital - equity);
    const drawdownPct = (drawdown / initialCapital) * 100;

    data.push({
      timestamp,
      equity: Number(equity.toFixed(2)),
      cash: Number(cash.toFixed(2)),
      positionsValue: 50000,
      drawdown: Number(drawdown.toFixed(2)),
      drawdownPct: Number(drawdownPct.toFixed(2)),
    });
  }

  return data;
}

export const MOCK_EQUITY_CURVE = generateMockEquityCurve(30, 1000000);

export function generateIntradayEquityCurve(
  points: number = 390, // 6.5 hours * 60 minutes
  initialCapital: number = 1000000
): EquityPoint[] {
  const data: EquityPoint[] = [];
  let equity = initialCapital;
  let cash = initialCapital;
  const now = Date.now();
  const intervalMs = (6.5 * 60 * 60 * 1000) / points; // 6.5 hours in ms / points

  for (let i = points; i >= 0; i--) {
    const timestamp = now - i * intervalMs;
    // More volatility for intraday
    const change = (Math.random() - 0.5) * 5000;
    equity += change;
    cash = equity - 50000;
    const drawdown = Math.max(0, initialCapital - equity);
    const drawdownPct = (drawdown / initialCapital) * 100;

    data.push({
      timestamp,
      equity: Number(equity.toFixed(2)),
      cash: Number(cash.toFixed(2)),
      positionsValue: 50000,
      drawdown: Number(drawdown.toFixed(2)),
      drawdownPct: Number(drawdownPct.toFixed(2)),
    });
  }

  return data;
}