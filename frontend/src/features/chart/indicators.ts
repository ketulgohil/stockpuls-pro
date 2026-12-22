import type { Time } from 'lightweight-charts';
import { exchangeDate } from './sessions';
import type { ChartBar, Indicator, IndicatorKind } from './workspace';

export interface Point { time: Time; value: number; color?: string }

function exponential(values: number[], period: number) {
  let current = 0;
  return values.map((value, index) => {
    current = index === 0 ? value : current + (value - current) * 2 / (period + 1);
    return current;
  });
}

export const indicatorName = (kind: IndicatorKind) => kind === 'Bands' ? 'Bollinger Bands' : kind;
export const indicatorPeriod = (kind: IndicatorKind) =>
  ({ RSI: 14, ATR: 14, ADX: 14, Supertrend: 10, 'Stochastic RSI': 14, 'Fibonacci Retracement': 50 } as Partial<Record<IndicatorKind, number>>)[kind] ?? 20;
export const configurableIndicators = new Set<IndicatorKind>([
  'EMA', 'SMA', 'RSI', 'Bands', 'ATR', 'ADX', 'Supertrend', 'Stochastic RSI', 'Fibonacci Retracement',
]);
export const separatePaneIndicators = new Set<IndicatorKind>(['RSI', 'MACD', 'ATR', 'ADX', 'Open Interest', 'Stochastic RSI', 'MSFG Bubble V1']);

const fibRatios = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];

export function indicatorLabels(indicator: Indicator): string[] {
  switch (indicator.kind) {
    case 'Bands': return ['Band mid', 'Band upper', 'Band lower'];
    case 'MACD': return ['MACD', 'MACD signal', 'MACD histogram'];
    case 'ADX': return ['ADX', '+DI', '−DI'];
    case 'Pivot Points': return ['Pivot', 'R1', 'S1', 'R2', 'S2', 'R3', 'S3'];
    case 'Fibonacci Retracement': return fibRatios.map(ratio => `Fib ${(ratio * 100).toFixed(1)}%`);
    case 'Stochastic RSI': return ['Stoch RSI %K', 'Stoch RSI %D'];
    case 'Ichimoku Cloud': return ['Conversion', 'Base', 'Span A', 'Span B', 'Lagging'];
    case 'AGP123R 1-2-3': return ['P1 Invalidation', 'P2 Break Level', 'P3 Hold'];
    case 'MSFG Bubble V1': return ['MSFG State (0–100)', 'Extreme Greed (75)', 'Extreme Fear (25)'];
    default: return [configurableIndicators.has(indicator.kind) ? `${indicator.kind} ${indicator.period}` : indicator.kind];
  }
}

function wilder(values: number[], period: number) {
  let count = 0;
  let total = 0;
  return values.map(value => {
    if (!Number.isFinite(value)) return NaN;
    count++;
    total = count <= period ? total + value : total - total / period + value;
    return count >= period ? total / period : NaN;
  });
}

function rangeOf(bars: ChartBar[]) {
  const high = Math.max(...bars.map(bar => bar.high));
  const low = Math.min(...bars.map(bar => bar.low));
  return { high, low };
}

export function ichimokuValues(bars: ChartBar[]) {
  const midpoint = (length: number) => bars.map((_, i) => {
    if (i < length - 1) return NaN;
    const { high, low } = rangeOf(bars.slice(i - length + 1, i + 1));
    return (high + low) / 2;
  });
  const conversion = midpoint(9);
  const base = midpoint(26);
  return { conversion, base, spanA: conversion.map((value, i) => (value + base[i]) / 2), spanB: midpoint(52) };
}

function pivotLevels(high: number, low: number, close: number) {
  const pivot = (high + low + close) / 3;
  return [pivot, 2 * pivot - low, 2 * pivot - high, pivot + high - low, pivot - high + low,
    high + 2 * (pivot - low), low - 2 * (high - pivot)];
}

export function volumeProfile(bars: ChartBar[], binCount = 24) {
  const traded = bars.filter(bar => Number.isFinite(bar.volume) && bar.volume! > 0);
  if (!traded.length) return [];
  const { high, low } = rangeOf(traded);
  if (high === low) return [{ low, high, volume: traded.reduce((sum, bar) => sum + (bar.volume ?? 0), 0) }];
  const step = (high - low) / binCount;
  const bins = Array.from({ length: binCount }, (_, i) => ({ low: low + i * step, high: low + (i + 1) * step, volume: 0 }));
  for (const bar of traded) {
    const volume = bar.volume ?? 0;
    if (bar.high === bar.low) {
      bins[Math.min(binCount - 1, Math.floor((bar.low - low) / step))].volume += volume;
      continue;
    }
    for (const bin of bins) {
      const overlap = Math.max(0, Math.min(bin.high, bar.high) - Math.max(bin.low, bar.low));
      bin.volume += volume * overlap / (bar.high - bar.low);
    }
  }
  return bins;
}

export interface Agp123rSignal {
  time: Time;
  direction: 'bullish' | 'bearish';
  entry: number;
  stop: number;
  target: number;
}

export function agp123rSignals(bars: ChartBar[]): Agp123rSignal[] {
  const left = 2;
  const right = 2;
  const breakBufAtr = 0.05;
  const pocketAtr = 0.30;
  const invBufAtr = 0.15;
  const minLegAtr = 0.65;
  const minRet = 0.10;
  const maxRet = 0.90;
  const retestWindow = 40;
  const rr = 3.0;

  const closes = bars.map(bar => bar.close);
  const trueRange = bars.map((bar, i) => i
    ? Math.max(bar.high - bar.low, Math.abs(bar.high - closes[i - 1]), Math.abs(bar.low - closes[i - 1]))
    : bar.high - bar.low);
  const atr = wilder(trueRange, 14);
  const pivots: Array<{ kind: 'high' | 'low'; price: number }> = [];
  interface ActiveStructure {
    direction: 'bullish' | 'bearish';
    p1: number;
    p2: number;
    p3: number;
    phase: 'armed' | 'broken';
    breakIndex: number;
    armedIndex: number;
  }
  let armed: ActiveStructure[] = [];
  const signals: Agp123rSignal[] = [];
  const emittedKeys = new Set<string>();

  for (let i = 0; i < bars.length; i++) {
    const bar = bars[i];
    const barAtr = atr[i];
    const c = i - right;
    if (c >= left && c + right < bars.length) {
      const hi = bars[c].high;
      const lo = bars[c].low;
      let isHigh = true;
      let isLow = true;
      for (let j = c - left; j <= c + right; j++) {
        if (j === c) continue;
        if (bars[j].high >= hi) isHigh = false;
        if (bars[j].low <= lo) isLow = false;
      }
      if (isHigh) pivots.push({ kind: 'high', price: hi });
      if (isLow) pivots.push({ kind: 'low', price: lo });
      if (pivots.length >= 3 && Number.isFinite(barAtr) && barAtr > 0) {
        const [a, b, d] = pivots.slice(-3);
        const leg = Math.abs(b.price - a.price);
        const bullish = a.kind === 'low' && b.kind === 'high' && d.kind === 'low' && d.price > a.price && d.price < b.price;
        const bearish = a.kind === 'high' && b.kind === 'low' && d.kind === 'high' && d.price < a.price && d.price > b.price;
        if ((bullish || bearish) && leg >= minLegAtr * barAtr) {
          const ret = Math.abs(b.price - d.price) / leg;
          if (ret >= minRet && ret <= maxRet) {
            armed.push({
              direction: bullish ? 'bullish' : 'bearish',
              p1: a.price,
              p2: b.price,
              p3: d.price,
              phase: 'armed',
              breakIndex: -1,
              armedIndex: i,
            });
          }
        }
      }
    }

    if (!Number.isFinite(barAtr) || barAtr <= 0) continue;
    const nextArmed: ActiveStructure[] = [];
    for (const st of armed) {
      if (i - st.armedIndex > 160) continue;
      if (st.phase === 'armed') {
        if (st.direction === 'bullish') {
          if (bar.low < st.p1 - invBufAtr * barAtr) continue;
          if (bar.close > st.p2 + breakBufAtr * barAtr) {
            st.phase = 'broken';
            st.breakIndex = i;
          }
        } else {
          if (bar.high > st.p1 + invBufAtr * barAtr) continue;
          if (bar.close < st.p2 - breakBufAtr * barAtr) {
            st.phase = 'broken';
            st.breakIndex = i;
          }
        }
        nextArmed.push(st);
      } else {
        if (i - st.breakIndex > retestWindow) continue;
        if (st.direction === 'bullish') {
          if (bar.close < st.p3 - invBufAtr * barAtr) continue;
          if (bar.low <= st.p2 + pocketAtr * barAtr && bar.close > st.p2) {
            const key = `${String(bar.time)}:bullish`;
            const stop = st.p3 - invBufAtr * barAtr;
            const risk = bar.close - stop;
            if (risk > 0 && !emittedKeys.has(key)) {
              emittedKeys.add(key);
              signals.push({ time: bar.time, direction: 'bullish', entry: bar.close, stop, target: bar.close + rr * risk });
            }
            continue;
          }
        } else {
          if (bar.close > st.p3 + invBufAtr * barAtr) continue;
          if (bar.high >= st.p2 - pocketAtr * barAtr && bar.close < st.p2) {
            const key = `${String(bar.time)}:bearish`;
            const stop = st.p3 + invBufAtr * barAtr;
            const risk = stop - bar.close;
            if (risk > 0 && !emittedKeys.has(key)) {
              emittedKeys.add(key);
              signals.push({ time: bar.time, direction: 'bearish', entry: bar.close, stop, target: bar.close - rr * risk });
            }
            continue;
          }
        }
        nextArmed.push(st);
      }
    }
    armed = nextArmed;
  }
  return signals;
}

export function indicatorData(bars: ChartBar[], indicator: Indicator): Point[][] {
  const { kind } = indicator;
  const period = Math.round(indicator.period);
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
    return [bars.flatMap(bar => {
      if (typeof bar.time !== 'number') return [];
      const next = exchangeDate(bar.time * 1000);
      if (next !== date) { volume = 0; sum = 0; date = next; }
      volume += bar.volume ?? 0;
      sum += (bar.high + bar.low + bar.close) / 3 * (bar.volume ?? 0);
      return volume ? [{ time: bar.time, value: sum / volume }] : [];
    })];
  }
  if (kind === 'RSI' || kind === 'Stochastic RSI') {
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
    if (kind === 'RSI') return [points(values)];
    const raw = values.map((value, i) => {
      if (i < 2 * period - 1) return NaN;
      const window = values.slice(i - period + 1, i + 1);
      const low = Math.min(...window);
      const high = Math.max(...window);
      return high === low ? 0 : 100 * (value - low) / (high - low);
    });
    const smooth = (source: number[]) => source.map((value, i) => (value + source[i - 1] + source[i - 2]) / 3);
    const k = smooth(raw);
    return [points(k), points(smooth(k))];
  }
  if (kind === 'Open Interest') return [bars.flatMap(bar =>
    typeof bar.open_interest === 'number' && Number.isFinite(bar.open_interest) && bar.open_interest >= 0
      ? [{ time: bar.time, value: bar.open_interest }] : []
  )];
  if (kind === 'Volume Profile') return [];
  if (kind === 'Pivot Points') {
    let active: { date: string; high: number; low: number; close: number } | undefined;
    let levels = Array<number>(7).fill(NaN);
    const rows = bars.map(bar => {
      const date = typeof bar.time === 'number' ? exchangeDate(bar.time * 1000) : String(bar.time);
      if (active?.date === date) {
        active.high = Math.max(active.high, bar.high);
        active.low = Math.min(active.low, bar.low);
        active.close = bar.close;
      } else {
        if (active) levels = pivotLevels(active.high, active.low, active.close);
        active = { date, high: bar.high, low: bar.low, close: bar.close };
      }
      return levels;
    });
    return levels.map((_, index) => points(rows.map(row => row[index])));
  }
  if (kind === 'Fibonacci Retracement') {
    const ranges = bars.map((_, i) => {
      if (i < period - 1) return undefined;
      const window = bars.slice(i - period + 1, i + 1);
      const { high, low } = rangeOf(window);
      const rising = window.findIndex(bar => bar.high === high) >= window.findIndex(bar => bar.low === low);
      return { high, low, rising };
    });
    return fibRatios.map(ratio => points(ranges.map(range => range
      ? range.rising ? range.high - ratio * (range.high - range.low) : range.low + ratio * (range.high - range.low)
      : NaN)));
  }
  if (kind === 'Ichimoku Cloud') {
    const { conversion, base, spanA, spanB } = ichimokuValues(bars);
    return [points(conversion), points(base),
      points(bars.map((_, i) => spanA[i - 26])),
      points(bars.map((_, i) => spanB[i - 26])),
      points(bars.map((_, i) => closes[i + 26]))];
  }
  if (kind === 'MSFG Bubble V1') {
    // Approximate Market State Fear & Greed (0-100) from Fast/Slow EMA spread + DMI/ADX momentum
    const fastEma = exponential(closes, 9);
    const slowEma = exponential(closes, 21);
    const diLen = 14;
    const trueRange = bars.map((bar, i) => i
      ? Math.max(bar.high - bar.low, Math.abs(bar.high - closes[i - 1]), Math.abs(bar.low - closes[i - 1]))
      : bar.high - bar.low);
    trueRange[0] = NaN;
    const atr = wilder(trueRange, diLen);
    const moves = bars.map((bar, i) => i ? [bar.high - bars[i - 1].high, bars[i - 1].low - bar.low] : [NaN, NaN]);
    const directional = (idx: number) => wilder(moves.map(([up, down], i) => {
      if (!i) return NaN;
      const move = idx === 0 ? up : down;
      return move > Math.max(0, idx === 0 ? down : up) ? move : 0;
    }), diLen).map((v, i) => (atr[i] ? 100 * v / atr[i] : 0));
    const plus = directional(0);
    const minus = directional(1);
    const state = bars.map((_, i) => {
      if (!Number.isFinite(atr[i]) || atr[i] <= 0 || !Number.isFinite(plus[i]) || !Number.isFinite(minus[i])) return NaN;
      const diDiff = (plus[i] - minus[i]) / Math.max(1, plus[i] + minus[i]); // -1..1
      const maSpread = (fastEma[i] - slowEma[i]) / Math.max(atr[i], 1e-6); // normalized by ATR
      const clampedMa = Math.max(-2, Math.min(2, maSpread)) / 2; // -1..1
      const raw = 50 + 30 * diDiff + 20 * clampedMa;
      return Math.max(0, Math.min(100, raw));
    });
    const smooth = exponential(state.map(v => Number.isFinite(v) ? v : 50), 5).map((v, i) => Number.isFinite(state[i]) ? v : NaN);
    return [
      points(smooth),
      points(bars.map(() => 75)),
      points(bars.map(() => 25)),
    ];
  }
  if (kind === 'AGP123R 1-2-3') {
    const left = 2;
    const right = 2;
    const trueRange = bars.map((bar, i) => i
      ? Math.max(bar.high - bar.low, Math.abs(bar.high - closes[i - 1]), Math.abs(bar.low - closes[i - 1]))
      : bar.high - bar.low);
    const atr = wilder(trueRange, 14);
    const pivots: Array<{ kind: 'high' | 'low'; price: number }> = [];
    const p1Line: number[] = Array(bars.length).fill(NaN);
    const p2Line: number[] = Array(bars.length).fill(NaN);
    const p3Line: number[] = Array(bars.length).fill(NaN);
    let curP1 = NaN;
    let curP2 = NaN;
    let curP3 = NaN;
    for (let i = 0; i < bars.length; i++) {
      const c = i - right;
      if (c >= left && c + right < bars.length) {
        const hi = bars[c].high;
        const lo = bars[c].low;
        let isHigh = true;
        let isLow = true;
        for (let j = c - left; j <= c + right; j++) {
          if (j === c) continue;
          if (bars[j].high >= hi) isHigh = false;
          if (bars[j].low <= lo) isLow = false;
        }
        if (isHigh) pivots.push({ kind: 'high', price: hi });
        if (isLow) pivots.push({ kind: 'low', price: lo });
        if (pivots.length >= 3 && Number.isFinite(atr[i]) && atr[i] > 0) {
          const [a, b, d] = pivots.slice(-3);
          const leg = Math.abs(b.price - a.price);
          const bullish = a.kind === 'low' && b.kind === 'high' && d.kind === 'low' && d.price > a.price && d.price < b.price;
          const bearish = a.kind === 'high' && b.kind === 'low' && d.kind === 'high' && d.price < a.price && d.price > b.price;
          if ((bullish || bearish) && leg >= 0.65 * atr[i]) {
            const ret = Math.abs(b.price - d.price) / leg;
            if (ret >= 0.10 && ret <= 0.90) {
              curP1 = a.price;
              curP2 = b.price;
              curP3 = d.price;
            }
          }
        }
      }
      p1Line[i] = curP1;
      p2Line[i] = curP2;
      p3Line[i] = curP3;
    }
    return [points(p1Line), points(p2Line), points(p3Line)];
  }
  if (kind === 'ATR' || kind === 'ADX' || kind === 'Supertrend') {
    const trueRange = bars.map((bar, i) => i
      ? Math.max(bar.high - bar.low, Math.abs(bar.high - closes[i - 1]), Math.abs(bar.low - closes[i - 1]))
      : bar.high - bar.low);
    if (kind === 'ADX') trueRange[0] = NaN;
    const atr = wilder(trueRange, period);
    if (kind === 'ATR') return [points(atr)];
    if (kind === 'ADX') {
      const moves = bars.map((bar, i) => i ? [bar.high - bars[i - 1].high, bars[i - 1].low - bar.low] : [NaN, NaN]);
      const directional = (index: number) => wilder(moves.map(([up, down], i) => {
        if (!i) return NaN;
        const move = index === 0 ? up : down;
        return move > Math.max(0, index === 0 ? down : up) ? move : 0;
      }), period).map((value, i) => atr[i] === 0 ? 0 : 100 * value / atr[i]);
      const plus = directional(0);
      const minus = directional(1);
      const dx = plus.map((value, i) => {
        const sum = value + minus[i];
        return sum === 0 ? 0 : 100 * Math.abs(value - minus[i]) / sum;
      });
      return [points(wilder(dx, period)), points(plus), points(minus)];
    }
    let upper = NaN;
    let lower = NaN;
    let rising = false;
    return [bars.flatMap((bar, i) => {
      if (!Number.isFinite(atr[i])) return [];
      const midpoint = (bar.high + bar.low) / 2;
      const nextUpper = midpoint + 3 * atr[i];
      const nextLower = midpoint - 3 * atr[i];
      upper = !Number.isFinite(upper) || nextUpper < upper || closes[i - 1] > upper ? nextUpper : upper;
      lower = !Number.isFinite(lower) || nextLower > lower || closes[i - 1] < lower ? nextLower : lower;
      rising = rising ? bar.close >= lower : bar.close > upper;
      return [{ time: bar.time, value: rising ? lower : upper, color: rising ? undefined : '#ef4444' }];
    })];
  }
  const fast = exponential(closes, 12);
  const slow = exponential(closes, 26);
  const macd = fast.map((value, index) => value - slow[index]);
  const signal = exponential(macd, 9);
  return [points(macd, 25), points(signal, 33), points(macd.map((value, i) => value - signal[i]), 33)];
}
