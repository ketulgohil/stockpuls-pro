import type { Time } from 'lightweight-charts';
import { RESOLUTIONS, type ChartBar, type Resolution } from './workspace';

/** A daily candle's date names its NSE session, rather than UTC midnight. */
export function drawingTimeMilliseconds(time: Time): number {
  if (typeof time === 'number') return time * 1000;
  const date = typeof time === 'string'
    ? time
    : `${time.year}-${String(time.month).padStart(2, '0')}-${String(time.day).padStart(2, '0')}`;
  return Date.parse(date + 'T09:15:00+05:30');
}

function lastBarEnd(start: number, resolution: Resolution) {
  const interval = RESOLUTIONS[resolution].minutes;
  if (interval) return start + interval * 60000;
  if (resolution === '1d') return start + 375 * 60000;
  if (resolution === '1wk') return start + 7 * 86400000;
  const date = new Date(start);
  date.setUTCMonth(date.getUTCMonth() + 1, 1);
  return date.getTime();
}

/**
 * Keep the original anchor intact. Interpolate on the compressed candle axis
 * when the new interval does not contain an exact match for the anchor.
 */
export function drawingTimeline(bars: readonly ChartBar[], resolution: Resolution) {
  const times = bars.map(bar => drawingTimeMilliseconds(bar.time));
  return (time: Time, coordinate: (value: Time) => number | null): number | null => {
    const exact = coordinate(time);
    if (exact !== null) return exact;

    const timestamp = drawingTimeMilliseconds(time);
    if (!Number.isFinite(timestamp) || !times.length || timestamp < times[0]) return null;
    let low = 0;
    let high = times.length - 1;
    while (low < high) {
      const middle = Math.ceil((low + high) / 2);
      if (times[middle] <= timestamp) low = middle;
      else high = middle - 1;
    }

    const left = coordinate(bars[low].time);
    if (left === null) return null;
    const next = times[low + 1];
    if (next === undefined) {
      const end = lastBarEnd(times[low], resolution);
      if (timestamp >= end) return null;
      const previous = bars[low - 1];
      const previousX = previous ? coordinate(previous.time) : null;
      const step = previousX === null ? 0 : left - previousX;
      return left + step * (timestamp - times[low]) / (end - times[low]);
    }

    const right = coordinate(bars[low + 1].time);
    if (right === null) return left;
    return left + (right - left) * (timestamp - times[low]) / (next - times[low]);
  };
}
