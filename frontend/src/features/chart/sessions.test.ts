import { describe, expect, it } from 'vitest';
import type { UTCTimestamp } from 'lightweight-charts';
import { chartHistoryOptions } from './history';
import { chartWatchlistExchange, exchangeScheduleOptions, exchangeSessionState, indianSessionRange, quoteBucket, quoteDisplayState, shouldRefreshCandlesForQuote } from './sessions';
import { chartInstrumentKey, sanitizePaneSymbols } from './workspace';

const seconds = (iso: string) => (Date.parse(iso) / 1000) as UTCTimestamp;

describe('exchange schedule polling', () => {
  it('keeps the daily schedule fresh by date without redundant background polling', () => {
    const options = exchangeScheduleOptions('2026-12-04');
    expect(options.staleTime).toBe(3_600_000);
    expect(options.refetchInterval).toBe(false);
  });
});

describe('chart instrument identity', () => {
  it('shares history and companion identity for NSE aliases and keeps BSE separate', () => {
    expect(chartHistoryOptions('RELIANCE.NS', '5m').queryKey).toEqual(chartHistoryOptions('RELIANCE', '5m').queryKey);
    expect(chartInstrumentKey('NIFTY 50')).toBe(chartInstrumentKey('^NSEI'));
    expect(sanitizePaneSymbols(['RELIANCE.NS', 'RELIANCE', 'RELIANCE.BO'])).toEqual(['RELIANCE.NS', 'RELIANCE.BO']);
  });
});

describe('live candle timestamps', () => {
  const day = '2026-12-04';
  const at = (time: string) => `${day}T${time}:00+05:30`;
  const now = Date.parse(at('16:00'));
  const schedule = {
    date: day,
    exchanges: { NSE: [{ start: at('09:15'), end: at('15:30') }] },
  };

  it('continues the historical candle grid and uses the IST date for daily candles', () => {
    const latest = seconds(at('10:15'));
    expect(quoteBucket(at('10:24'), '5m', 'NSE', schedule, latest, now)).toBe(seconds(at('10:20')));
    expect(quoteBucket(at('10:59'), '1h', 'NSE', schedule, latest, now)).toBe(latest);
    expect(quoteBucket(at('10:24'), '1d', 'NSE', schedule, day, now)).toBe(day);
  });

  it('places weekly and monthly live trades on the provider’s period starts', () => {
    expect(quoteBucket(at('10:24'), '1wk', 'NSE', schedule, '2026-11-23', now)).toBe('2026-11-30');
    expect(quoteBucket(at('10:24'), '1mo', 'NSE', schedule, '2026-11-01', now)).toBe('2026-12-01');
    expect(quoteBucket(at('15:38'), '1mo', 'NSE', schedule, '2026-12-01', now)).toBeUndefined();
  });

  it('allows a provider candle refresh for a closing print without creating an off-session bucket', () => {
    const quote = { price: 100, change: 1, changePercent: 1, receivedAt: now };
    expect(quoteBucket(at('15:38'), '15m', 'NSE', schedule, seconds(at('15:15')), now)).toBeUndefined();
    expect(shouldRefreshCandlesForQuote({ ...quote, tradeTimestamp: at('15:38') }, 'NSE', schedule, now)).toBe(true);
    expect(shouldRefreshCandlesForQuote({ ...quote, tradeTimestamp: at('09:14') }, 'NSE', schedule, now)).toBe(false);
    expect(shouldRefreshCandlesForQuote({ ...quote, tradeTimestamp: '2026-12-03T15:38:00+05:30' }, 'NSE', schedule, now)).toBe(false);
    expect(shouldRefreshCandlesForQuote(quote, 'NSE', schedule, Date.parse(at('14:30')))).toBe(true);
  });

  it('excludes pre-open, closing, stale, future and unmatched exchange quotes', () => {
    const latest = seconds(at('10:15'));
    expect(quoteBucket(at('09:14'), '5m', 'NSE', schedule, latest, now)).toBeUndefined();
    expect(quoteBucket(at('15:30'), '5m', 'NSE', schedule, latest, now)).toBeUndefined();
    expect(quoteBucket('2026-12-03T10:24:00+05:30', '5m', 'NSE', schedule, latest, now)).toBeUndefined();
    expect(quoteBucket(at('10:24'), '5m', 'NSE', schedule, latest, Date.parse(at('10:23')))).toBeUndefined();
    expect(quoteBucket(at('10:24'), '5m', 'BSE', schedule, latest, now)).toBeUndefined();
    expect(quoteBucket(at('10:24'), '5m', 'NSE', undefined, latest, now)).toBeUndefined();
  });

  it('skips a holiday and starts a weekend special session on its published grid', () => {
    const holiday = '2026-12-25T10:00:00+05:30';
    const previous = seconds('2026-12-24T15:25:00+05:30');
    expect(quoteBucket(holiday, '5m', 'NSE', { date: '2026-12-25', exchanges: {} }, previous, Date.parse(holiday))).toBeUndefined();
    const special = { date: '2026-11-08', exchanges: { NSE: [
      { start: '2026-11-08T14:20:00+05:30', end: '2026-11-08T15:30:00+05:30' },
    ] } };
    const trade = '2026-11-08T14:42:00+05:30';
    expect(quoteBucket(trade, '30m', 'NSE', special, seconds('2026-11-06T15:15:00+05:30'), Date.parse(trade)))
      .toBe(seconds('2026-11-08T14:20:00+05:30'));
  });
});

describe('quote and market status', () => {
  const now = Date.parse('2026-12-04T10:00:00+05:30');
  const quote = { price: 100, change: 1, changePercent: 1, receivedAt: now, tradeTimestamp: new Date(now).toISOString() };

  it('labels closed markets, delayed trades, stale receipts, and failed refreshes separately', () => {
    expect(quoteDisplayState(quote, now, 'Market open')).toBe('Current quote');
    expect(quoteDisplayState(quote, now, 'Market closed')).toBe('Last known price');
    expect(quoteDisplayState({ ...quote, tradeTimestamp: new Date(now - 180_000).toISOString() }, now, 'Market open')).toBe('No recent trade');
    expect(quoteDisplayState({ ...quote, receivedAt: now - 21_000 }, now, 'Market open')).toBe('Stale quote');
    expect(quoteDisplayState(quote, now, 'Market open', true)).toBe('Stale quote');
    expect(quoteDisplayState({ ...quote, tradeTimestamp: null }, now, 'Market open')).toBe('Trade time unavailable');
  });

  it('uses separate NSE and BSE windows for watchlist instruments', () => {
    const schedule = { date: '2026-12-04', exchanges: {
      NSE: [{ start: '2026-12-04T09:15:00+05:30', end: '2026-12-04T15:30:00+05:30' }],
      BSE: [],
    } };
    expect(exchangeSessionState(schedule, chartWatchlistExchange('RELIANCE.NS'), now)).toBe('Market open');
    expect(exchangeSessionState(schedule, chartWatchlistExchange('RELIANCE.BO'), now)).toBe('Market closed');
    expect(exchangeSessionState(undefined, chartWatchlistExchange('SENSEX'), now)).toBe('Schedule unavailable');
  });
});

describe('indianSessionRange', () => {
  it('computes logical ranges for Indian session segments on the latest intraday date', () => {
    const day = '2026-12-23';
    const times = ['09:05', '09:15', '09:20', '09:25', '10:30', '12:00', '14:45', '15:25'];
    const bars = times.map(hm => ({ time: seconds(`${day}T${hm}:00+05:30`) }));

    expect(indianSessionRange(bars, 'pre-open')).toEqual({ from: 0, to: 2 });
    expect(indianSessionRange(bars, 'first-15m')).toEqual({ from: 0, to: 4 });
    expect(indianSessionRange(bars, 'morning')).toEqual({ from: 0, to: 5 });
    expect(indianSessionRange(bars, 'lunch')).toEqual({ from: 4, to: 6 });
    expect(indianSessionRange(bars, 'last-hour')).toEqual({ from: 5, to: 7 });
    expect(indianSessionRange(bars, 'full-day')).toEqual({ from: 0, to: 7 });
    expect(indianSessionRange([{ time: '2026-12-23' }], 'morning')).toBeNull();
  });
});
