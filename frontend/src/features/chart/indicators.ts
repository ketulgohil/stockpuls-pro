import type { Time } from 'lightweight-charts';
import type { ChartBar, Indicator } from './workspace';

export interface Point { time: Time; value: number; color?: string }

function exponential(values: number[], period: number) {
  let current = 0;
  return values.map((value, index) => {
    current = index === 0 ? value : current + (value - current) * 2 / (period + 1);
    return current;
  });
}

export function indicatorData(bars: ChartBar[], indicator: Indicator): Point[][] {
  const { kind, period } = indicator;
  const closes = bars.map(bar => bar.close);
  const points = (values: number[], offset = 0) =>
    values.flatMap((value, i) => i >= offset && Number.isFinite(value) ? [{ time: bars[i].time, value }] : []);
  if (kind === 'Volume') return [bars.map(bar => ({
    time: bar.time, value: bar.volume ?? 0,
  }))];
  if (kind === 'EMA') return [points(exponential(closes, period), period - 1)];
  if (kind === 'SMA' || kind === 'Bands') {
    const means = closes.map((_, index) => {
      if (index < period - 1) return NaN;
      return closes.slice(index - period + 1, index + 1).reduce((sum, value) => sum + value, 0) / period;
    });
    if (kind === 'SMA') return [points(means)];
    const sigma = means.map((mean, index) =>
      Math.sqrt(closes.slice(Math.max(0, index - period + 1), index + 1).reduce((sum, value) => sum + (value - mean) ** 2, 0) / period)
    );
    return [points(means), points(means.map((mean, i) => mean + 2 * sigma[i])), points(means.map((mean, i) => mean - 2 * sigma[i]))];
  }
  if (kind === 'VWAP') {
    let date = '';
    let volume = 0;
    let sum = 0;
    const exchangeDate = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata' });
    return [bars.flatMap(bar => {
      if (typeof bar.time !== 'number') return [];
      const next = exchangeDate.format(bar.time * 1000);
      if (next !== date) { volume = 0; sum = 0; date = next; }
      volume += bar.volume ?? 0;
      sum += (bar.high + bar.low + bar.close) / 3 * (bar.volume ?? 0);
      return volume ? [{ time: bar.time, value: sum / volume }] : [];
    })];
  }
  if (kind === 'RSI') {
    let gain = 0;
    let loss = 0;
    const values = closes.map((value, index) => {
      if (!index) return NaN;
      const change = value - closes[index - 1];
      const up = Math.max(change, 0);
      const down = Math.max(-change, 0);
      if (index <= period) { gain += up / period; loss += down / period; }
      else { gain = (gain * (period - 1) + up) / period; loss = (loss * (period - 1) + down) / period; }
      if (index < period) return NaN;
      return loss ? 100 - 100 / (1 + gain / loss) : gain ? 100 : 50;
    });
    return [points(values)];
  }
  const fast = exponential(closes, 12);
  const slow = exponential(closes, 26);
  const macd = fast.map((value, index) => value - slow[index]);
  return [points(macd, 25), points(exponential(macd, 9), 33)];
}
