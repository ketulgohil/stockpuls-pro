/**
 * Mock Trades Data
 * Used for development and testing
 */

import type { Trade } from '@/api/endpoints';

export const MOCK_TRADES: Trade[] = [
  {
    id: 'trade-1',
    symbol: 'HDFCBANK',
    name: 'HDFC Bank',
    side: 'BUY',
    quantity: 40,
    entryPrice: 1720.00,
    exitPrice: 1755.00,
    pnl: 1400.00,
    pnlPct: 2.03,
    entryTime: Date.now() - 604800000,
    exitTime: Date.now() - 432000000,
    duration: 2880,
    tags: ['ORB', 'VWAP_Bounce'],
    notes: 'Clean ORB breakout with volume confirmation',
  },
  {
    id: 'trade-2',
    symbol: 'SBIN',
    name: 'State Bank of India',
    side: 'BUY',
    quantity: 100,
    entryPrice: 810.00,
    exitPrice: 795.00,
    pnl: -1500.00,
    pnlPct: -1.85,
    entryTime: Date.now() - 1209600000,
    exitTime: Date.now() - 1036800000,
    duration: 2880,
    tags: ['Breakout_Fail'],
    notes: 'False breakout, reversed at resistance',
  },
  {
    id: 'trade-3',
    symbol: 'BHARTIARTL',
    name: 'Bharti Airtel',
    side: 'BUY',
    quantity: 60,
    entryPrice: 1420.00,
    exitPrice: 1465.00,
    pnl: 2700.00,
    pnlPct: 3.17,
    entryTime: Date.now() - 1814400000,
    exitTime: Date.now() - 1641600000,
    duration: 2880,
    tags: ['Trend_Follow', 'EMA_Cross'],
    notes: 'EMA 20/50 golden cross, strong trend',
  },
  {
    id: 'trade-4',
    symbol: 'ITC',
    name: 'ITC Ltd',
    side: 'SELL',
    quantity: 200,
    entryPrice: 455.00,
    exitPrice: 440.00,
    pnl: 3000.00,
    pnlPct: 3.30,
    entryTime: Date.now() - 2419200000,
    exitTime: Date.now() - 2246400000,
    duration: 2880,
    tags: ['Short', 'Resistance_Rejection'],
    notes: 'Rejected at 52-week high, bearish divergence',
  },
  {
    id: 'trade-5',
    symbol: 'LT',
    name: 'Larsen & Toubro',
    side: 'BUY',
    quantity: 20,
    entryPrice: 3400.00,
    exitPrice: 3350.00,
    pnl: -1000.00,
    pnlPct: -1.47,
    entryTime: Date.now() - 3024000000,
    exitTime: Date.now() - 2851200000,
    duration: 2880,
    tags: ['Gap_Down'],
    notes: 'Gap down on weak guidance, stopped out',
  },
];

export function generateMockTrades(count: number = 20): Trade[] {
  const symbols = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'BHARTIARTL', 'ITC', 'LT', 'AXISBANK', 'KOTAKBANK', 'BAJFINANCE', 'MARUTI', 'ASIANPAINT', 'HINDUNILVR'];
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
    KOTAKBANK: 'Kotak Mahindra Bank',
    BAJFINANCE: 'Bajaj Finance',
    MARUTI: 'Maruti Suzuki',
    ASIANPAINT: 'Asian Paints',
    HINDUNILVR: 'Hindustan Unilever',
  };

  const tagOptions = ['ORB', 'VWAP_Bounce', 'Breakout', 'Trend_Follow', 'EMA_Cross', 'Gap_Up', 'Gap_Down', 'Resistance_Rejection', 'Support_Bounce', 'Momentum', 'Mean_Reversion'];
  const noteOptions = [
    'Clean breakout with volume confirmation',
    'Waited for pullback to VWAP',
    'False breakout, reversed at resistance',
    'Strong trend, EMA alignment',
    'Rejected at key resistance level',
    'Gap down on weak guidance',
    'Support held with buying volume',
    'Momentum continuation pattern',
    'Mean reversion to VWAP',
    'Followed plan, managed risk',
  ];

  return Array.from({ length: count }, (_, i) => {
    const symbol = symbols[Math.floor(Math.random() * symbols.length)];
    const side = Math.random() > 0.5 ? 'BUY' : 'SELL';
    const quantity = Math.floor(10 + Math.random() * 200);
    const entryPrice = 500 + Math.random() * 3500;
    const exitPrice = entryPrice * (0.95 + Math.random() * 0.1);
    const pnl = side === 'BUY'
      ? (exitPrice - entryPrice) * quantity
      : (entryPrice - exitPrice) * quantity;
    const pnlPct = (pnl / (entryPrice * quantity)) * 100;
    const entryTime = Date.now() - Math.floor(Math.random() * 30 * 86400000);
    const duration = Math.floor(60 + Math.random() * 5000);

    return {
      id: `trade-${i + 1}`,
      symbol,
      name: names[symbol] || symbol,
      side,
      quantity,
      entryPrice: Number(entryPrice.toFixed(2)),
      exitPrice: Number(exitPrice.toFixed(2)),
      pnl: Number(pnl.toFixed(2)),
      pnlPct: Number(pnlPct.toFixed(2)),
      entryTime,
      exitTime: entryTime + duration * 60000,
      duration,
      tags: Array.from({ length: 1 + Math.floor(Math.random() * 3) }, () =>
        tagOptions[Math.floor(Math.random() * tagOptions.length)]
      ),
      notes: noteOptions[Math.floor(Math.random() * noteOptions.length)],
    };
  });
}