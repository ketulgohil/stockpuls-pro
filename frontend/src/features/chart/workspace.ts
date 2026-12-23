import type { LogicalRange, Time } from 'lightweight-charts';

export const RESOLUTIONS = {
  '1m': { label: '1 min', days: 7, minutes: 1 },
  '3m': { label: '3 min', days: 10, minutes: 3 },
  '5m': { label: '5 min', days: 14, minutes: 5 },
  '15m': { label: '15 min', days: 28, minutes: 15 },
  '30m': { label: '30 min', days: 56, minutes: 30 },
  '1h': { label: '1 hour', days: 84, minutes: 60 },
  '2h': { label: '2 hours', days: 84, minutes: 120 },
  '4h': { label: '4 hours', days: 84, minutes: 240 },
  '1d': { label: '1 day', days: 730, minutes: 0 },
  '1wk': { label: '1 week', days: 1825, minutes: 0 },
  '1mo': { label: '1 month', days: 3650, minutes: 0 },
} as const;

export type Resolution = keyof typeof RESOLUTIONS;
export type ChartPriceScale = 'linear' | 'logarithmic';
export type ChartType = 'candles' | 'bars' | 'line' | 'area';
export interface ChartBar {
  time: Time;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
  open_interest?: number | null;
}
export const INDICATOR_KINDS = [
  'VWAP', 'RSI', 'EMA', 'MACD', 'Supertrend', 'Volume', 'Bands', 'ATR', 'ADX',
  'Pivot Points', 'CPR', 'ORB', 'Relative Volume', 'OBV', 'MFI', 'Stochastic', 'BB Width',
  'Fibonacci Retracement', 'Open Interest', 'Volume Profile', 'Stochastic RSI', 'Ichimoku Cloud', 'SMA',
  'AGP123R 1-2-3',
  'MSFG Bubble V1',
] as const;
export type IndicatorKind = typeof INDICATOR_KINDS[number];
export interface Indicator {
  id: string;
  kind: IndicatorKind;
  period: number;
  color: string;
  visible: boolean;
}
export const DRAWING_POINTS = { horizontal: 1, trend: 2, channel: 3, rectangle: 2, ellipse: 2, fibonacci: 2, vertical: 1, text: 1, measure: 3 } as const;
export type DrawKind = keyof typeof DRAWING_POINTS;
export interface DrawPoint { time: Time; price: number }
export interface Drawing {
  id: string;
  kind: DrawKind;
  symbol: string;
  resolution: Resolution;
  points: DrawPoint[];
  color: string;
  text?: string;
  paperPositionId?: string;
  visible: boolean;
  locked: boolean;
  createdAt: string;
  updatedAt: string;
}
export interface Workspace {
  version: 1;
  symbol: string;
  resolution: Resolution;
  chartType: ChartType;
  range: number;
  visible: Record<string, LogicalRange>;
  paneHeights: Record<string, number>;
  indicators: Indicator[];
  drawings: Drawing[];
  favorites: Resolution[];
  recent: string[];
  watchlist: boolean;
  theme: 'inherit' | 'dark' | 'light';
  groups: { id: string; name: string; symbols: string[] }[];
  priceLine: boolean;
  eventMarkers: boolean;
  priceScale: ChartPriceScale;
  pricePaneLayout: 'single' | 'multi';
  paneSymbols: string[];
}

export const MAX_COMPANION_PANES = 3;
export const WORKSPACE_KEY = 'stockpulse-react-chart-v1';
export const DEFAULT_WORKSPACE: Workspace = {
  version: 1, symbol: 'RELIANCE', resolution: '15m', chartType: 'candles', range: 0,
  visible: {}, paneHeights: {}, indicators: [], drawings: [], favorites: ['5m', '15m', '1h', '1d'],
  recent: [], watchlist: false, priceLine: true, eventMarkers: false, priceScale: 'linear', theme: 'inherit', groups: [], pricePaneLayout: 'single', paneSymbols: [],
};

export function normalizeChartSymbol(value: string) {
  const symbol = value.trim().toUpperCase();
  if (/^(NSE|BSE|MCX)_FO\|[0-9]+$/.test(symbol)) return symbol;
  return /^[A-Z0-9^][A-Z0-9&. ^-]{0,39}$/.test(symbol) ? symbol : '';
}

/** Unsuffixed equities and NSE aliases share a drawing namespace. Keep BSE separate. */
export function drawingSymbolKey(symbol: string): string {
  return normalizeChartSymbol(symbol).replace(/\.NS$/, '');
}

const INDEX_ALIASES: Readonly<Record<string, string>> = {
  NIFTY: '^NSEI', 'NIFTY 50': '^NSEI', NIFTY50: '^NSEI', SENSEX: '^BSESN',
  BANKNIFTY: '^NSEBANK', 'BANK NIFTY': '^NSEBANK', 'NIFTY BANK': '^NSEBANK',
  'INDIA VIX': '^INDIAVIX', INDIAVIX: '^INDIAVIX',
  '^NSEMDCP100': '^NSEMDCP50', 'NIFTY MIDCAP 50': '^NSEMDCP50', 'NIFTY MIDCAP 100': '^NSEMDCP50',
  'NIFTY IT': '^CNXIT', NIFTYIT: '^CNXIT',
  NIFTY500: 'NIFTY 500', NIFTYAUTO: 'NIFTY AUTO',
};

export function chartInstrumentKey(symbol: string): string {
  const ticker = drawingSymbolKey(symbol);
  return INDEX_ALIASES[ticker] ?? ticker;
}

export function sanitizePaneSymbols(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  const symbols = new Map<string, string>();
  for (const item of value) {
    if (typeof item !== 'string') continue;
    const symbol = normalizeChartSymbol(item);
    const key = chartInstrumentKey(symbol);
    if (key && !symbols.has(key)) symbols.set(key, symbol);
    if (symbols.size === MAX_COMPANION_PANES) break;
  }
  return [...symbols.values()];
}

export function chartResolution(value: unknown): Resolution {
  if (value === '1D') return '1d';
  if (value === '1W') return '1wk';
  return typeof value === 'string' && Object.hasOwn(RESOLUTIONS, value) ? value as Resolution : '15m';
}

export function sanitizeWorkspace(saved: Partial<Workspace> | null, fallbackResolution: Resolution = DEFAULT_WORKSPACE.resolution): Workspace {
  if (saved?.version !== 1) return { ...DEFAULT_WORKSPACE, resolution: fallbackResolution };
  return {
    ...DEFAULT_WORKSPACE, ...saved,
    symbol: normalizeChartSymbol(typeof saved.symbol === 'string' ? saved.symbol : '') || DEFAULT_WORKSPACE.symbol,
    resolution: chartResolution(saved.resolution),
    chartType: saved.chartType && ['candles', 'bars', 'line', 'area'].includes(saved.chartType) ? saved.chartType : 'candles',
    range: [0, 30, 100, 250].includes(saved.range ?? -1) ? saved.range! : 0,
    eventMarkers: saved.eventMarkers === true,
    visible: saved.visible && typeof saved.visible === 'object' ? saved.visible : {},
    paneHeights: saved.paneHeights && typeof saved.paneHeights === 'object' ? saved.paneHeights : {},
    priceScale: saved.priceScale === 'logarithmic' ? 'logarithmic' : 'linear',
    theme: saved.theme === 'light' || saved.theme === 'dark' ? saved.theme : 'inherit',
    pricePaneLayout: saved.pricePaneLayout === 'multi' ? 'multi' : 'single',
    paneSymbols: sanitizePaneSymbols(saved.paneSymbols),
    groups: Array.isArray(saved.groups) ? saved.groups.filter(group => group && typeof group.id === 'string' && typeof group.name === 'string' && Array.isArray(group.symbols)) : [],
    indicators: Array.isArray(saved.indicators) ? saved.indicators.filter(item =>
      item && INDICATOR_KINDS.includes(item.kind) && Number.isFinite(item.period) &&
      item.period >= 2 && item.period <= 250 && /^#[0-9a-f]{6}$/i.test(item.color)) : [],
    drawings: Array.isArray(saved.drawings) ? saved.drawings.filter(item =>
      item && typeof item.symbol === 'string' && normalizeChartSymbol(item.symbol) &&
      Object.hasOwn(DRAWING_POINTS, item.kind) && Array.isArray(item.points) &&
      item.points.length === DRAWING_POINTS[item.kind] &&
      item.points.every(point => point && Number.isFinite(point.price) &&
        (typeof point.time === 'string' || Number.isFinite(point.time)))) : [],
    favorites: Array.isArray(saved.favorites) ? saved.favorites.filter(key => Object.hasOwn(RESOLUTIONS, key)) : DEFAULT_WORKSPACE.favorites,
    recent: Array.isArray(saved.recent) ? saved.recent.filter(item => typeof item === 'string' && normalizeChartSymbol(item)).slice(0, 10) : [],
  };
}

export function loadWorkspace(): Workspace {
  try {
    const saved = JSON.parse(localStorage.getItem(WORKSPACE_KEY) || 'null') as Partial<Workspace> | null;
    return sanitizeWorkspace(saved, chartResolution(localStorage.getItem('chart-timeframe')));
  } catch {
    return DEFAULT_WORKSPACE;
  }
}

export async function loadWorkspaceFromServer(apiGet: <T>(path: string) => Promise<T>): Promise<Workspace | null> {
  try {
    const res = await apiGet<{ workspace: Partial<Workspace> | null }>('/chart/workspace');
    if (res?.workspace && res.workspace.version === 1) {
      return sanitizeWorkspace(res.workspace);
    }
    return null;
  } catch {
    return null;
  }
}

export async function saveWorkspaceToServer(
  workspace: Workspace,
  apiPut: <T>(path: string, body: unknown) => Promise<T>,
): Promise<boolean> {
  try {
    await apiPut('/chart/workspace', { workspace });
    return true;
  } catch {
    return false;
  }
}

export function applyQuoteToBar(last: ChartBar, time: Time, price: number): ChartBar | undefined {
  if (typeof time !== typeof last.time || time < last.time) return;
  if (time > last.time) return { time, open: price, high: price, low: price, close: price };
  if (last.close === price) return last;
  return { ...last, high: Math.max(last.high, price), low: Math.min(last.low, price), close: price };
}
