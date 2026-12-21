import { queryOptions } from '@tanstack/react-query';
import type { Time, UTCTimestamp } from 'lightweight-charts';
import { api } from '@/api/client';
import type { LiveQuote } from '@/api/liveQuotes';
import { chartInstrumentKey, RESOLUTIONS, type Resolution } from './workspace';

const EXCHANGE_DATE = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata' });

export const exchangeDate = (milliseconds: number) => EXCHANGE_DATE.format(milliseconds);

interface SessionWindow {
  start: string;
  end: string;
}

export interface ExchangeSchedule {
  date: string;
  exchanges: Record<string, SessionWindow[]>;
}

export function exchangeScheduleOptions(day: string) {
  return queryOptions({
    queryKey: ['chart-exchange-sessions', day],
    queryFn: ({ signal }) => api.get<ExchangeSchedule>('/market/sessions', { signal, params: { day } }),
    staleTime: 300_000,
    refetchInterval: 300_000,
  });
}

export function quoteBucket(
  timestamp: string | null | undefined,
  resolution: Resolution,
  exchange: string,
  schedule: ExchangeSchedule | undefined,
  lastCandleTime: Time,
  now: number,
): Time | undefined {
  if (!timestamp || !schedule) return;
  const milliseconds = Date.parse(timestamp);
  if (!Number.isFinite(milliseconds) || milliseconds > now ||
      schedule.date !== exchangeDate(now) || schedule.date !== exchangeDate(milliseconds)) return;

  for (const window of schedule.exchanges[exchange] ?? []) {
    const start = Date.parse(window.start);
    const end = Date.parse(window.end);
    if (!(start <= milliseconds && milliseconds < end)) continue;
    const interval = RESOLUTIONS[resolution].minutes * 60_000;
    if (!interval) {
      if (resolution === '1mo') return schedule.date.slice(0, 7) + '-01';
      if (resolution === '1wk') {
        const monday = new Date(schedule.date + 'T00:00:00Z');
        monday.setUTCDate(monday.getUTCDate() - ((monday.getUTCDay() + 6) % 7));
        return monday.toISOString().slice(0, 10);
      }
      return schedule.date;
    }
    // Continue the provider's candle grid when it already has bars in this window.
    const latest = typeof lastCandleTime === 'number' ? lastCandleTime * 1000 : NaN;
    const origin = latest >= start && latest <= milliseconds ? latest : start;
    return ((origin + Math.floor((milliseconds - origin) / interval) * interval) / 1000) as UTCTimestamp;
  }
}

/** An unplaceable trade can request authoritative candles without creating a synthetic bar. */
export function shouldRefreshCandlesForQuote(
  quote: LiveQuote, exchange: string, schedule: ExchangeSchedule | undefined, now: number,
) {
  if (quote.receivedAt === undefined || now - quote.receivedAt > 20_000) return false;
  const trade = Date.parse(quote.tradeTimestamp ?? '');
  if (Number.isFinite(trade)) {
    if (trade > now || exchangeDate(trade) !== exchangeDate(now)) return false;
    if (!schedule || schedule.date !== exchangeDate(now)) return true;
    return (schedule.exchanges[exchange] ?? []).some(window => trade >= Date.parse(window.start));
  }
  return exchangeSessionState(schedule, exchange, now) === 'Market open';
}

const TIMED_EXCHANGES = new Set(['NSE', 'BSE', 'NFO', 'BFO', 'CDS', 'BCD', 'MCX', 'NSCOM']);

export function exchangeSessionState(schedule: ExchangeSchedule | undefined, exchange: string | undefined, now: number) {
  if (!exchange || !schedule || schedule.date !== exchangeDate(now)) return 'Schedule unavailable';
  const windows = schedule.exchanges[exchange];
  if (!windows && !TIMED_EXCHANGES.has(exchange)) return 'Schedule unavailable';
  if (windows?.some(({ start, end }) => Date.parse(start) <= now && now < Date.parse(end))) return 'Market open';
  if (windows?.some(({ start }) => now < Date.parse(start))) return 'Awaiting session';
  return 'Market closed';
}


export function chartWatchlistExchange(symbol: string, exchange?: string) {
  if (exchange && TIMED_EXCHANGES.has(exchange)) return exchange;
  const instrument = chartInstrumentKey(symbol);
  if (/\.BO$|^\^BSESN$/.test(instrument)) return 'BSE';
  return instrument ? 'NSE' : undefined;
}

export function quoteDisplayState(quote: LiveQuote | undefined, now: number, session: string, failed = false) {
  if (!quote) return 'Quote unavailable';
  if (failed || quote.receivedAt === undefined || now - quote.receivedAt > 20_000) return 'Stale quote';
  if (session !== 'Market open') return 'Last known price';
  const traded = Date.parse(quote.tradeTimestamp ?? '');
  if (!Number.isFinite(traded) || traded > now + 5000) return 'Trade time unavailable';
  if (now - traded > 120_000) return 'No recent trade';
  return 'Current quote';
}
