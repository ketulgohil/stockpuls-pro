import type { Trade } from '@/api/endpoints';
import type { Trial } from './paperAutoTrial';

export interface PerformanceTrade {
  id: string;
  symbol: string;
  side: 'Long' | 'Short';
  closedAt: number;
  quantity: number;
  entryPrice: number;
  exitPrice: number | null;
  pnl: number;
  detail?: string | null;
}

const exchangeDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata' });
const dayMs = 86_400_000;

export function browserPerformanceTrades(trades: Trade[]): PerformanceTrade[] {
  return trades.map(trade => ({
    id: trade.id,
    symbol: trade.symbol,
    // The browser ledger stores the closing order's side.
    side: trade.side === 'SELL' ? 'Long' : 'Short',
    closedAt: trade.exitTime,
    quantity: trade.quantity,
    entryPrice: trade.entryPrice,
    exitPrice: trade.exitPrice,
    pnl: trade.pnl,
  }));
}

export function autoPerformanceTrades(trial?: Trial): PerformanceTrade[] {
  return (trial?.positions ?? []).filter(position => position.status === 'CLOSED').map(position => ({
    id: position.id,
    symbol: position.symbol,
    side: 'Long',
    closedAt: Date.parse(position.closed_at ?? ''),
    quantity: position.quantity,
    entryPrice: position.entry_price,
    exitPrice: position.exit_price,
    pnl: position.realized_pnl,
    detail: position.exit_reason?.toLowerCase().replaceAll('_', ' '),
  }));
}

export function performanceReport(source: PerformanceTrade[], days: number, symbol: string, now = Date.now()) {
  const firstDay = days ? Date.parse(exchangeDay.format(now)) - (days - 1) * dayMs : -Infinity;
  const trades = source.filter(trade =>
    Number.isFinite(trade.closedAt) && trade.closedAt > 0 && trade.closedAt <= now &&
    Number.isFinite(trade.pnl) && Number.isFinite(trade.quantity) && trade.quantity > 0 &&
    Number.isFinite(trade.entryPrice) && trade.entryPrice > 0 &&
    (!symbol || trade.symbol === symbol) && Date.parse(exchangeDay.format(trade.closedAt)) >= firstDay
  ).sort((a, b) => a.closedAt - b.closedAt);

  const returnBands = [
    { upper: -5, label: 'Below −5%' }, { upper: -1, label: '−5% to below −1%' },
    { upper: 0, label: '−1% to below 0%' }, { upper: 1, label: '0% to below 1%' },
    { upper: 5, label: '1% to below 5%' }, { upper: Infinity, label: '5% and above' },
  ].map(band => ({ ...band, count: 0 }));
  const sessionTotals = new Map<string, number>();
  const bySymbol = new Map<string, { symbol: string; count: number; tradedValue: number; pnl: number }>();
  let wins = 0;
  let losses = 0;
  let grossProfit = 0;
  let grossLoss = 0;
  for (const trade of trades) {
    const day = exchangeDay.format(trade.closedAt);
    sessionTotals.set(day, (sessionTotals.get(day) ?? 0) + trade.pnl);
    const row = bySymbol.get(trade.symbol) ?? { symbol: trade.symbol, count: 0, tradedValue: 0, pnl: 0 };
    row.count++;
    const entryValue = trade.quantity * trade.entryPrice;
    row.tradedValue += entryValue;
    const returnPct = 100 * trade.pnl / entryValue;
    const band = returnBands.find(group => returnPct < group.upper) ?? returnBands[returnBands.length - 1];
    band.count++;
    row.pnl += trade.pnl;
    bySymbol.set(trade.symbol, row);
    if (trade.pnl > 0) {
      wins++;
      grossProfit += trade.pnl;
    }
    if (trade.pnl < 0) {
      losses++;
      grossLoss -= trade.pnl;
    }
  }

  let cumulative = 0;
  let peak = 0;
  let maxDrawdown = 0;
  const sessions = Array.from(sessionTotals, ([day, daily]) => {
    cumulative += daily;
    peak = Math.max(peak, cumulative);
    const drawdown = cumulative - peak;
    maxDrawdown = Math.max(maxDrawdown, -drawdown);
    return { day, daily, cumulative, drawdown };
  });

  return {
    trades: trades.reverse(), sessions, returnBands, wins, losses, flat: trades.length - wins - losses,
    total: cumulative, maxDrawdown,
    winRate: trades.length ? 100 * wins / trades.length : null,
    profitFactor: grossLoss > 0 ? grossProfit / grossLoss : null,
    average: trades.length ? cumulative / trades.length : null,
    symbols: Array.from(bySymbol.values()).sort((a, b) => b.tradedValue - a.tradedValue),
  };
}
