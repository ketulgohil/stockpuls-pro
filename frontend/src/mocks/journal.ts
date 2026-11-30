/**
 * Mock Journal Entries Data
 * Used for development and testing
 */

import type { JournalEntry } from '@/api/endpoints';

export const MOCK_JOURNAL: JournalEntry[] = [
  {
    id: 'journal-1',
    tradeId: 'trade-1',
    symbol: 'HDFCBANK',
    date: Date.now() - 432000000,
    setup: 'ORB Breakout on 15m timeframe',
    thesis: 'Price broke 15m opening range high with 3.2x average volume. VWAP acting as support.',
    emotions: 'Confident, followed plan',
    lessons: 'Volume confirmation is key for ORB trades',
    rating: 5,
    tags: ['ORB', 'Win'],
  },
  {
    id: 'journal-2',
    tradeId: 'trade-2',
    symbol: 'SBIN',
    date: Date.now() - 1036800000,
    setup: 'Breakout above resistance',
    thesis: 'Stock breaking 52-week high on news',
    emotions: 'FOMO, chased the breakout',
    lessons: "Wait for pullback to VWAP, don't chase",
    rating: 2,
    tags: ['Breakout', 'Loss', 'Lesson'],
  },
  {
    id: 'journal-3',
    tradeId: 'trade-3',
    symbol: 'BHARTIARTL',
    date: Date.now() - 1641600000,
    setup: 'EMA 20/50 Golden Cross on Daily',
    thesis: 'Long-term trend reversal confirmed with volume surge. Holding for trend continuation.',
    emotions: 'Patient, let winner run',
    lessons: 'Trailing stop works well in trending markets',
    rating: 5,
    tags: ['Trend_Follow', 'Win', 'EMA'],
  },
  {
    id: 'journal-4',
    tradeId: 'trade-4',
    symbol: 'ITC',
    date: Date.now() - 2246400000,
    setup: 'Short at 52-week high resistance',
    thesis: 'Bearish divergence on RSI + rejection at all-time high. Risk/reward favorable for short.',
    emotions: 'Calm, predefined risk',
    lessons: 'Shorting at extremes requires tight stops',
    rating: 4,
    tags: ['Short', 'Win', 'Divergence'],
  },
  {
    id: 'journal-5',
    tradeId: 'trade-5',
    symbol: 'LT',
    date: Date.now() - 2851200000,
    setup: 'Gap down on earnings miss',
    thesis: 'Stock gapped down 5% on weak guidance. Attempted to catch falling knife.',
    emotions: 'Hopeful, didn\'t honor stop loss',
    lessons: 'Never average down on a gap down without confirmation',
    rating: 1,
    tags: ['Gap_Down', 'Loss', 'Lesson', 'Discipline'],
  },
];

export function generateMockJournal(count: number = 15): JournalEntry[] {
  const symbols = ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'BHARTIARTL', 'ITC', 'LT', 'AXISBANK'];

  const setups = [
    'ORB Breakout on 15m timeframe',
    'VWAP Reclaim with Volume',
    'EMA 20/50 Golden Cross',
    'Supertrend Flip Bullish',
    'Breakout above Resistance',
    'Support Retest with RSI Oversold',
    'Gap Up on Earnings Beat',
    'Flag Pattern Breakout',
    'Cup and Handle Completion',
    'Mean Reversion to VWAP',
  ];

  const theses = [
    'Strong volume confirmation on breakout',
    'Technical alignment across timeframes',
    'Fundamental catalyst with technical setup',
    'Institutional accumulation visible',
    'Risk/reward favorable at current levels',
    'Trend continuation pattern confirmed',
  ];

  const emotionsOptions = [
    'Confident, followed plan',
    'Anxious, but stuck to rules',
    'FOMO, chased the move',
    'Calm, predefined risk',
    'Frustrated, revenge trading urge',
    'Patient, let setup develop',
    'Greedy, didn\'t take partial profits',
    'Disciplined, honored stop loss',
  ];

  const lessonsOptions = [
    'Volume confirmation is key',
    "Wait for pullback, don't chase",
    'Trailing stops protect profits',
    'Never average down without confirmation',
    'Position sizing saves accounts',
    'Journal every trade, review weekly',
    'Emotional control = profitability',
    'Stick to your edge, avoid noise',
  ];

  const tagOptions = ['ORB', 'VWAP', 'EMA', 'Breakout', 'Trend', 'Reversal', 'Gap', 'Support', 'Resistance', 'Volume', 'RSI', 'Supertrend', 'Win', 'Loss', 'Lesson', 'Discipline'];

  return Array.from({ length: count }, (_, i) => {
    const symbol = symbols[Math.floor(Math.random() * symbols.length)];
    const isWin = Math.random() > 0.4;
    const rating = isWin ? 3 + Math.floor(Math.random() * 3) : 1 + Math.floor(Math.random() * 2);

    return {
      id: `journal-${i + 1}`,
      tradeId: `trade-${i + 1}`,
      symbol,
      date: Date.now() - Math.floor(Math.random() * 30 * 86400000),
      setup: setups[Math.floor(Math.random() * setups.length)],
      thesis: theses[Math.floor(Math.random() * theses.length)],
      emotions: emotionsOptions[Math.floor(Math.random() * emotionsOptions.length)],
      lessons: lessonsOptions[Math.floor(Math.random() * lessonsOptions.length)],
      rating,
      tags: Array.from({ length: 2 + Math.floor(Math.random() * 3) }, () =>
        tagOptions[Math.floor(Math.random() * tagOptions.length)]
      ),
    };
  });
}