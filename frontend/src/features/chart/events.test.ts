import { expect, it } from 'vitest';
import type { UTCTimestamp } from 'lightweight-charts';
import { buildChartEventMarkers, collectChartEvents } from './events';

const date = (value: string) => Date.parse(value);
const bar = (stamp: string) => ({ time: (date(stamp) / 1000) as UTCTimestamp, open: 1, high: 1, low: 1, close: 1 });
const now = date('2026-12-04T15:00:00+05:30');

it('accepts provider timestamps and limits filings to the selected instrument and exchange', () => {
  const headline = { title: 'Headline', published: date('2026-12-04T09:17:00+05:30'), link: 'javascript:alert(1)' };
  const filing = { subject: 'Dividend filing', publishedAt: '2026-12-04T03:48:00.000Z', pdfUrl: 'https://example.com/filing.pdf' };
  const events = collectChartEvents('RELIANCE.NS', 'NSE', [
    headline, headline, { title: 'Missing date' }, { title: 'Future', published: '2026-12-05' },
  ], [
    { ...filing, symbol: 'RELIANCE', exchange: 'NSE' },
    { ...filing, symbol: 'RELIANCE', exchange: 'BSE' },
    { ...filing, symbol: 'TCS', exchange: 'NSE' },
  ], now);
  expect(events.map(item => [item.kind, item.title, item.url])).toEqual([
    ['filing', 'Dividend filing', 'https://example.com/filing.pdf'], ['news', 'Headline', undefined],
  ]);
});

it('groups events on the same candle and delays records in a gap until the next candle', () => {
  const bars = [bar('2026-12-03T15:25:00+05:30'), bar('2026-12-04T09:15:00+05:30')];
  const events = collectChartEvents('RELIANCE', 'NSE', [
    { title: 'After the session', published: '2026-12-03T18:00:00+05:30' },
    { title: 'During the session', published: '2026-12-04T09:17:00+05:30' },
    { title: 'After the final loaded bar', published: '2026-12-04T09:25:00+05:30' },
  ], [], now);
  expect(buildChartEventMarkers(bars.slice(0, 1), '5m', events)).toEqual([]);
  const markers = buildChartEventMarkers(bars, '5m', events);
  expect(markers).toHaveLength(1);
  expect(markers[0].time).toBe(bars[1].time);
  expect(markers[0].events.map(item => item.title)).toEqual(['During the session', 'After the session']);
});

it('aligns date and weekly records by their IST calendar period', () => {
  const candle = { time: '2026-11-30', open: 1, high: 1, low: 1, close: 1 };
  const events = collectChartEvents('RELIANCE', 'NSE', [
    { title: 'UTC previous day', published: '2026-11-29T20:00:00Z' },
    { title: 'Date only', published: '2026-12-03' },
  ], [], now);
  expect(buildChartEventMarkers([candle], '1d', events)[0].events.map(item => item.title)).toEqual(['UTC previous day']);
  expect(buildChartEventMarkers([candle], '1wk', events)[0].events).toHaveLength(2);
});
