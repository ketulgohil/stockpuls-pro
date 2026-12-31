import { queryOptions } from '@tanstack/react-query';
import type { LogicalRange, UTCTimestamp } from 'lightweight-charts';
import { api } from '@/api/client';
import { exchangeDate } from './sessions';
import { chartInstrumentKey, RESOLUTIONS, type ChartBar, type Resolution } from './workspace';

type HistoryCandle = Omit<ChartBar, 'time'> & { time: string };

export function chartHistoryOptions(
  symbol: string,
  resolution: Resolution,
  sessionRefresh?: () => (() => void) | undefined,
) {
  const instrument = chartInstrumentKey(symbol);
  return queryOptions({
    queryKey: ['chart-history', instrument, resolution],
    queryFn: async ({ signal }) => {
      const completeSessionRefresh = sessionRefresh?.();
      const end = new Date();
      const config = RESOLUTIONS[resolution];
      const start = new Date(end.getTime() - config.days * 86400000);
      const data = await api.get<{ exchange: string; candles: HistoryCandle[] }>(`/stocks/${encodeURIComponent(instrument)}/history`, {
        signal, params: { resolution, from: start.toISOString(), to: end.toISOString(), limit: 3000,
          ...(completeSessionRefresh ? { refresh_session: true } : {}),
        },
      });
      const byTime = new Map<string | number, ChartBar>();
      for (const candle of data.candles) {
        const timestamp = Date.parse(candle.time);
        if (!Number.isFinite(timestamp) || ![candle.open, candle.high, candle.low, candle.close].every(Number.isFinite)) continue;
        const time = config.minutes === 0 ? exchangeDate(timestamp) : Math.floor(timestamp / 1000) as UTCTimestamp;
        byTime.set(time, { ...candle, time });
      }
      const candles = [...byTime.values()].sort((left, right) =>
        typeof left.time === 'number' && typeof right.time === 'number'
          ? left.time - right.time : String(left.time).localeCompare(String(right.time))
      );
      if (!signal.aborted) completeSessionRefresh?.();
      return { exchange: data.exchange, candles };
    },
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
}

/** Keep the same candle and fractional offset at the left edge when history is reconciled. */
export function reconcileVisibleRange(previous: ChartBar[], next: ChartBar[], range: LogicalRange): LogicalRange | undefined {
  const start = Math.max(0, Math.ceil(range.from));
  const end = Math.min(previous.length - 1, Math.floor(range.to));
  const nextIndexes = new Map(next.map((bar, index) => [bar.time, index]));
  for (let index = start; index <= end; index++) {
    const nextIndex = nextIndexes.get(previous[index].time);
    if (nextIndex !== undefined) {
      const offset = nextIndex - index;
      return {
        from: (range.from + offset) as LogicalRange['from'],
        to: (range.to + offset) as LogicalRange['to'],
      };
    }
  }
}
