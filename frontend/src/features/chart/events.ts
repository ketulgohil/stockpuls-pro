import type { Time } from 'lightweight-charts';
import { exchangeDate } from './sessions';
import { drawingTimeMilliseconds } from './drawingTimeline';
import { RESOLUTIONS, type ChartBar, type Resolution } from './workspace';

export interface ChartNewsItem {
  title: string;
  published?: string | number;
  source?: string;
  summary?: string;
  link?: string;
}

export interface CorporateAnnouncement {
  exchange?: string;
  symbol?: string;
  subject?: string;
  category?: string;
  publishedAt?: string | number;
  pdfUrl?: string;
}

export interface ChartEvent {
  kind: 'news' | 'filing';
  title: string;
  time: number;
  source: string;
  category: string;
  summary?: string;
  url?: string;
  dateOnly: boolean;
}

export interface ChartEventMarker {
  id: string;
  time: Time;
  events: ChartEvent[];
}

const DAY = 86_400_000;
const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;
const ZONED_TIME = /(?:Z|[+-]\d{2}:?\d{2})$/i;
const bareSymbol = (value = '') => value.trim().toUpperCase().replace(/\.(?:NS|BO)$/, '');

function eventTime(value?: number | string) {
  if (typeof value === 'number' || (typeof value === 'string' && /^\d{10,13}$/.test(value))) {
    const stamp = Number(value);
    return stamp < 100_000_000_000 ? stamp * 1000 : stamp;
  }
  if (!value) return NaN;
  if (DATE_ONLY.test(value)) {
    const stamp = Date.parse(`${value}T00:00:00+05:30`);
    return Number.isFinite(stamp) && exchangeDate(stamp) === value ? stamp : NaN;
  }
  return ZONED_TIME.test(value) ? Date.parse(value) : NaN;
}

function sourceUrl(value?: string) {
  if (!value) return;
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' || url.protocol === 'http:') return url.href;
  } catch { /* The event can still be shown without an external link. */ }
}

export function collectChartEvents(
  instrument: string,
  exchange: string | undefined,
  headlines: readonly ChartNewsItem[],
  announcements: readonly CorporateAnnouncement[],
  now: number,
): ChartEvent[] {
  const unique = new Map<string, ChartEvent>();
  const add = (event: ChartEvent) => {
    if (!event.title || !Number.isFinite(event.time) || event.time <= 0 || event.time > now) return;
    const key = JSON.stringify([event.kind, event.url ?? event.title.toLowerCase(), event.time]);
    if (!unique.has(key)) unique.set(key, event);
  };
  for (const item of headlines) {
    add({ kind: 'news', title: item.title?.trim(), time: eventTime(item.published),
      source: item.source || 'News', category: 'News', summary: item.summary,
      url: sourceUrl(item.link), dateOnly: typeof item.published === 'string' && DATE_ONLY.test(item.published) });
  }
  for (const item of announcements) {
    const venue = item.exchange?.trim().toUpperCase();
    if (!exchange || venue !== exchange || bareSymbol(item.symbol) !== bareSymbol(instrument)) continue;
    add({ kind: 'filing', title: item.subject?.trim() ?? '', time: eventTime(item.publishedAt),
      source: venue, category: item.category || 'Corporate announcement', url: sourceUrl(item.pdfUrl),
      dateOnly: typeof item.publishedAt === 'string' && DATE_ONLY.test(item.publishedAt) });
  }
  return [...unique.values()].sort((a, b) => b.time - a.time);
}

function exchangePeriod(stamp: number, resolution: Resolution) {
  const day = exchangeDate(stamp);
  if (resolution === '1mo') return day.slice(0, 7);
  if (resolution !== '1wk') return day;
  const midnight = Date.parse(`${day}T00:00:00Z`);
  const offset = (new Date(midnight).getUTCDay() + 6) % 7;
  return new Date(midnight - offset * DAY).toISOString().slice(0, 10);
}

export function buildChartEventMarkers(
  bars: readonly ChartBar[], resolution: Resolution, events: readonly ChartEvent[],
): ChartEventMarker[] {
  if (!bars.length) return [];
  const interval = RESOLUTIONS[resolution].minutes * 60_000;
  const stamps = bars.map(bar => drawingTimeMilliseconds(bar.time));
  const periods = !interval ? new Map(stamps.map((stamp, index) => [exchangePeriod(stamp, resolution), index])) : undefined;
  const groups = new Map<number, ChartEventMarker>();

  for (const event of events) {
    let index: number | undefined;
    if (periods) {
      index = periods.get(exchangePeriod(event.time, resolution));
    } else if (event.time >= stamps[0] || exchangeDate(event.time) === exchangeDate(stamps[0])) {
      let low = 0;
      let high = stamps.length;
      while (low < high) {
        const middle = (low + high) >>> 1;
        if (stamps[middle] <= event.time) low = middle + 1;
        else high = middle;
      }
      // Out-of-session records go on the next available candle, never on a previous session.
      index = low > 0 && event.time - stamps[low - 1] < interval ? low - 1 : low;
    }

    if (index === undefined || index >= bars.length) continue;
    const marker = groups.get(index) ?? { id: `chart-event:${stamps[index]}`, time: bars[index].time, events: [] };
    marker.events.push(event);
    groups.set(index, marker);
  }

  return [...groups.entries()].sort(([a], [b]) => a - b).map(([, marker]) => marker);
}
