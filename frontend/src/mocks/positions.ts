/**
 * Mock Positions Data
 * Used for development and testing
 */

import type { Position } from '@/api/endpoints';

export const MOCK_POSITIONS: Position[] = [
  {
    id: 'pos-1',
    symbol: 'RELIANCE',
    name: 'Reliance Industries',
    type: 'LONG',
    quantity: 50,
    entryPrice: 2945.20,
    currentPrice: 2980.40,
    mtm: 1760.00,
    unrealizedPnl: 1760.00,
    realizedPnl: 0,
    dayChange: 35.20,
    dayChangePct: 1.19,
    timestamp: Date.now() - 86400000,
  },
  {
    id: 'pos-2',
    symbol: 'TCS',
    name: 'Tata Consultancy',
    type: 'LONG',
    quantity: 25,
    entryPrice: 4080.50,
    currentPrice: 4120.10,
    mtm: 990.00,
    unrealizedPnl: 990.00,
    realizedPnl: 0,
    dayChange: 39.60,
    dayChangePct: 0.97,
    timestamp: Date.now() - 172800000,
  },
  {
    id: 'pos-3',
    symbol: 'INFY',
    name: 'Infosys',
    type: 'LONG',
    quantity: 30,
    entryPrice: 1860.00,
    currentPrice: 1845.00,
    mtm: -450.00,
    unrealizedPnl: -450.00,
    realizedPnl: 0,
    dayChange: -15.00,
    dayChangePct: -0.81,
    timestamp: Date.now() - 259200000,
  },
];

export function generateMockPositions(count: number = 10): Position[] {
  const symbols = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'BHARTIARTL', 'ITC', 'LT', 'AXISBANK'];
  const names: Record<string, string> = {
    RELIANCE: 'Reliance Industries',
    TCS: 'Tata Consultancy Services',
    INFY: 'Infosys',
    HDFCBANK: 'HDFC Bank',
    ICICIBANK: 'ICICI Bank',
    SBIN: 'State Bank of India',
    BHARTIARTL: 'Bharti Airtel',
    ITC: 'ITC Ltd',
    LT: 'Larsen & Toubro',
    AXISBANK: 'Axis Bank',
  };

  return Array.from({ length: count }, (_, i) => {
    const symbol = symbols[i % symbols.length];
    const entryPrice = 1000 + Math.random() * 4000;
    const currentPrice = entryPrice * (0.95 + Math.random() * 0.1);
    const quantity = Math.floor(10 + Math.random() * 100);
    const type = Math.random() > 0.5 ? 'LONG' : 'SHORT';
    const mtm = type === 'LONG'
      ? (currentPrice - entryPrice) * quantity
      : (entryPrice - currentPrice) * quantity;

    return {
      id: `pos-${i + 1}`,
      symbol,
      name: names[symbol] || symbol,
      type,
      quantity,
      entryPrice: Number(entryPrice.toFixed(2)),
      currentPrice: Number(currentPrice.toFixed(2)),
      mtm: Number(mtm.toFixed(2)),
      unrealizedPnl: Number(mtm.toFixed(2)),
      realizedPnl: 0,
      dayChange: Number((currentPrice * 0.02 * (Math.random() - 0.5)).toFixed(2)),
      dayChangePct: Number(((Math.random() - 0.5) * 4).toFixed(2)),
      timestamp: Date.now() - Math.floor(Math.random() * 7 * 86400000),
    };
  });
}