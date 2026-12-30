import { formatStockSymbol } from '@/lib/stockSymbol';
import { useAppStore } from '@/stores/useAppStore';
import * as React from 'react';
import {
  createChart,
  ColorType,
  TickMarkType,
  PriceScaleMode,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type ChartOptions,
  type DeepPartial,
  type Time,
  type SeriesMarker,
} from 'lightweight-charts';
import { chartPalette, chartThemeStyle } from '@/styles/terminalTheme';
import '@/features/chart/workspace.css';
import { Button } from '@/components/ui/button';
import { ChartToolButton } from '@/features/chart/ChartToolButton';
import { Input } from '@/components/ui/input';
import {
  Maximize2,
  RefreshCw,
  Layers,
  Search,
  ChevronDown,
  Minus,
  MoveUpRight,
  Bell,
  List,
  Activity,
  Magnet,
  Star,
  Settings2,
  LayoutGrid,
  Rewind,
  Radio,
  Newspaper,
  BookmarkPlus,
  Check,
  Plus,
} from 'lucide-react';
import { cn } from '@/components/ui/cn';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { useLivePortfolio } from '@/api/livePortfolio';
import { AlertApiAccess } from '@/features/chart/AlertApiAccess';
import { PaperRiskPanel } from '@/features/chart/PaperRiskPanel';
import { calculatePaperRisk } from '@/features/chart/paperRisk';
import type { Position } from '@/api/endpoints';
import { ChartEventsPanel } from '@/features/chart/ChartEventsPanel';
import { buildChartEventMarkers, collectChartEvents, type ChartNewsItem, type CorporateAnnouncement } from '@/features/chart/events';
import { ChartWatchlistTable } from '@/features/chart/ChartWatchlistTable';
import { paperAutoTrialOptions } from '@/features/trading/paperAutoTrial';
import { ChartPriceMenu, type ChartPriceMenuPosition } from '@/features/chart/ChartPriceMenu';
import { ComparisonPane } from '@/features/chart/ComparisonPane';
import { SymbolChartPane } from '@/features/chart/SymbolChartPane';
import { createPaneCrosshair } from '@/features/chart/paneCrosshair';
import { exchangeDate, exchangeScheduleOptions, exchangeSessionState, INDIAN_SESSION_SEGMENTS, indianSessionRange, quoteBucket, quoteDisplayState, shouldRefreshCandlesForQuote, type IndianSessionSegmentId } from '@/features/chart/sessions';
import { chartHistoryOptions, reconcileVisibleRange } from '@/features/chart/history';
import { useOrdersStore } from '@/stores/paper-trading/useOrdersStore';
import { usePositionsStore } from '@/stores/paper-trading/usePositionsStore';
import { OscillatorPane } from '@/features/chart/OscillatorPane';
import { drawingTimeMilliseconds, drawingTimeline } from '@/features/chart/drawingTimeline';
import { drawingPrimitive } from '@/features/chart/drawingPrimitive';
import { agp123rSignals, configurableIndicators, indicatorData, indicatorLabels, indicatorName, indicatorPeriod, separatePaneIndicators, STRATEGY_PRESETS } from '@/features/chart/indicators';
import { cloudOverlay, profileOverlay } from '@/features/chart/studyOverlays';
import {
  applyQuoteToBar, chartInstrumentKey, chartResolution, drawingSymbolKey, DRAWING_POINTS, INDICATOR_KINDS, loadWorkspace, loadWorkspaceFromServer, MAX_COMPANION_PANES, normalizeChartSymbol, sanitizePaneSymbols, sanitizeWorkspace, saveWorkspaceToServer,
  RESOLUTIONS, WORKSPACE_KEY,
  type ChartBar as CandleData, type ChartType, type DrawKind, type DrawPoint,
  type Drawing, type Indicator, type IndicatorKind,
} from '@/features/chart/workspace';
import { api, ApiError } from '@/api/client';
import { formatQuotePrice, formatQuoteChange, useLiveQuotes } from '@/api/liveQuotes';
import { LivePrice } from '@/components/ui/LivePrice';
import { useMemo, useRef } from 'react';

interface CrosshairInfo {
  candle: CandleData;
}
type MainSeries = ISeriesApi<'Candlestick' | 'Bar' | 'Line' | 'Area'>;
type SymbolSearchResult = { symbol: string; name?: string; exchange?: string };
type AlertRule = { id: string; symbol: string; type: string; price?: number; upper?: number; rung?: boolean; paused?: boolean; expires?: string };
type AlertDraft = {
  symbol: string; price: number; direction: string; upper?: number; period?: number; slow?: number;
  expires?: string; sessionOnly?: boolean; rearm?: boolean; browser?: boolean; telegram?: boolean;
};

function subscribeBrowserConnection(listener: () => void) {
  window.addEventListener('online', listener);
  window.addEventListener('offline', listener);
  return () => {
    window.removeEventListener('online', listener);
    window.removeEventListener('offline', listener);
  };
}

function readBrowserConnection() {
  return navigator.onLine;
}

function alertErrorMessage(error: Error) {
  if (error instanceof ApiError && error.details && typeof error.details === 'object' && 'detail' in error.details) {
    const detail = error.details.detail;
    if (typeof detail === 'string') return detail;
  }
  return error.message || 'The alert request failed.';
}

function candleTimeKey(time: Time): string | number {
  return typeof time === 'object'
    ? `${time.year}-${String(time.month).padStart(2, '0')}-${String(time.day).padStart(2, '0')}`
    : time;
}

const ALERT_SAVED_MESSAGE = 'Price alert saved';

const IST_DATE = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric',
});
const IST_CLOCK = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const IST_CLOCK_SECONDS = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
});

function formatChartTime(time: Time | null): string {
  if (time === null) return '—';
  const key = candleTimeKey(time);
  if (typeof key === 'number') {
    const date = new Date(key * 1000);
    return `${IST_DATE.format(date)}, ${IST_CLOCK.format(date)} IST`;
  }
  return IST_DATE.format(new Date(`${key}T00:00:00+05:30`));
}

function formatAxisTick(time: Time, type: TickMarkType) {
  const key = candleTimeKey(time);
  const date = new Date(typeof key === 'number' ? key * 1000 : Date.parse(`${key}T00:00:00+05:30`));
  if (type === TickMarkType.Time) return IST_CLOCK.format(date);
  if (type === TickMarkType.TimeWithSeconds) return IST_CLOCK_SECONDS.format(date);
  const parts = IST_DATE.formatToParts(date);
  const get = (name: Intl.DateTimeFormatPartTypes) => parts.find(part => part.type === name)?.value ?? '';
  if (type === TickMarkType.Year) return get('year');
  if (type === TickMarkType.Month) return get('month');
  return get('day');
}

function ema(values: number[], period: number): number | null {
  if (values.length < period) return null;
  const k = 2 / (period + 1);
  let value = values.slice(0, period).reduce((sum, v) => sum + v, 0) / period;
  for (let i = period; i < values.length; i++) {
    value = values[i] * k + value * (1 - k);
  }
  return value;
}

function rsi(values: number[], period = 14): number | null {
  if (values.length <= period) return null;
  let gains = 0;
  let losses = 0;
  for (let i = 1; i <= period; i++) {
    const diff = values[i] - values[i - 1];
    if (diff >= 0) gains += diff;
    else losses -= diff;
  }
  let avgGain = gains / period;
  let avgLoss = losses / period;
  for (let i = period + 1; i < values.length; i++) {
    const diff = values[i] - values[i - 1];
    avgGain = (avgGain * (period - 1) + Math.max(diff, 0)) / period;
    avgLoss = (avgLoss * (period - 1) + Math.max(-diff, 0)) / period;
  }
  if (avgLoss === 0) return 100;
  const rs = avgGain / avgLoss;
  return 100 - 100 / (1 + rs);
}

function computeIndicators(candles: CandleData[]) {
  const closes = candles.map((c) => c.close);
  const last = candles[candles.length - 1];

  const recent = candles.slice(-15);
  const orbHigh = recent.length ? Math.max(...recent.map((c) => c.high)) : null;
  const orbLow = recent.length ? Math.min(...recent.map((c) => c.low)) : null;

  let vwap: number | null = null;
  const withVolume = candles.filter((c) => (c.volume ?? 0) > 0);
  if (withVolume.length > 0) {
    const pv = withVolume.reduce((sum, c) => sum + ((c.high + c.low + c.close) / 3) * (c.volume ?? 0), 0);
    const vol = withVolume.reduce((sum, c) => sum + (c.volume ?? 0), 0);
    vwap = vol > 0 ? pv / vol : null;
  }

  return {
    last,
    orbHigh,
    orbLow,
    vwap,
    rsi: rsi(closes),
    ema20: ema(closes, 20),
    ema50: ema(closes, 50),
    macd: (() => {
      const fast = ema(closes, 12);
      const slow = ema(closes, 26);
      return fast !== null && slow !== null ? fast - slow : null;
    })(),
  };
}

const WATCHLIST_SYMBOLS = [
  { symbol: '^NSEI', name: 'NIFTY 50' },
  { symbol: '^NSEBANK', name: 'NIFTY BANK' },
  { symbol: 'RELIANCE', name: 'Reliance Industries' },
  { symbol: 'TCS', name: 'Tata Consultancy' },
  { symbol: 'HDFCBANK', name: 'HDFC Bank' },
  { symbol: 'INFY', name: 'Infosys' },
  { symbol: 'ICICIBANK', name: 'ICICI Bank' },
  { symbol: 'SBIN', name: 'State Bank of India' },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel' },
  { symbol: 'ITC', name: 'ITC Ltd' },
  { symbol: 'LT', name: 'Larsen & Toubro' },
  { symbol: 'AXISBANK', name: 'Axis Bank' },
];

const GROUPS = [
  { label: 'Minutes', resolutions: ['1m', '3m', '5m', '15m', '30m'] },
  { label: 'Hours', resolutions: ['1h', '2h', '4h'] },
  { label: 'Daily and longer', resolutions: ['1d', '1wk', '1mo'] },
];
export function Chart() {
  const wrapperRef = React.useRef<HTMLDivElement>(null);
  const containerRef = React.useRef<HTMLDivElement>(null);
  const chartRef = React.useRef<IChartApi | null>(null);
  const [mainChart, setMainChart] = React.useState<IChartApi | null>(null);
  const seriesRef = React.useRef<MainSeries | null>(null);

  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const [workspace, setWorkspace] = React.useState(loadWorkspace);
  const symbol = normalizeChartSymbol(searchParams.get('symbol') ?? '') || workspace.symbol;
  const instrument = chartInstrumentKey(symbol);
  const timeframe = searchParams.has('resolution') ? chartResolution(searchParams.get('resolution')) : workspace.resolution;
  const { chartType, range, watchlist: showWatchlist } = workspace;
  const [eventPanel, setEventPanel] = React.useState<{ scope: string; id: string | null } | null>(null);
  const eventButton = useRef<HTMLButtonElement>(null);
  const [showIndicators, setShowIndicators] = React.useState(false);
  const [showAlerts, setShowAlerts] = React.useState(false);
  const [monitorAlerts, setMonitorAlerts] = React.useState(false);
  const [showAlertAudit, setShowAlertAudit] = React.useState(false);
  const [fullscreen, setFullscreen] = React.useState(false);
  const [symbolInput, setSymbolInput] = React.useState(formatStockSymbol(symbol));
  const [crosshair, setCrosshair] = React.useState<CrosshairInfo | null>(null);
  const drawingPointerStart = useRef<{ x: number; y: number } | null>(null);
  const [selectedDrawingId, setSelectedDrawingId] = React.useState<string | null>(null);
  const [movingDrawingPoint, setMovingDrawingPoint] = React.useState<number>();
  const [activeTool, setActiveTool] = React.useState<DrawKind | 'alert' | null>(null);
  const [keyboardPoint, setKeyboardPoint] = React.useState<DrawPoint | null>(null);
  const drawingKeyboardHint = React.useId();
  const [draft, setDraft] = React.useState<DrawPoint[]>([]);
  const [annotation, setAnnotation] = React.useState('');
  const [alertDraft, setAlertDraft] = React.useState<AlertDraft | null>(null);
  const [priceMenu, setPriceMenu] = React.useState<ChartPriceMenuPosition | null>(null);
  const alertPriceInputRef = useRef<HTMLInputElement>(null);
  const alertOpener = useRef<HTMLElement | null>(null);
  const alertConfirmation = useRef<HTMLDivElement>(null);
  const [addKind, setAddKind] = React.useState<IndicatorKind>('EMA');
  const [feedback, setFeedback] = React.useState('');
  const [replayIndex, setReplayIndex] = React.useState<number | null>(null);
  const [replayPlaying, setReplayPlaying] = React.useState(false);
  const [replaySpeed, setReplaySpeed] = React.useState(1);
  const [showWorkspaceTools, setShowWorkspaceTools] = React.useState(false);
  const [showLayouts, setShowLayouts] = React.useState(false);
  const [layoutName, setLayoutName] = React.useState('');
  const [layouts, setLayouts] = React.useState<{ id: string; name: string; workspace: typeof workspace }[]>(() => {
    try {
      const entries: unknown = JSON.parse(localStorage.getItem('stockpulse-react-layouts-v1') || '[]');
      return Array.isArray(entries) ? entries.flatMap(entry =>
        entry && typeof entry.id === 'string' && typeof entry.name === 'string' && entry.workspace?.version === 1
          ? [{ id: entry.id, name: entry.name, workspace: sanitizeWorkspace(entry.workspace) }] : []) : [];
    }
    catch { return []; }
  });
  const [workspaceSaveFailed, setWorkspaceSaveFailed] = React.useState(false);
  const [layoutSaveFailed, setLayoutSaveFailed] = React.useState(false);
  const [layoutSaveAttempt, retryLayoutSave] = React.useReducer(count => count + 1, 0);
  const [layoutFeedback, setLayoutFeedback] = React.useState('');
  const [selectedLayout, setSelectedLayout] = React.useState('');
  const [undo, setUndo] = React.useState<Drawing[][]>([]);
  const [redo, setRedo] = React.useState<Drawing[][]>([]);
  const [magnet, setMagnet] = React.useState(false);
  const [compareInput, setCompareInput] = React.useState('');
  const [paneInput, setPaneInput] = React.useState('');
  const [paneMessage, setPaneMessage] = React.useState('');
  const [paneCrosshair] = React.useState(createPaneCrosshair);
  const [compareSymbol, setCompareSymbol] = React.useState('');
  const [comparePane, setComparePane] = React.useState(false);
  const [tradeOverlay, setTradeOverlay] = React.useState(false);
  const [strategyOverlay, setStrategyOverlay] = React.useState(false);
  const orders = useOrdersStore(state => state.orders);
  const positions = usePositionsStore(state => state.positions);
  const [paperRiskEditor, setPaperRiskEditor] = React.useState<{ scope: string; drawingId?: string } | null>(null);
  const paperPositions = useMemo(() => positions.filter(position =>
    chartInstrumentKey(position.symbol) === instrument && position.quantity > 0), [positions, instrument]);
  const paperPositionById = useMemo(() => new Map(paperPositions.map(position => [position.id, position])), [paperPositions]);

  const [contextGroup, setContextGroup] = React.useState('my');
  const [groupName, setGroupName] = React.useState('');
  const [watchPickerOpen, setWatchPickerOpen] = React.useState(false);
  const [pickerGroupName, setPickerGroupName] = React.useState('');
  const watchPickerRef = React.useRef<HTMLDivElement>(null);
  const [contextTab, setContextTab] = React.useState<'watchlist' | 'paper' | 'details' | 'news' | 'fundamentals'>('watchlist');
  React.useEffect(() => {
    if (!watchPickerOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (watchPickerRef.current && !watchPickerRef.current.contains(event.target as Node)) {
        setWatchPickerOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setWatchPickerOpen(false);
    };
    window.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [watchPickerOpen]);
  const symbolInputRef = useRef<HTMLInputElement>(null);
  const setShowWatchlist = (watchlist: boolean) => setWorkspace(previous => ({ ...previous, watchlist }));
  const scope = `${symbol}:${timeframe}`;
  const eventPanelOpen = eventPanel?.scope === scope;
  const resolution = timeframe;
  const paneSymbols = useMemo(() => sanitizePaneSymbols(workspace.paneSymbols), [workspace.paneSymbols]);
  const multiPane = workspace.pricePaneLayout === 'multi';
  const companionSymbols = multiPane && replayIndex === null
    ? paneSymbols.filter(ticker => chartInstrumentKey(ticker) !== instrument)
    : [];

  const persistWorkspace = React.useCallback(() => {
    try {
      localStorage.setItem(WORKSPACE_KEY, JSON.stringify(workspace));
      setWorkspaceSaveFailed(false);
    } catch {
      setWorkspaceSaveFailed(true);
    }
  }, [workspace]);
  React.useLayoutEffect(persistWorkspace, [persistWorkspace]);
  const serverHydrated = React.useRef(false);
  React.useEffect(() => {
    if (!localStorage.getItem('auth_token')) return;
    let active = true;
    void loadWorkspaceFromServer(path => api.get(path)).then(remote => {
      if (!active) return;
      serverHydrated.current = true;
      if (remote) {
        setWorkspace(remote);
      }
    });
    return () => { active = false; };
  }, []);
  React.useEffect(() => {
    if (!serverHydrated.current || !localStorage.getItem('auth_token')) return;
    const timer = window.setTimeout(() => {
      void saveWorkspaceToServer(workspace, (path, body) => api.put(path, body));
    }, 1200);
    return () => window.clearTimeout(timer);
  }, [workspace]);
  React.useEffect(() => {
    setSymbolInput(formatStockSymbol(symbol));
    setWorkspace(previous => previous.symbol === symbol && previous.resolution === timeframe ? previous : { ...previous, symbol, resolution: timeframe });
    setCrosshair(null);
    setDraft([]);
    setActiveTool(null);
    setFeedback('');
    setPriceMenu(null);
    alertOpener.current = null;
    setAlertDraft(null);
    setReplayIndex(null);
    setReplayPlaying(false);
  }, [symbol, timeframe]);

  const [searchOpen, setSearchOpen] = React.useState(false);
  const [searchIndex, setSearchIndex] = React.useState(-1);
  const symbolResultsId = React.useId();
  const chooseSymbol = symbolInput.trim().toUpperCase();
  const isContractKey = chooseSymbol.includes('|') && Boolean(normalizeChartSymbol(chooseSymbol));
  const searching = !isContractKey && chooseSymbol.length >= 2 && chartInstrumentKey(chooseSymbol) !== instrument;
  const symbolQuery = useQuery({
    queryKey: ['chart-symbol-search', chooseSymbol],
    enabled: searchOpen && searching,
    queryFn: ({ signal }) => api.get<{ results?: SymbolSearchResult[]; stocks?: SymbolSearchResult[] } | SymbolSearchResult[]>(
      '/stocks/search', { params: { query: chooseSymbol }, signal },
    ),
    staleTime: 30000,
    retry: false,
  });
  const searchResults = searching
    ? Array.isArray(symbolQuery.data) ? symbolQuery.data : symbolQuery.data?.results ?? symbolQuery.data?.stocks ?? []
    : [];
  const recentResults: SymbolSearchResult[] = workspace.recent
    .filter(ticker => (!searching || ticker.includes(chooseSymbol)) && !searchResults.some(item => item.symbol === ticker))
    .map(ticker => ({ symbol: ticker }));
  const suggestions = [...new Map([...searchResults, ...recentResults].map(item => [item.symbol, item])).values()]
    .filter(item => chartInstrumentKey(item.symbol) !== instrument).slice(0, 8);
  const activeSuggestion = searchOpen ? suggestions[searchIndex] : undefined;

  const alertQuery = useQuery({
    queryKey: ['chart-alert-rules'],
    queryFn: ({ signal }) => api.get<{ rules: AlertRule[] }>('/alerts/rules', { signal }),
    refetchInterval: query => query.state.error instanceof ApiError && query.state.error.status === 401 ? false : 15000,
    retry: false,
  });
  const saveAlert = useMutation({
    mutationFn: (rule: NonNullable<typeof alertDraft>) => {
      const isPriceRule = !rule.direction.startsWith('ma_') && !rule.direction.startsWith('rsi_');
      const normalizedPrice = isPriceRule ? Math.round(rule.price) : rule.price;
      const normalizedUpper = isPriceRule && rule.upper != null ? Math.round(rule.upper) : rule.upper;
      return api.post<{ rule: AlertRule }>('/alerts/rules', {
        symbol: rule.symbol, price: rule.direction.startsWith('ma_') ? undefined : normalizedPrice, type: rule.direction,
        upper: normalizedUpper, period: rule.period ?? 14, slow_period: rule.slow ?? 21,
        expires: rule.expires || undefined, session_only: rule.sessionOnly ?? true,
        rearm: rule.rearm ?? false, browser_notifications: rule.browser ?? false,
        telegram_delivery: rule.telegram ?? true,
      });
    },
    onSuccess: ({ rule }) => {
      queryClient.setQueryData<{ rules: AlertRule[] }>(['chart-alert-rules'], prior => ({
        rules: [...(prior?.rules ?? []).filter(item => item.id !== rule.id), rule],
      }));
      setAlertDraft(null);
      setFeedback(ALERT_SAVED_MESSAGE);
      void queryClient.invalidateQueries({ queryKey: ['chart-alert-rules'] });
    },
  });
  const deleteAlert = useMutation({
    mutationFn: (id: string) => api.delete(`/alerts/rules/${encodeURIComponent(id)}`),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['chart-alert-rules'] }); },
  });
  const checkAlerts = useMutation({
    mutationFn: () => api.post<{ rang: { message: string; browser_notifications?: boolean }[] }>('/alerts/check'),
    onSuccess: result => {
      setFeedback(result.rang.length ? result.rang.map(item => item.message).join(' · ') : 'No alerts triggered');
      if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
        for (const item of result.rang.filter(item => item.browser_notifications)) {
          try { new Notification('StockPulse price alert', { body: item.message }); } catch { /* In-app feedback is still visible. */ }
        }
      }
      void queryClient.invalidateQueries({ queryKey: ['chart-alert-rules'] });
    },
  });
  const alertCheckRef = useRef(checkAlerts);
  alertCheckRef.current = checkAlerts;
  React.useEffect(() => {
    if (!monitorAlerts || replayIndex !== null) return;
    const timer = window.setInterval(() => {
      const current = alertCheckRef.current;
      if (!document.hidden && !current.isPending && !(current.error instanceof ApiError && current.error.status === 401)) {
        current.mutate();
      }
    }, 15000);
    return () => window.clearInterval(timer);
  }, [monitorAlerts, replayIndex]);
  const alertAudit = useQuery({
    queryKey: ['chart-alert-audit'], enabled: showAlerts && showAlertAudit,
    queryFn: ({ signal }) => api.get<{ events: { event: string; id: string; symbol: string; time: string }[] }>('/alerts/rules/audit', { signal }),
    refetchInterval: 15000,
  });
  const pauseAlert = useMutation({
    mutationFn: (rule: AlertRule) => api.patch(`/alerts/rules/${encodeURIComponent(rule.id)}`, { paused: !rule.paused }),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['chart-alert-rules'] }); },
  });
  const alertError = saveAlert.error || deleteAlert.error || pauseAlert.error || checkAlerts.error || alertQuery.error;
  const alertsNeedKey = [saveAlert.error, deleteAlert.error, pauseAlert.error, checkAlerts.error, alertQuery.error, alertAudit.error]
    .some(error => error instanceof ApiError && error.status === 401);
  const activeAlerts = (alertQuery.data?.rules ?? []).filter(rule => rule.symbol.replace(/\.NS$/, '') === symbol.replace(/\.NS$/, ''));
  const details = useQuery({
    queryKey: ['chart-details', symbol], enabled: showWatchlist && (contextTab === 'details' || contextTab === 'fundamentals'),
    queryFn: ({ signal }) => api.get<{ name?: string; sector?: string; marketCap?: number; pe?: number; roe?: number }>(`/stocks/${encodeURIComponent(symbol)}`, { signal }),
  });
  const loadEvents = workspace.eventMarkers || eventPanelOpen;
  const news = useQuery({
    queryKey: ['chart-news', instrument],
    enabled: loadEvents || (showWatchlist && contextTab === 'news'),
    queryFn: ({ signal }) => api.get<{ news: ChartNewsItem[] }>(`/news/${encodeURIComponent(instrument)}`, { signal }),
    staleTime: 300_000,
  });
  const announcements = useQuery({
    queryKey: ['chart-corporate-announcements'],
    enabled: loadEvents,
    queryFn: ({ signal }) => api.get<{ announcements: CorporateAnnouncement[] }>('/downstox/announcements', { signal }),
    staleTime: 300_000,
  });

  const pendingHistoryRefresh = useRef<{ instrument: string; resolution: typeof resolution } | null>(null);
  const history = useQuery(chartHistoryOptions(symbol, resolution, () => {
    const pending = pendingHistoryRefresh.current;
    if (pending?.instrument !== instrument || pending.resolution !== resolution) return;
    return () => {
      if (pendingHistoryRefresh.current === pending) pendingHistoryRefresh.current = null;
    };
  }));
  const watchlistQuery = useQuery({
    queryKey: ['chart-personal-watchlist'],
    enabled: watchPickerOpen || (showWatchlist && contextTab === 'watchlist' && contextGroup === 'my'),
    queryFn: ({ signal }) => api.get<{ watchlist: { symbol: string; name?: string }[] }>('/watchlist', { signal }),
    staleTime: 30000,
    retry: false,
  });
  const chartPortfolio = useLivePortfolio(showWatchlist && contextTab === 'watchlist' && contextGroup === 'portfolio');
  const chartPaperTrial = useQuery({
    ...paperAutoTrialOptions,
    enabled: showWatchlist && contextTab === 'paper',
    refetchInterval: query => query.state.error instanceof ApiError && query.state.error.status === 401 ? false : 5000,
  });
  const openPaperPositions = (chartPaperTrial.data?.positions ?? []).filter(pos => pos.status === 'OPEN');
  const customGroup = workspace.groups.find(group => group.id === contextGroup);
  const watchRows = contextGroup === 'quick' || contextGroup === 'intraday' ? WATCHLIST_SYMBOLS
    : contextGroup === 'portfolio' ? chartPortfolio.data?.holdings ?? []
      : customGroup ? customGroup.symbols.map(ticker => ({ symbol: ticker, name: ticker }))
        : watchlistQuery.data?.watchlist ?? [];
  const quotes = useLiveQuotes([instrument], true);
  const contextQuotes = useLiveQuotes([
    ...companionSymbols,
    ...(showWatchlist && contextTab === 'watchlist' ? watchRows.map(row => row.symbol) : []),
    ...(showWatchlist && contextTab === 'paper' ? openPaperPositions.map(pos => pos.symbol) : []),
  ].map(chartInstrumentKey));
  const addWatch = useMutation({
    mutationFn: (stock: { symbol: string; name?: string; exchange?: string }) => api.post('/watchlist', stock),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['chart-personal-watchlist'] });
      void queryClient.invalidateQueries({ queryKey: ['saved-watchlist'] });
    },
  });
  const removeWatch = useMutation({
    mutationFn: (ticker: string) => api.delete(`/watchlist/${encodeURIComponent(ticker)}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['chart-personal-watchlist'] });
      void queryClient.invalidateQueries({ queryKey: ['saved-watchlist'] });
    },
  });
  const currentKey = chartInstrumentKey(symbol);
  const inMyWatchlist = Boolean(
    watchlistQuery.data?.watchlist?.some(item => chartInstrumentKey(item.symbol) === currentKey),
  );
  const inAnyWatchlist = inMyWatchlist || workspace.groups.some(
    group => group.symbols.some(item => chartInstrumentKey(item) === currentKey),
  );
  const toggleCustomGroup = (groupId: string) => {
    setWorkspace(previous => ({
      ...previous,
      groups: previous.groups.map(group => {
        if (group.id !== groupId) return group;
        const exists = group.symbols.some(item => chartInstrumentKey(item) === currentKey);
        return {
          ...group,
          symbols: exists
            ? group.symbols.filter(item => chartInstrumentKey(item) !== currentKey)
            : [...group.symbols, symbol],
        };
      }),
    }));
  };
  const comparisonInstrument = chartInstrumentKey(compareSymbol);
  const compareHistory = useQuery({
    ...chartHistoryOptions(compareSymbol, resolution),
    enabled: Boolean(comparisonInstrument) && comparisonInstrument !== instrument,
  });
  const quote = quotes.data?.[instrument];
  const lastReconnect = useRef(0);
  React.useEffect(() => {
    if (!quotes.streaming || quotes.reconnectVersion === lastReconnect.current) return;
    lastReconnect.current = quotes.reconnectVersion;
    if (quotes.reconnectVersion === 0) return;

    pendingHistoryRefresh.current = { instrument, resolution };
    void queryClient.invalidateQueries({ queryKey: chartHistoryOptions(instrument, resolution).queryKey, exact: true });
  }, [quotes.reconnectVersion, quotes.streaming, queryClient, instrument, resolution]);
  const historyBars = useMemo(() => history.data?.candles ?? [], [history.data]);
  const replaying = replayIndex !== null;
  const chartData = useMemo(() => replayIndex === null ? historyBars : historyBars.slice(0, replayIndex + 1), [historyBars, replayIndex]);
  React.useEffect(() => {
    if (replayIndex === null || !replayPlaying) return;
    if (replayIndex >= historyBars.length - 1) { setReplayPlaying(false); return; }
    const timer = window.setTimeout(() => setReplayIndex(index => index === null ? null : index + 1), 1000 / replaySpeed);
    return () => window.clearTimeout(timer);
  }, [historyBars.length, replayIndex, replayPlaying, replaySpeed]);

  React.useEffect(() => {
    try {
      localStorage.setItem('stockpulse-react-layouts-v1', JSON.stringify(layouts));
      setLayoutSaveFailed(false);
    } catch {
      setLayoutSaveFailed(true);
    }
  }, [layouts, layoutSaveAttempt]);
  const isLoading = history.isPending;
  const [clock, setClock] = React.useState(Date.now);
  React.useEffect(() => {
    const timer = window.setInterval(() => setClock(Date.now()), 5000);
    return () => window.clearInterval(timer);
  }, []);
  const sessionDay = exchangeDate(clock);
  const exchangeSchedule = useQuery(exchangeScheduleOptions(sessionDay));
  const exchange = history.data?.exchange;
  const sessionState = exchangeSessionState(exchangeSchedule.data, exchange, clock);
  const receivedAt = quote?.receivedAt;
  const tradeTime = Date.parse(quote?.tradeTimestamp ?? '');
  const online = React.useSyncExternalStore(subscribeBrowserConnection, readBrowserConnection, () => true);
  const connectionState = !online ? 'Offline'
    : quotes.streaming ? 'Streaming'
    : quotes.isError ? 'Reconnecting'
    : quotes.isPending ? 'Connecting' : 'Polling';
  const feedState = replaying ? 'Historical replay' : quoteDisplayState(quote, clock, sessionState, quotes.isError);
  const currentQuote = feedState === 'Current quote';

  const eventMarkers = useMemo(() => {
    const events = collectChartEvents(instrument, history.data?.exchange, news.data?.news ?? [],
      announcements.data?.announcements ?? [], Date.now());
    return buildChartEventMarkers(chartData, resolution, events);
  }, [instrument, history.data?.exchange, news.data, announcements.data, chartData, resolution]);
  const selectedEventMarker = eventPanelOpen && eventPanel.id
    ? eventMarkers.find(marker => marker.id === eventPanel.id)
    : undefined;
  const closeEvents = () => {
    setEventPanel(null);
    eventButton.current?.focus({ preventScroll: true });
  };

  const indicators = useMemo(() => computeIndicators(chartData), [chartData]);
  const studies = useMemo(() => workspace.indicators
    .filter(indicator => indicator.visible)
    .map(indicator => {
      const series = indicatorData(chartData, indicator);
      const labels = indicatorLabels(indicator);
      const values = series.map((points, index) => ({
        label: labels[index],
        byTime: new Map(points.map(point => [candleTimeKey(point.time), point.value])),
      }));
      return { indicator, series, values };
    }), [chartData, workspace.indicators]);
  const oscillators = studies.filter(({ indicator }) => separatePaneIndicators.has(indicator.kind));
  const liveBarRef = useRef<CandleData | null>(null);
  const [liveLegend, setLiveLegend] = React.useState<{ history: CandleData[]; bar: CandleData } | null>(null);
  const currentScopeRef = useRef(scope);
  currentScopeRef.current = scope;
  const syncingRef = useRef(false);
  const workspaceRef = useRef(workspace);
  workspaceRef.current = workspace;
  const chartDataRef = useRef(chartData);
  chartDataRef.current = chartData;

  const terminalTheme = useAppStore(state => state.theme);
  const prevTerminalTheme = useRef(terminalTheme);
  React.useEffect(() => {
    if (prevTerminalTheme.current !== terminalTheme) {
      prevTerminalTheme.current = terminalTheme;
      setWorkspace(previous => previous.theme === 'inherit' ? previous : { ...previous, theme: 'inherit' });
    }
  }, [terminalTheme]);
  const chartTheme = workspace.theme === 'dark' || workspace.theme === 'light' ? workspace.theme : terminalTheme === 'light' ? 'light' : 'dark';
  const palette = chartPalette(chartTheme);
  const studyColors: Record<IndicatorKind, string> = {
    EMA: palette.primary, SMA: palette.warning, VWAP: palette.info, RSI: palette.rising,
    MACD: palette.falling, Bands: palette.info, Volume: palette.secondary,
    Supertrend: palette.rising, ATR: palette.warning, ADX: palette.primary,
    'Pivot Points': palette.info, CPR: palette.primary, ORB: palette.warning,
    'Relative Volume': palette.info, OBV: palette.primary, MFI: palette.rising,
    Stochastic: palette.warning, 'BB Width': palette.secondary,
    'Fibonacci Retracement': palette.warning,
    'Open Interest': palette.info, 'Volume Profile': palette.primary,
    'Stochastic RSI': palette.rising, 'Ichimoku Cloud': palette.info,
    'AGP123R 1-2-3': palette.primary,
    'MSFG Bubble V1': palette.warning,
  };
  const chartOptions = useMemo<DeepPartial<ChartOptions>>(() => {
    return {
      layout: {
        background: { type: ColorType.Solid, color: palette.surface },
        textColor: palette.secondary,
        fontSize: 11,
        fontFamily: '"IBM Plex Mono", monospace',
      },
      grid: {
        vertLines: { color: palette.grid, style: 0, visible: true },
        horzLines: { color: palette.grid, style: 0, visible: true },
      },
      crosshair: {
        mode: 1,
        vertLine: { color: palette.outline, width: 1, style: 2, visible: true, labelVisible: true, labelBackgroundColor: palette.divider },
        horzLine: { color: palette.outline, width: 1, style: 2, visible: true, labelVisible: true, labelBackgroundColor: palette.divider },
      },
      rightPriceScale: {
        borderColor: palette.divider,
        scaleMargins: { top: 0.12, bottom: 0.12 },
        autoScale: true,
        mode: PriceScaleMode.Normal,
        invertScale: false,
        alignLabels: false,
        borderVisible: false,
        ticksVisible: true,
        visible: true,
      },
      autoSize: false,
      localization: { timeFormatter: formatChartTime },
      timeScale: {
        tickMarkFormatter: formatAxisTick,
        borderColor: palette.divider,
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 12,
        barSpacing: 8,
        minBarSpacing: 0.5,
        fixLeftEdge: false,
        fixRightEdge: false,
        lockVisibleTimeRangeOnResize: false,
        rightBarStaysOnScroll: false,
        borderVisible: false,
        ticksVisible: true,
        visible: true,
        shiftVisibleRangeOnNewBar: true,
        minimumHeight: 0,
      },
      handleScale: {
        axisPressedMouseMove: true,
        mouseWheel: true,
        pinch: true,
        axisDoubleClickReset: true,
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: true,
      },
    };
  }, [palette]);

  React.useEffect(() => {
    mainChart?.priceScale('right').applyOptions({
      mode: workspace.priceScale === 'logarithmic' ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal,
    });
  }, [mainChart, workspace.priceScale]);

  const chartAppearance = useRef({ chartOptions, palette });
  chartAppearance.current = { chartOptions, palette };

  const fittedScope = useRef('');
  const displayedHistory = useRef<CandleData[]>([]);
  const quoteHistoryRefresh = useRef<{ scope: string; at: number; trade: string } | null>(null);
  const updateMain = (series: MainSeries, bar: CandleData) => {
    const type = series.seriesType();
    series.update(type === 'Line' || type === 'Area' ? { time: bar.time, value: bar.close } : { ...bar });
  };
  React.useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const { chartOptions: initialOptions } = chartAppearance.current;
    const chart = createChart(container, initialOptions);
    chartRef.current = chart;
    setMainChart(chart);
    const resize = () => {
      if (container.clientWidth > 0 && container.clientHeight > 0) {
        chart.resize(container.clientWidth, container.clientHeight);
      }
    };
    const observer = new ResizeObserver(resize);
    observer.observe(container);
    document.addEventListener('fullscreenchange', resize);
    resize();

    const unsubscribePane = paneCrosshair.subscribe((time, source) => {
      if (source === 'main') return;
      const series = seriesRef.current;
      const candle = time === undefined ? undefined : chartDataRef.current.find(bar => candleTimeKey(bar.time) === candleTimeKey(time));
      if (series && candle && time !== undefined) chart.setCrosshairPosition(candle.close, time, series);
      else chart.clearCrosshairPosition();
      setCrosshair(candle ? { candle } : null);
    });

    chart.subscribeCrosshairMove(({ time }) => {
      paneCrosshair.publish(time, 'main');
      const live = liveBarRef.current;
      const candle = time === undefined ? undefined : live && candleTimeKey(live.time) === candleTimeKey(time)
        ? live : chartDataRef.current.find(bar => candleTimeKey(bar.time) === candleTimeKey(time));
      setCrosshair(candle ? { candle } : null);
    });
    chart.timeScale().subscribeVisibleLogicalRangeChange(visible => {
      const key = currentScopeRef.current;
      if (!visible || syncingRef.current || fittedScope.current !== key) return;
      setWorkspace(previous => ({ ...previous, visible: { ...previous.visible, [key]: visible } }));
    });
    return () => {
      unsubscribePane();
      observer.disconnect();
      document.removeEventListener('fullscreenchange', resize);
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
      fittedScope.current = '';
    };
  }, [paneCrosshair]);

  React.useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    if (seriesRef.current) chart.removeSeries(seriesRef.current);
    fittedScope.current = '';
    const { palette } = chartAppearance.current;
    const options = { upColor: palette.rising, downColor: palette.falling };
    if (chartType === 'bars') seriesRef.current = chart.addBarSeries(options);
    else if (chartType === 'line') seriesRef.current = chart.addLineSeries({ color: palette.primary });
    else if (chartType === 'area') seriesRef.current = chart.addAreaSeries({ lineColor: palette.primary, topColor: `${palette.primary}66`, bottomColor: `${palette.primary}00` });
    else seriesRef.current = chart.addCandlestickSeries({ ...options, borderVisible: false, wickUpColor: palette.rising, wickDownColor: palette.falling });
  }, [chartType, paneCrosshair]);

  React.useEffect(() => {
    const chart = chartRef.current;
    const series = seriesRef.current;
    if (!chart || !series) return;
    chart.applyOptions({
      layout: chartOptions.layout,
      grid: chartOptions.grid,
      crosshair: chartOptions.crosshair,
      rightPriceScale: { borderColor: palette.divider },
      timeScale: { borderColor: palette.divider },
    });
    switch (series.seriesType()) {
      case 'Candlestick':
        series.applyOptions({ upColor: palette.rising, downColor: palette.falling, wickUpColor: palette.rising, wickDownColor: palette.falling });
        break;
      case 'Bar':
        series.applyOptions({ upColor: palette.rising, downColor: palette.falling });
        break;
      case 'Line':
        series.applyOptions({ color: palette.primary });
        break;
      case 'Area':
        series.applyOptions({ lineColor: palette.primary, topColor: `${palette.primary}66`, bottomColor: `${palette.primary}00` });
        break;
    }
  }, [chartOptions, chartType, palette]);

  React.useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;
    syncingRef.current = true;
    try {
      const scale = chartRef.current?.timeScale();
      const logicalRange = scale?.getVisibleLogicalRange();
      const scrolledBack = fittedScope.current === scope && logicalRange && (series.barsInLogicalRange(logicalRange)?.barsAfter ?? 0) > 0;
      const preservedRange = scrolledBack && logicalRange
        ? reconcileVisibleRange(displayedHistory.current, chartData, logicalRange)
        : undefined;
      liveBarRef.current = null;
      const type = series.seriesType();
      // Lightweight Charts converts date strings in place. Keep application candle times intact.
      series.setData(chartData.map(bar => type === 'Line' || type === 'Area'
        ? { time: bar.time, value: bar.close }
        : { ...bar }));
      if (chartData.length && fittedScope.current !== scope) {
        const saved = workspaceRef.current.visible[scope];
        if (saved && Number.isFinite(saved.from) && Number.isFinite(saved.to) && saved.to > saved.from && saved.to >= 0 && saved.from < chartData.length) {
          scale?.setVisibleLogicalRange({ from: Math.max(0, saved.from), to: Math.min(chartData.length + 12, saved.to) });
        } else if (range && chartData.length > range) {
          scale?.setVisibleLogicalRange({ from: chartData.length - range, to: chartData.length - 1 });
        } else scale?.fitContent();
        fittedScope.current = scope;
      } else if (preservedRange && chartData.length) {
        scale?.setVisibleLogicalRange(preservedRange);
      }
      displayedHistory.current = chartData;
    } finally {
      syncingRef.current = false;
    }
  }, [chartData, chartType, scope, range]);

  React.useEffect(() => {
    const series = seriesRef.current;
    const last = liveBarRef.current ?? chartData.at(-1);
    const exchange = history.data?.exchange;
    if (replaying || !series || !quote || !last || !exchange) return;
    const now = Date.now();
    const time = quoteBucket(quote.tradeTimestamp, timeframe, exchange, exchangeSchedule.data, last.time, now);
    const live = time === undefined ? undefined : applyQuoteToBar(last, time, quote.price);
    if (!live) {
      if (history.isFetching || exchangeSchedule.isPending || quote.price === last.close ||
          !shouldRefreshCandlesForQuote(quote, exchange, exchangeSchedule.data, now)) return;
      const trade = `${quote.tradeTimestamp ?? ''}:${quote.price}`;
      const previous = quoteHistoryRefresh.current;
      if (previous?.scope === scope && (previous.trade === trade || now - previous.at < 10_000)) return;
      quoteHistoryRefresh.current = { scope, at: now, trade };
      pendingHistoryRefresh.current = { instrument, resolution };
      void queryClient.invalidateQueries({ queryKey: chartHistoryOptions(instrument, resolution).queryKey, exact: true });
      return;
    }
    if (live === liveBarRef.current) return;
    liveBarRef.current = live;
    updateMain(series, live);
    setLiveLegend({ history: chartData, bar: live });
  }, [chartData, chartType, chartOptions, quote, timeframe, replaying, history.data?.exchange, exchangeSchedule.data,
    history.isFetching, exchangeSchedule.isPending, scope, instrument, resolution, queryClient]);

  const livePriceLine = useRef<IPriceLine | null>(null);
  const livePrice = quote?.price;
  const showLivePrice = !replaying && workspace.priceLine && livePrice !== undefined;
  React.useEffect(() => {
    const series = seriesRef.current;
    if (!showLivePrice || !series) return;
    const line = series.createPriceLine({
      price: 0, lineWidth: 1, lineStyle: 2, axisLabelVisible: false, lineVisible: false, title: 'LTP',
    });
    livePriceLine.current = line;
    return () => {
      livePriceLine.current = null;
      if (seriesRef.current === series) series.removePriceLine(line);
    };
  }, [showLivePrice, chartType]);

  React.useEffect(() => {
    if (livePrice !== undefined) livePriceLine.current?.applyOptions({ price: livePrice, color: palette.info, axisLabelVisible: true, lineVisible: true });
  }, [livePrice, showLivePrice, chartType, palette.info]);

  React.useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const registry: ISeriesApi<'Line' | 'Histogram'>[] = [];
    const main = seriesRef.current;
    const overlays: Parameters<MainSeries['attachPrimitive']>[0][] = [];
    for (const { indicator, series: studySeries } of studies) {
      if (separatePaneIndicators.has(indicator.kind)) continue;
      if (main && (indicator.kind === 'Volume Profile' || indicator.kind === 'Ichimoku Cloud')) {
        const scale = chart.timeScale();
        const priceToY = (price: number) => main.priceToCoordinate(price);
        const view = indicator.kind === 'Volume Profile'
          ? profileOverlay(chartData, () => scale.getVisibleLogicalRange(), priceToY, indicator.color)
          : cloudOverlay(chartData, index => scale.logicalToCoordinate(index), priceToY, palette.rising, palette.falling);
        const primitive = { paneViews: () => [view] };
        main.attachPrimitive(primitive);
        overlays.push(primitive);
      }
      const pane = indicator.kind === 'Volume';
      studySeries.forEach((points, index) => {
        const options = { color: indicator.color, priceScaleId: pane ? indicator.id : 'right', priceLineVisible: false, lastValueVisible: false };
        const series = indicator.kind === 'Volume' ? chart.addHistogramSeries(options) : chart.addLineSeries({ ...options, lineWidth: 1, lineStyle: index ? 2 : 0,
          lineType: indicator.kind === 'Pivot Points' || indicator.kind === 'CPR' || indicator.kind === 'ORB' || indicator.kind === 'Fibonacci Retracement' || indicator.kind === 'AGP123R 1-2-3' ? 1 : 0,
        });
        series.setData(indicator.kind === 'Volume' ? points.map((point, barIndex) => ({
          ...point, color: `${chartData[barIndex].close >= chartData[barIndex].open ? palette.rising : palette.falling}CC`,
        })) : points);
        if (pane) series.priceScale().applyOptions({ scaleMargins: { top: 0.78, bottom: 0.02 } });
        registry.push(series);
      });
    }
    return () => {
      if (chartRef.current !== chart) return;
      if (main && seriesRef.current === main) for (const overlay of overlays) main.detachPrimitive(overlay);
      for (const series of registry) chart.removeSeries(series);
    };
  }, [chartData, chartType, chartOptions, studies, palette]);

  React.useEffect(() => {
    const chart = chartRef.current;
    const bars = compareHistory.data?.candles;
    if (!chart || !bars?.length || !chartData.length || replaying || comparePane || comparisonInstrument === instrument) return;
    const mainTimes = new Set(chartData.map(bar => candleTimeKey(bar.time)));
    const overlap = bars.filter(bar => mainTimes.has(candleTimeKey(bar.time)));
    const start = overlap.at(0)?.close;
    if (!start) return;
    const comparison = chart.addLineSeries({
      color: palette.warning, title: compareSymbol, priceScaleId: 'left', priceLineVisible: false,
      priceFormat: { type: 'custom', minMove: 0.01, formatter: (value: number) => `${value.toFixed(2)}%` },
    });
    comparison.setData(overlap.map(bar => ({ time: bar.time, value: (bar.close / start - 1) * 100 })));
    chart.priceScale('left').applyOptions({ visible: true });
    return () => {
      if (chartRef.current !== chart) return;
      chart.removeSeries(comparison);
      chart.priceScale('left').applyOptions({ visible: false });
    };
  }, [compareHistory.data, chartData, comparisonInstrument, instrument, compareSymbol, chartType, chartOptions, replaying, comparePane, palette.warning, palette.info]);

  React.useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;
    const markers: SeriesMarker<Time>[] = workspace.eventMarkers ? eventMarkers.map(marker => ({
      id: marker.id,
      time: marker.time,
      position: 'belowBar',
      shape: marker.events.some(event => event.kind === 'filing') ? 'square' : 'circle',
      color: marker.events.some(event => event.kind === 'filing') ? palette.warning : palette.info,
      text: marker.events.length > 1 ? `${marker.events.length} events` : marker.events[0].kind === 'filing' ? 'Filing' : 'News',
    })) : [];
    const lines: ReturnType<MainSeries['createPriceLine']>[] = [];
    const sameSymbol = (ticker: string) => ticker.toUpperCase().replace(/\.NS$/, '') === symbol.replace(/\.NS$/, '');
    if (tradeOverlay && !replaying) {
      const millis = (bar: CandleData) => typeof bar.time === 'number' ? bar.time * 1000 : Date.parse(String(bar.time) + 'T09:15:00+05:30');
      const interval = RESOLUTIONS[resolution].minutes * 60000 || 86400000;
      for (const order of orders.filter(order => sameSymbol(order.symbol) && order.filledQuantity > 0)) {
        const bar = chartData.find(candle => order.timestamp >= millis(candle) && order.timestamp < millis(candle) + interval);
        if (!bar) continue;
        markers.push({ time: bar.time, position: order.side === 'BUY' ? 'belowBar' : 'aboveBar',
          shape: order.side === 'BUY' ? 'arrowUp' : 'arrowDown', color: order.side === 'BUY' ? palette.rising : palette.falling,
          text: `Paper ${order.side} ${order.filledQuantity}` });
      }
      for (const position of positions.filter(position => sameSymbol(position.symbol))) {
        lines.push(series.createPriceLine({ price: position.entryPrice, color: palette.primary, lineWidth: 1, lineStyle: 2, title: `Paper ${position.type} ${position.quantity}` }));
      }
    }
    if (strategyOverlay && chartData.length && [1, 3, 5, 15].includes(RESOLUTIONS[resolution].minutes)) {
      const last = chartData.at(-1);
      if (last && typeof last.time === 'number') {
        const lastDay = exchangeDate(last.time * 1000);
        const start = Date.parse(lastDay + 'T09:15:00+05:30') / 1000;
        const end = start + 15 * 60;
        const duration = RESOLUTIONS[resolution].minutes * 60;
        const opening = chartData.filter(bar => typeof bar.time === 'number' && bar.time >= start && bar.time < end);
        if (opening.length === 900 / duration && last.time >= end) {
          const high = Math.max(...opening.map(bar => bar.high));
          const low = Math.min(...opening.map(bar => bar.low));
          lines.push(series.createPriceLine({ price: high, color: palette.info, lineWidth: 1, title: 'ORB high' }));
          lines.push(series.createPriceLine({ price: low, color: palette.falling, lineWidth: 1, title: 'ORB low' }));
          const breakout = chartData.find(bar => typeof bar.time === 'number' && bar.time >= end && (bar.close > high || bar.close < low));
          if (breakout) markers.push({ time: breakout.time, position: 'aboveBar', shape: 'circle', color: palette.info, text: 'ORB break' });
        }
      }
    }
    const hasAgp123r = workspace.indicators.some(ind => ind.visible && ind.kind === 'AGP123R 1-2-3');
    if (hasAgp123r && chartData.length >= 15) {
      const agpSignals = agp123rSignals(chartData);
      for (const sig of agpSignals) {
        markers.push({
          time: sig.time,
          position: sig.direction === 'bullish' ? 'belowBar' : 'aboveBar',
          shape: sig.direction === 'bullish' ? 'arrowUp' : 'arrowDown',
          color: sig.direction === 'bullish' ? palette.rising : palette.falling,
          text: sig.direction === 'bullish' ? 'BUY' : 'SELL',
        });
      }
      const latest = agpSignals.at(-1);
      if (latest) {
        lines.push(series.createPriceLine({
          price: latest.entry,
          color: latest.direction === 'bullish' ? palette.rising : palette.falling,
          lineWidth: 1,
          lineStyle: 2,
          title: `AGP ${latest.direction === 'bullish' ? 'BUY' : 'SELL'}`,
        }));
        lines.push(series.createPriceLine({
          price: latest.stop,
          color: palette.falling,
          lineWidth: 1,
          lineStyle: 2,
          title: 'SL (0.15×ATR)',
        }));
        lines.push(series.createPriceLine({
          price: latest.target,
          color: palette.rising,
          lineWidth: 1,
          lineStyle: 2,
          title: 'TP (1:3)',
        }));
      }
    }
    series.setMarkers(markers.sort((a, b) => a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
    return () => {
      if (seriesRef.current !== series) return;
      series.setMarkers([]);
      lines.forEach(line => series.removePriceLine(line));
    };
  }, [chartData, chartType, chartOptions, symbol, resolution, tradeOverlay, strategyOverlay, orders, positions, replaying, workspace.eventMarkers, workspace.indicators, eventMarkers, palette]);

  const drawingPrimitives = useRef(new Map<string, ReturnType<typeof drawingPrimitive>>());
  const drawingKey = drawingSymbolKey(symbol);
  const drawings = useMemo(
    () => workspace.drawings.filter(drawing => drawingSymbolKey(drawing.symbol) === drawingKey),
    [drawingKey, workspace.drawings],
  );
  const replaceDrawings = React.useCallback((next: Drawing[]) => {
    setUndo(previous => [...previous.slice(-29), workspace.drawings]);
    setRedo([]);
    setWorkspace(previous => ({ ...previous, drawings: next }));
  }, [workspace.drawings]);

  const linkedPositionRequest = searchParams.get('paperRisk');
  const editedPaperDrawing = paperRiskEditor?.drawingId ? drawings.find(drawing => drawing.id === paperRiskEditor.drawingId) : undefined;

  const openPaperRisk = (drawingId?: string) => {
    setActiveTool(null);
    setMovingDrawingPoint(undefined);
    setDrawSheetOpen(false);
    setPaperRiskEditor({ scope, drawingId });
  };

  const closePaperRisk = () => {
    setPaperRiskEditor(null);
    if (linkedPositionRequest) {
      const params = new URLSearchParams(searchParams);
      params.delete('paperRisk');
      setSearchParams(params, { replace: true });
    }
  };

  const savePaperRisk = (position: Position, target: number, stop: number) => {
    const last = chartData.at(-1);
    if (replaying || !last || !calculatePaperRisk(position, target, stop)) return;
    if (paperRiskEditor?.drawingId && (!editedPaperDrawing || editedPaperDrawing.locked)) return;
    const timestamp = new Date().toISOString();
    const nextCandleIndex = chartData.findIndex(bar => drawingTimeMilliseconds(bar.time) > position.timestamp);
    const entryCandle = nextCandleIndex < 0 ? last : chartData[Math.max(0, nextCandleIndex - 1)];
    const points = [
      { time: editedPaperDrawing?.points[0].time ?? entryCandle.time, price: position.entryPrice },
      { time: editedPaperDrawing?.points[1].time ?? last.time, price: target },
      { time: editedPaperDrawing?.points[2].time ?? last.time, price: stop },
    ];
    const drawing: Drawing = {
      id: crypto.randomUUID(), kind: 'measure', symbol, resolution: timeframe,
      color: palette.primary, visible: true, locked: false, createdAt: timestamp, ...editedPaperDrawing,
      points, paperPositionId: position.id, updatedAt: timestamp,
    };
    replaceDrawings(editedPaperDrawing
      ? workspace.drawings.map(item => item.id === editedPaperDrawing.id ? drawing : item)
      : [...workspace.drawings, drawing]);
    closePaperRisk();
    setSelectedDrawingId(drawing.id);
    setFeedback('Paper measurement saved');
  };

  const selectedDrawing = activeTool ? undefined : drawings.find(drawing => drawing.visible && drawing.id === selectedDrawingId);

  const selectedPaperPosition = selectedDrawing?.paperPositionId ? paperPositionById.get(selectedDrawing.paperPositionId) : undefined;
  const selectedRisk = selectedDrawing && selectedPaperPosition && !replaying
    ? calculatePaperRisk(selectedPaperPosition, selectedDrawing.points[1].price, selectedDrawing.points[2].price)
    : null;

  React.useEffect(() => {
    if (!selectedDrawing) setSelectedDrawingId(null);
    if (!selectedDrawing || selectedDrawing.locked) setMovingDrawingPoint(undefined);
  }, [selectedDrawing]);

  React.useEffect(() => {
    setSelectedDrawingId(null);
    setMovingDrawingPoint(undefined);
  }, [symbol, timeframe, activeTool]);

  React.useEffect(() => {
    const main = seriesRef.current;
    const chart = chartRef.current;
    if (!main || !chart) return;
    const priceLines: ReturnType<MainSeries['createPriceLine']>[] = [];
    const primitives = new Map<string, ReturnType<typeof drawingPrimitive>>();
    const projectTime = drawingTimeline(chartData, timeframe);
    const timeScale = chart.timeScale();
    for (const drawing of drawings.filter(item => item.visible)) {
      if (drawing.kind === 'horizontal') {
        priceLines.push(main.createPriceLine({ price: drawing.points[0].price, color: drawing.color, lineWidth: 1, title: 'Drawing' }));
      }
      const paperPosition = drawing.paperPositionId ? paperPositionById.get(drawing.paperPositionId) : undefined;
      if (drawing.paperPositionId && (replaying || !paperPosition)) continue;
      const plotted = paperPosition ? {
        ...drawing, points: drawing.points.map((point, index) => index === 0 ? { ...point, price: paperPosition.entryPrice } : point),
      } : drawing;
      const measurement = paperPosition ? calculatePaperRisk(paperPosition, drawing.points[1].price, drawing.points[2].price) : null;
      const paperRiskLabel = paperPosition ? measurement
        ? `Paper ${paperPosition.type} · Risk ${formatQuotePrice(measurement.risk)} · Reward ${formatQuotePrice(measurement.reward)} · R/R ${measurement.rewardToRisk.toFixed(2)}:1`
        : `Paper ${paperPosition.type} · Check target and stop` : undefined;
      const primitive = drawingPrimitive(chart, main, plotted, time => projectTime(time, value => timeScale.timeToCoordinate(value)),
        drawing.id === selectedDrawing?.id, drawing.id === selectedDrawing?.id ? movingDrawingPoint : undefined, paperRiskLabel, palette.text);
      main.attachPrimitive(primitive);
      primitives.set(drawing.id, primitive);
    }
    drawingPrimitives.current = primitives;
    return () => {
      drawingPrimitives.current = new Map();
      if (chartRef.current !== chart || seriesRef.current !== main) return;
      priceLines.forEach(line => main.removePriceLine(line));
      primitives.forEach(item => main.detachPrimitive(item));
    };
  }, [chartType, chartOptions, chartData, drawings, timeframe, selectedDrawing?.id, movingDrawingPoint, paperPositionById, replaying, palette]);

  const alertLinesKey = JSON.stringify(activeAlerts.filter(rule => !rule.rung && !rule.paused && Number.isFinite(rule.price)
    && ['above', 'below', 'target', 'stop', 'cross_above', 'cross_below', 'enter_range', 'leave_range'].includes(rule.type)
    && (!rule.expires || rule.expires >= sessionDay)));
  React.useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;
    if (replaying) return;
    const rules = JSON.parse(alertLinesKey) as AlertRule[];
    const lines = rules.map(rule => series.createPriceLine({ price: rule.price!, color: palette.warning, lineWidth: 1, lineStyle: 2, title: `Alert ${rule.type}` }));
    return () => { if (seriesRef.current === series) lines.forEach(line => series.removePriceLine(line)); };
  }, [alertLinesKey, chartType, chartOptions, replaying, palette.warning]);

  const openPriceAlert = React.useCallback((price: number, ticker = symbol) => {
    if (replaying || saveAlert.isPending || !Number.isFinite(price) || price < 0) return;
    saveAlert.reset();
    const focused = document.activeElement;
    alertOpener.current = focused instanceof HTMLElement && focused !== document.body ? focused : containerRef.current;
    setPriceMenu(null);
    setFeedback('');
    setActiveTool(null);
    setDraft([]);
    setAlertDraft({ symbol: ticker, price: Math.round(price), direction: 'above' });
    setShowAlerts(true);
  }, [replaying, saveAlert, symbol]);

  const dismissPriceMenu = React.useCallback(() => {
    setPriceMenu(null);
    if (document.activeElement?.closest('[role="menu"][aria-label="Chart context menu"]')) {
      containerRef.current?.focus({ preventScroll: true });
    }
  }, []);

  function tabFromPriceMenu(backward: boolean) {
    const origin = containerRef.current;
    const workspaceElement = wrapperRef.current;
    if (!origin || !workspaceElement) return;
    const candidates = Array.from(workspaceElement.querySelectorAll<HTMLElement>(
      'a[href], button, input, select, textarea, summary, [tabindex]',
    )).filter(element => (element.tabIndex >= 0 || element.tagName === 'SUMMARY') &&
      !element.matches(':disabled') && !element.closest('[inert], [role="menu"]') &&
      element.getClientRects().length > 0 && getComputedStyle(element).visibility === 'visible');
    const adjacent = candidates[candidates.indexOf(origin) + (backward ? -1 : 1)];
    setPriceMenu(null);
    (adjacent ?? origin).focus();
  }

  const hasAlertDraft = alertDraft !== null;
  React.useLayoutEffect(() => {
    if (hasAlertDraft) {
      alertPriceInputRef.current?.focus();
      return;
    }
    const opener = alertOpener.current;
    if (!opener) return;
    alertOpener.current = null;
    if (alertConfirmation.current) {
      alertConfirmation.current.focus();
      return;
    }
    if (opener.isConnected && opener.getClientRects().length && !opener.matches(':disabled')) {
      opener.focus({ preventScroll: true });
    } else {
      containerRef.current?.focus();
    }
  }, [hasAlertDraft]);

  const draftPrice = alertDraft?.symbol === symbol && ['above', 'below', 'cross_above', 'cross_below', 'enter_range', 'leave_range'].includes(alertDraft.direction)
    ? alertDraft.price : undefined;
  React.useEffect(() => {
    const series = seriesRef.current;
    if (!series || replaying || draftPrice === undefined || !Number.isFinite(draftPrice) || draftPrice <= 0) return;
    const line = series.createPriceLine({
      price: draftPrice, color: palette.primary, lineWidth: 1, lineStyle: 3, title: 'Alert draft',
    });
    return () => { if (seriesRef.current === series) series.removePriceLine(line); };
  }, [draftPrice, chartType, chartOptions, replaying, palette.primary]);

  function openChartPriceMenu(rect: DOMRect, pointer?: { x: number; y: number }) {
    const series = seriesRef.current;
    if (!series || replaying || saveAlert.isPending || !chartData.length) return;
    const y = pointer ? pointer.y - rect.top : null;
    // The time scale sits below the price pane and has no price coordinate.
    if (y !== null && (y < 0 || y >= rect.height - (chartRef.current?.timeScale().height() ?? 0))) return;
    let price = y === null ? keyboardCandle?.close ?? crosshair?.candle.close ?? quote?.price ?? chartData.at(-1)?.close : series.coordinateToPrice(y);
    if (y !== null) {
      const nearby = [
        ...drawings.filter(item => item.visible && item.kind === 'horizontal').map(item => item.points[0].price),
        ...(JSON.parse(alertLinesKey) as AlertRule[]).flatMap(rule => rule.price === undefined ? [] : [rule.price]),
      ].map(level => {
        const coordinate = series.priceToCoordinate(level);
        return { level, distance: coordinate === null ? Infinity : Math.abs(coordinate - y) };
      }).sort((a, b) => a.distance - b.distance)[0];
      if (nearby && nearby.distance <= 6) price = nearby.level;
    }
    if (price == null || !Number.isFinite(price) || price <= 0) return;
    setPriceMenu({ x: pointer?.x ?? rect.left + 20, y: pointer?.y ?? rect.top + 20, price });
  }

  const placeDrawingPoint = React.useCallback((price: number, time?: Time) => {
    if (!activeTool || !Number.isFinite(price)) return;
    if (activeTool === 'alert') {
      if (replaying || price <= 0) return;
      openPriceAlert(price);
    } else {
      if (time === undefined) return;
      const candle = magnet ? chartDataRef.current.find(bar => candleTimeKey(bar.time) === candleTimeKey(time)) : undefined;
      const snapped = candle ? [candle.open, candle.high, candle.low, candle.close]
        .reduce((best, candidate) => Math.abs(candidate - price) < Math.abs(best - price) ? candidate : best) : price;
      const next = { time: candleTimeKey(time) as Time, price: snapped };
      if (draft.at(-1)?.time === next.time && ['trend', 'channel', 'measure'].includes(activeTool)) {
        setFeedback('Choose a different candle for the next point.');
        return;
      }
      setFeedback('');
      const points = [...draft, next];
      if (points.length < DRAWING_POINTS[activeTool]) { setDraft(points); return; }
      if (activeTool === 'text' && !annotation.trim()) { setFeedback('Enter annotation text before placing it.'); return; }
      const now = new Date().toISOString();
      const drawing: Drawing = { id: crypto.randomUUID(), kind: activeTool, symbol, resolution: timeframe,
        points, text: activeTool === 'text' ? annotation.trim().slice(0, 120) : undefined,
        color: palette.primary, locked: false, visible: true, createdAt: now, updatedAt: now };
      setUndo(previous => [...previous.slice(-29), workspaceRef.current.drawings]);
      setRedo([]);
      setWorkspace(previous => ({ ...previous, drawings: [...previous.drawings, drawing] }));
      setFeedback('Drawing saved');
    }
    setActiveTool(null);
    setDraft([]);
  }, [activeTool, draft, symbol, timeframe, openPriceAlert, magnet, replaying, annotation, palette]);

  React.useEffect(() => {
    const chart = chartRef.current;
    const main = seriesRef.current;
    if (!chart || !main || !activeTool) return;
    const click: Parameters<IChartApi['subscribeClick']>[0] = ({ point, time }) => {
      if (!point) return;
      const price = main.coordinateToPrice(point.y);
      if (price !== null) placeDrawingPoint(price, time);
    };
    chart.subscribeClick(click);
    return () => { if (chartRef.current === chart) chart.unsubscribeClick(click); };
  }, [activeTool, placeDrawingPoint, chartType, chartOptions]);

  React.useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !workspace.eventMarkers || !eventMarkers.length || activeTool || movingDrawingPoint !== undefined) return;
    const openMarker: Parameters<IChartApi['subscribeClick']>[0] = ({ hoveredObjectId }) => {
      const marker = eventMarkers.find(item => item.id === hoveredObjectId);
      if (marker) setEventPanel({ scope, id: marker.id });
    };
    chart.subscribeClick(openMarker);
    return () => { if (chartRef.current === chart) chart.unsubscribeClick(openMarker); };
  }, [workspace.eventMarkers, eventMarkers, activeTool, movingDrawingPoint, scope, chartType, chartOptions]);

  function editDrawingOnCanvas(event: React.MouseEvent<HTMLDivElement>) {
    const start = drawingPointerStart.current;
    drawingPointerStart.current = null;
    const chart = chartRef.current;
    const main = seriesRef.current;
    if (activeTool || !chart || !main || !start ||
        Math.hypot(event.clientX - start.x, event.clientY - start.y) > 8) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const scale = chart.timeScale();
    const point = { x: event.clientX - rect.left - chart.priceScale('left').width(), y: event.clientY - rect.top };
    if (point.x < 0 || point.x >= scale.width() || point.y < 0 || point.y >= rect.height - scale.height()) return;
    const time = scale.coordinateToTime(point.x) ?? undefined;
    const price = main.coordinateToPrice(point.y);
    if (selectedDrawing && !selectedDrawing.locked && movingDrawingPoint !== undefined) {
      const previous = selectedDrawing.points[movingDrawingPoint];
      if (!previous) return;
      const priceOnly = selectedDrawing.kind === 'horizontal';
      const timeOnly = selectedDrawing.kind === 'vertical';
      if ((!priceOnly && time === undefined) || (!timeOnly && (price === null || !Number.isFinite(price) || price <= 0))) return;
      const nextTime = priceOnly ? previous.time : candleTimeKey(time!) as Time;
      if (!selectedDrawing.paperPositionId && ['trend', 'channel', 'measure'].includes(selectedDrawing.kind) &&
        selectedDrawing.points.some((item, index) => index !== movingDrawingPoint && candleTimeKey(item.time) === candleTimeKey(nextTime))) {
        setFeedback('Choose a different candle for this point.');
        return;
      }
      const candle = magnet && time !== undefined ? chartDataRef.current.find(bar => candleTimeKey(bar.time) === candleTimeKey(time)) : undefined;
      const nextPrice = timeOnly ? previous.price : price!;
      const snapped = candle && !timeOnly ? [candle.open, candle.high, candle.low, candle.close]
        .reduce((best, candidate) => Math.abs(candidate - nextPrice) < Math.abs(best - nextPrice) ? candidate : best) : nextPrice;
      if (nextTime !== previous.time || snapped !== previous.price) {
        replaceDrawings(workspaceRef.current.drawings.map(drawing => drawing.id === selectedDrawing.id ? {
          ...drawing, updatedAt: new Date().toISOString(),
          points: drawing.points.map((anchor, index) => index === movingDrawingPoint ? { time: nextTime, price: snapped } : anchor),
        } : drawing));
        setFeedback('Drawing updated');
      }
      setMovingDrawingPoint(undefined);
      return;
    }

    const primitives = drawingPrimitives.current;
    const selectedHit = selectedDrawing ? primitives.get(selectedDrawing.id)?.hitTest?.(point.x, point.y) : null;
    const allHits = () => [...primitives.values()].reverse()
      .map(primitive => primitive.hitTest?.(point.x, point.y)).find(Boolean);
    const hit = selectedHit ?? allHits();
    if (!hit) {
      setSelectedDrawingId(null);
      return;
    }
    const [, id, anchor] = hit.externalId.split(':');
    const drawing = drawings.find(item => item.id === id && item.visible);
    if (!drawing) return;
    setSelectedDrawingId(drawing.id);
    setFeedback('');
    if (anchor !== undefined && !drawing.locked) setMovingDrawingPoint(Number(anchor));
  }

  React.useEffect(() => {
    if (activeTool === null && keyboardPoint) {
      chartRef.current?.clearCrosshairPosition();
      setKeyboardPoint(null);
    }
  }, [activeTool, keyboardPoint]);

  function handleDrawingKey(event: React.KeyboardEvent<HTMLDivElement>) {
    if (!activeTool || event.altKey || event.ctrlKey || event.metaKey) return;
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Enter', ' '].includes(event.key)) return;
    const chart = chartRef.current;
    const series = seriesRef.current;
    if (!chart || !series || !chartData.length) return;
    event.preventDefault();

    const scale = chart.timeScale();
    const visible = scale.getVisibleLogicalRange();
    const lastVisible = Math.max(0, Math.min(chartData.length - 1, Math.floor(visible?.to ?? chartData.length - 1)));
    const initial = keyboardPoint ?? draft.at(-1);
    const initialIndex = initial ? chartData.findIndex(bar => candleTimeKey(bar.time) === candleTimeKey(initial.time)) : -1;
    const current = initialIndex >= 0 ? initialIndex : lastVisible;
    const offset = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0;
    const index = Math.max(0, Math.min(chartData.length - 1, current + offset));
    const bar = chartData[index];
    let price = initial?.price ?? bar.close;

    if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      const y = series.priceToCoordinate(price);
      const height = event.currentTarget.clientHeight - scale.height();
      if (y !== null && height > 2) {
        const step = (event.key === 'ArrowUp' ? -1 : 1) * (event.shiftKey ? 24 : 4);
        price = series.coordinateToPrice(Math.max(1, Math.min(height - 1, y + step))) ?? price;
      }
    }
    if (event.key === 'Enter' || event.key === ' ') {
      // Holding the key should never commit several points.
      if (!event.repeat) placeDrawingPoint(price, bar.time);
      return;
    }
    if (visible && (index < visible.from || index > visible.to)) {
      const shift = index < visible.from ? index - visible.from : index - visible.to;
      scale.setVisibleLogicalRange({ from: visible.from + shift, to: visible.to + shift });
    }
    chart.setCrosshairPosition(price, bar.time, series);
    setKeyboardPoint({ time: bar.time, price });
  }

  const handleTimeframeChange = (value: string) => {
    const next = chartResolution(value);
    setWorkspace(previous => ({ ...previous, resolution: next }));
    const params = new URLSearchParams(searchParams);
    params.set('resolution', next);
    setSearchParams(params);
  };
  const handleSymbolChange = (value: string) => {
    const next = normalizeChartSymbol(value);
    if (!next) return;
    setSymbolInput(formatStockSymbol(next));
    setWorkspace(previous => ({
      ...previous, symbol: next, recent: [next, ...previous.recent.filter(item => item !== next)].slice(0, 10),
      paneSymbols: sanitizePaneSymbols((previous.paneSymbols ?? []).map(item =>
        chartInstrumentKey(item) === chartInstrumentKey(next) ? symbol : item
      )),
    }));
    const params = new URLSearchParams(searchParams);
    params.set('symbol', next);
    params.delete('paperRisk');
    setSearchParams(params);
    setSearchOpen(false);
    setSearchIndex(-1);
  };

  const selected = layouts.find(item => item.id === selectedLayout);
  const saveLayout = () => {
    const name = layoutName.trim().slice(0, 60);
    if (!name) return;
    const layout = { id: crypto.randomUUID(), name, workspace: { ...workspace, symbol, resolution: timeframe } };
    setLayouts(previous => [...previous, layout]);
    setSelectedLayout(layout.id);
    setLayoutFeedback(`Layout saved · ${name}`);
  };
  const loadLayout = () => {
    if (!selected) return;
    setWorkspace(selected.workspace);
    setLayoutFeedback(`Layout loaded · ${selected.name}`);
    setSearchParams({ symbol: selected.workspace.symbol, resolution: selected.workspace.resolution });
    fittedScope.current = '';
    setReplayIndex(null);
  };

  const addPricePane = (event: React.FormEvent) => {
    event.preventDefault();
    const ticker = normalizeChartSymbol(paneInput);
    const key = chartInstrumentKey(ticker);
    if (!ticker) return setPaneMessage('Enter a valid stock symbol.');
    if (key === instrument || paneSymbols.some(item => chartInstrumentKey(item) === key)) {
      return setPaneMessage('That symbol already has a chart.');
    }
    if (paneSymbols.length >= MAX_COMPANION_PANES) return setPaneMessage('Remove a pane before adding another.');
    setWorkspace(previous => ({
      ...previous, pricePaneLayout: 'multi', paneSymbols: sanitizePaneSymbols([...paneSymbols, ticker]),
    }));
    setPaneInput('');
    setPaneMessage('');
  };
  const removePricePane = (ticker: string) => {
    setWorkspace(previous => ({ ...previous, paneSymbols: (previous.paneSymbols ?? []).filter(item => item !== ticker) }));
    setPaneMessage('');
  };
  const promotePane = (ticker: string) => {
    handleSymbolChange(ticker);
    setPaneMessage('');
  };

  const patchIndicator = (id: string, patch: Partial<Indicator>) => setWorkspace(previous => ({
    ...previous, indicators: previous.indicators.map(item => item.id === id ? { ...item, ...patch } : item),
  }));
  const moveIndicator = (index: number, direction: number) => setWorkspace(previous => {
    const next = [...previous.indicators];
    const target = index + direction;
    if (target < 0 || target >= next.length) return previous;
    [next[index], next[target]] = [next[target], next[index]];
    return { ...previous, indicators: next };
  });
  const applyRange = (bars: number) => {
    const scale = chartRef.current?.timeScale();
    const count = chartData.length;
    if (scale && count) {
      if (bars && count > bars) scale.setVisibleLogicalRange({ from: count - bars, to: count - 1 });
      else scale.fitContent();
    }
    setWorkspace(previous => ({ ...previous, range: bars }));
  };

  const resetChartPosition = React.useCallback(() => {
    chartRef.current?.priceScale('right').applyOptions({ autoScale: true });
    chartRef.current?.timeScale().fitContent();
    setPriceMenu(null);
  }, []);

  const fitChart = React.useCallback(() => {
    chartRef.current?.timeScale().fitContent();
    setWorkspace(previous => previous.range === 0 ? previous : { ...previous, range: 0 });
  }, []);

  const handleRefresh = () => {
    void history.refetch();
    void quotes.refetch();
  };

  const handleFullscreen = () => {
    const el = wrapperRef.current;
    if (!el) return;
    if (!document.fullscreenElement) {
      el.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  };

  React.useEffect(() => {
    const onChange = () => setFullscreen(!!document.fullscreenElement);
    document.addEventListener('fullscreenchange', onChange);
    onChange();
    return () => document.removeEventListener('fullscreenchange', onChange);
  }, []);

  React.useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && event.target instanceof Element && event.target.closest('dialog:modal')) return;
      if (event.key === 'Escape') { setSelectedDrawingId(null); setMovingDrawingPoint(undefined); setActiveTool(null); setDraft([]); setAlertDraft(null); setPriceMenu(null); return; }
      if (event.target instanceof HTMLElement && (event.target.matches('input, select, textarea') || event.target.isContentEditable)) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === '/') { event.preventDefault(); setSearchOpen(true); symbolInputRef.current?.focus(); }
      if (event.key === '0') fitChart();
      if (event.key.toLowerCase() === 'i') setShowIndicators(value => !value);
      if (event.key.toLowerCase() === 'f') {
        if (document.fullscreenElement) void document.exitFullscreen().catch(() => {});
        else void wrapperRef.current?.requestFullscreen?.().catch(() => {});
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [fitChart]);

  const [inspection, setInspection] = React.useState<{ scope: string; index: number } | null>(null);
  const inspectionIndex = inspection?.scope === scope ? Math.min(inspection.index, chartData.length - 1) : -1;
  const keyboardCandle = !activeTool && inspectionIndex >= 0 ? chartData[inspectionIndex] : undefined;
  const latestCandle = !replaying && liveLegend?.history === chartData ? liveLegend.bar : indicators.last;
  const selectedCandle = keyboardCandle ?? crosshair?.candle;
  const inspectedCandle = !selectedCandle || (latestCandle && candleTimeKey(selectedCandle.time) === candleTimeKey(latestCandle.time))
    ? latestCandle : selectedCandle;
  const inspectCandle = (index: number) => {
    const bar = chartData[index];
    const series = seriesRef.current;
    if (!bar || !series) return;
    chartRef.current?.setCrosshairPosition(bar.close, bar.time, series);
    paneCrosshair.publish(bar.time, 'main');
    setInspection({ scope, index });
  };
  const stopInspection = () => {
    if (!inspection) return;
    setInspection(null);
    chartRef.current?.clearCrosshairPosition();
    paneCrosshair.publish(undefined, 'main');
  };
  const inspectedTime = inspectedCandle ? candleTimeKey(inspectedCandle.time) : undefined;
  const legendStudies = inspectedTime === undefined ? [] : studies.flatMap(({ indicator, values }) => values.flatMap(({ label, byTime }) => {
    const value = byTime.get(inspectedTime);
    return value === undefined ? [] : [{ key: `${indicator.id}:${label}`, label, value }];
  }));
  const [compact, setCompact] = React.useState(false);
  const [drawSheetOpen, setDrawSheetOpen] = React.useState(false);
  const watchlistDialog = useRef<HTMLDialogElement>(null);
  const drawingDialog = useRef<HTMLDialogElement>(null);
  const focusDrawingPlot = useRef(false);

  React.useLayoutEffect(() => {
    const workspaceElement = wrapperRef.current;
    if (!workspaceElement) return;
    const observer = new ResizeObserver(([entry]) => setCompact(entry.contentRect.width < 960));
    observer.observe(workspaceElement);
    return () => observer.disconnect();
  }, []);

  React.useLayoutEffect(() => {
    const dialog = watchlistDialog.current;
    if (!dialog) return;
    if (compact && showWatchlist) dialog.showModal();
    else if (showWatchlist) dialog.show();
    return () => dialog.close();
  }, [compact, showWatchlist]);

  React.useLayoutEffect(() => {
    const dialog = drawingDialog.current;
    if (!dialog) return;
    if (!compact) {
      dialog.setAttribute('open', '');
      return () => dialog.removeAttribute('open');
    }
    if (drawSheetOpen) dialog.showModal();
    else if (focusDrawingPlot.current) {
      focusDrawingPlot.current = false;
      containerRef.current?.focus();
    }
    return () => dialog.close();
  }, [compact, drawSheetOpen]);

  return (
    <div ref={wrapperRef} style={chartThemeStyle(chartTheme)} className="chart-workspace relative flex-1 flex flex-col overflow-auto bg-background [&_:is(button,input,select,summary,a):focus-visible]:outline-2 [&_:is(button,input,select,summary,a):focus-visible]:outline-offset-2 [&_:is(button,input,select,summary,a):focus-visible]:outline-focus-ring">
      <div className="relative shrink-0">
        <div className="chart-header">
        <div className="chart-instrument">
          <div className="relative w-36 sm:w-48 lg:w-56 shrink-0">
            <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
            <Input
              ref={symbolInputRef}
              value={symbolInput}
              onFocus={() => setSearchOpen(true)}
              onBlur={() => { setSearchOpen(false); setSearchIndex(-1); }}
              aria-label="Chart symbol"
              role="combobox"
              aria-autocomplete="list"
              aria-expanded={searchOpen}
              aria-controls={searchOpen ? symbolResultsId : undefined}
              aria-activedescendant={activeSuggestion ? `${symbolResultsId}-${searchIndex}` : undefined}
              aria-keyshortcuts="/"
              autoComplete="off"
              onChange={event => { setSymbolInput(event.target.value); setSearchOpen(true); setSearchIndex(-1); }}
              onKeyDown={event => {
                if (event.key === 'Enter') {
                  if (isContractKey) {
                    handleSymbolChange(chooseSymbol);
                    return;
                  }
                  if (searchOpen && searching && symbolQuery.isFetching && !activeSuggestion) return;
                  const exact = suggestions.find(item => chartInstrumentKey(item.symbol) === chartInstrumentKey(chooseSymbol));
                  const typedSymbol = chartInstrumentKey(chooseSymbol) === instrument ? symbol : symbolInput;
                  handleSymbolChange(activeSuggestion?.symbol ?? exact?.symbol ?? (searching ? suggestions[0]?.symbol : undefined) ?? typedSymbol);
                }
                if (event.key === 'Escape' && searchOpen) {
                  event.stopPropagation();
                  setSearchOpen(false);
                  setSearchIndex(-1);
                }
                if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                  event.preventDefault();
                  setSearchOpen(true);
                  setSearchIndex(index => {
                    if (!suggestions.length) return -1;
                    if (event.key === 'ArrowDown') return Math.min(suggestions.length - 1, index + 1);
                    return index < 0 ? suggestions.length - 1 : Math.max(0, index - 1);
                  });
                }
              }}
              placeholder="Search symbol..."
              className="pl-9 pr-3 py-2 text-sm font-mono bg-background border-border focus:ring-primary"
            />
            {searchOpen && (
              <div className="absolute z-50 top-full left-0 w-max min-w-full max-w-[min(20rem,calc(100vw-4rem))] bg-card border rounded shadow-lg">
                <div id={symbolResultsId} role="listbox" aria-label="Symbol suggestions">
                  {suggestions.map((item, index) => (
                    <div key={item.symbol} id={`${symbolResultsId}-${index}`} role="option" aria-selected={index === searchIndex}
                      aria-label={[formatStockSymbol(item.symbol), item.name && formatStockSymbol(item.name), item.exchange].filter(Boolean).join(", ")}
                      className={cn('cursor-pointer px-3 py-2 text-left hover:bg-muted', index === searchIndex && 'bg-muted')}
                      onPointerDown={event => event.preventDefault()} onClick={() => handleSymbolChange(item.symbol)}>
                      <span className="font-mono text-sm">{formatStockSymbol(item.symbol)}</span>
                      {item.exchange && <span className="ml-2 text-xs text-muted-foreground">{item.exchange}</span>}
                      {item.name && <span className="block text-xs text-muted-foreground">{formatStockSymbol(item.name)}</span>}
                    </div>
                  ))}
                </div>
                {!suggestions.length && <p className="px-3 py-2 text-xs text-muted-foreground" role="status">
                  {!searching ? 'Search by symbol or company name' : symbolQuery.isFetching ? 'Searching…'
                    : symbolQuery.isError ? 'Symbol search unavailable. Press Enter to try this ticker.'
                    : 'No matching symbols. Press Enter to try this ticker.'}
                </p>}
              </div>
            )}
          </div>
          <span className="text-xs text-muted-foreground">{exchange}</span>
          <div className="chart-quote">
            <strong>{replaying ? 'Replay' : <LivePrice value={quote?.price} />}</strong>
            {!replaying && <span className={cn('whitespace-nowrap', quote && (quote.changePercent >= 0 ? 'text-bullish' : 'text-bearish'))}>
              {formatQuoteChange(quote?.changePercent)}
            </span>}
          </div>
          <div ref={watchPickerRef} className="relative">
            <Button
              size="sm"
              variant={inAnyWatchlist ? 'secondary' : 'outline'}
              className="h-7 gap-1.5 px-2.5 text-xs"
              aria-expanded={watchPickerOpen}
              aria-haspopup="menu"
              onClick={() => setWatchPickerOpen(open => !open)}
              title={`Add ${formatStockSymbol(symbol)} to watchlist`}
            >
              {inAnyWatchlist ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : <BookmarkPlus className="h-3.5 w-3.5" aria-hidden="true" />}
              {inAnyWatchlist ? 'Saved' : 'Watchlist'}
            </Button>
            {watchPickerOpen && (
              <div
                role="menu"
                aria-label={`Add ${formatStockSymbol(symbol)} to watchlists`}
                className="absolute left-0 z-50 mt-1 w-64 rounded-lg border border-border bg-card p-2 text-xs shadow-xl"
              >
                <p className="mb-1.5 px-1 font-semibold text-foreground">
                  Save {formatStockSymbol(symbol)} to…
                </p>
                <div className="max-h-56 space-y-1 overflow-auto">
                  <button
                    type="button"
                    role="menuitemcheckbox"
                    aria-checked={inMyWatchlist}
                    disabled={addWatch.isPending || removeWatch.isPending}
                    onClick={() => {
                      if (inMyWatchlist) {
                        const existing = watchlistQuery.data?.watchlist?.find(item => chartInstrumentKey(item.symbol) === currentKey);
                        removeWatch.mutate(existing?.symbol ?? symbol);
                      } else {
                        addWatch.mutate({
                          symbol,
                          name: details.data?.name ?? formatStockSymbol(symbol),
                          exchange: history.data?.exchange ?? 'NSE',
                        });
                      }
                    }}
                    className={cn(
                      'flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left transition-colors hover:bg-muted/60',
                      inMyWatchlist && 'bg-primary/10 text-primary',
                    )}
                  >
                    <span className="truncate font-medium">My Watchlist</span>
                    {inMyWatchlist ? <Check className="h-3.5 w-3.5 shrink-0" /> : <Plus className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />}
                  </button>
                  {addWatch.isError && (
                    <p className="px-2 text-[11px] text-warning">
                      {addWatch.error instanceof ApiError && addWatch.error.status === 401
                        ? 'Sign in to save to My Watchlist.'
                        : 'Could not update My Watchlist.'}
                    </p>
                  )}
                  {workspace.groups.map(group => {
                    const included = group.symbols.some(item => chartInstrumentKey(item) === currentKey);
                    return (
                      <button
                        key={group.id}
                        type="button"
                        role="menuitemcheckbox"
                        aria-checked={included}
                        onClick={() => toggleCustomGroup(group.id)}
                        className={cn(
                          'flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left transition-colors hover:bg-muted/60',
                          included && 'bg-primary/10 text-primary',
                        )}
                      >
                        <span className="truncate font-medium">{group.name}</span>
                        <span className="flex shrink-0 items-center gap-1.5 text-[10px] text-muted-foreground">
                          <span>{group.symbols.length}</span>
                          {included ? <Check className="h-3.5 w-3.5 text-primary" /> : <Plus className="h-3.5 w-3.5" />}
                        </span>
                      </button>
                    );
                  })}
                </div>
                <form
                  className="mt-2 flex items-center gap-1.5 border-t border-border pt-2"
                  onSubmit={event => {
                    event.preventDefault();
                    const name = pickerGroupName.trim().slice(0, 40);
                    if (!name) return;
                    const group = { id: crypto.randomUUID(), name, symbols: [symbol] };
                    setWorkspace(previous => ({ ...previous, groups: [...previous.groups, group] }));
                    setContextGroup(group.id);
                    setPickerGroupName('');
                  }}
                >
                  <input
                    aria-label="New watchlist name"
                    placeholder="New watchlist…"
                    className="h-7 min-w-0 flex-1 rounded-md border border-border bg-background px-2 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                    value={pickerGroupName}
                    onChange={event => setPickerGroupName(event.target.value)}
                  />
                  <Button type="submit" size="sm" variant="outline" className="h-7 shrink-0 px-2 text-xs">
                    Add
                  </Button>
                </form>
              </div>
            )}
          </div>
          <div className="chart-feed">
            {!replaying && <span>{sessionState}</span>}
            {!replaying && <span className={cn((connectionState === 'Offline' || connectionState === 'Reconnecting') && 'text-warning')}>{connectionState}</span>}
            <span className={cn(replaying ? 'text-info' : currentQuote ? 'text-bullish' : 'text-warning')}>{feedState}</span>
          </div>
        </div>

        <div className="chart-commands flex flex-wrap items-center gap-1.5 py-1">
          <div className="chart-favorites flex items-center gap-0.5 rounded-md bg-muted/30 p-0.5">
            {workspace.favorites.map(item => (
              <Button
                key={item}
                size="sm"
                variant="ghost"
                className={cn(
                  'h-6 rounded px-2 text-xs font-medium',
                  timeframe === item ? 'bg-primary/15 text-primary hover:bg-primary/20' : 'text-muted-foreground hover:text-foreground',
                )}
                aria-pressed={timeframe === item}
                onClick={() => handleTimeframeChange(item)}
              >
                {RESOLUTIONS[item].label}
              </Button>
            ))}
          </div>
          <select
            aria-label="Candle resolution"
            className="h-7 rounded-md border border-border bg-muted/40 px-2 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
            value={timeframe}
            onChange={event => handleTimeframeChange(event.target.value)}
          >
            {GROUPS.map(group => <optgroup key={group.label} label={group.label}>
              {group.resolutions.map(item => <option key={item} value={item}>{RESOLUTIONS[chartResolution(item)].label}</option>)}
            </optgroup>)}
          </select>
          <ChartToolButton
            label="Favorite current interval"
            className={cn('h-7 w-7', workspace.favorites.includes(timeframe) ? 'bg-primary/15 text-primary' : 'text-muted-foreground hover:text-foreground')}
            aria-pressed={workspace.favorites.includes(timeframe)}
            icon={<Star className="h-3.5 w-3.5" fill={workspace.favorites.includes(timeframe) ? 'currentColor' : 'none'} />}
            onClick={() => setWorkspace(previous => ({ ...previous, favorites: previous.favorites.includes(timeframe) ? previous.favorites.filter(item => item !== timeframe) : [...previous.favorites, timeframe] }))}
          />
          <span className="mx-0.5 h-4 w-px bg-border" aria-hidden="true" />
          <select
            aria-label="Chart type"
            className="h-7 rounded-md border border-border bg-muted/40 px-2 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
            value={chartType}
            onChange={event => setWorkspace(previous => ({ ...previous, chartType: event.target.value as ChartType }))}
          >
            <option value="candles">Candles</option><option value="bars">Bars</option><option value="line">Line</option><option value="area">Area</option>
          </select>
          <span className="mx-0.5 h-4 w-px bg-border" aria-hidden="true" />
          <Button
            size="sm"
            variant="ghost"
            className={cn('h-7 gap-1.5 px-2 text-xs', showIndicators && 'bg-primary/15 text-primary hover:bg-primary/20')}
            aria-pressed={showIndicators}
            onClick={() => setShowIndicators(value => !value)}
          >
            <Layers className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Indicators</span>
            {workspace.indicators.length > 0 && (
              <span className="rounded bg-background/70 px-1 font-mono text-[10px] leading-tight text-muted-foreground">
                {workspace.indicators.filter(i => i.visible).length}
              </span>
            )}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className={cn('h-7 gap-1.5 px-2 text-xs', showAlerts && 'bg-primary/15 text-primary hover:bg-primary/20')}
            disabled={replaying || saveAlert.isPending}
            onClick={() => openPriceAlert(quote?.price ?? chartData.at(-1)?.close ?? 0)}
          >
            <Bell className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Alert</span>
          </Button>
          <Button
            ref={eventButton}
            size="sm"
            variant="ghost"
            className={cn('h-7 gap-1.5 px-2 text-xs', eventPanelOpen && 'bg-primary/15 text-primary hover:bg-primary/20')}
            aria-expanded={eventPanelOpen}
            onClick={() => {
              if (eventPanelOpen) { closeEvents(); return; }
              setEventPanel({ scope, id: null });
            }}
          >
            <Newspaper className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Events</span>
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className={cn('h-7 gap-1 px-2 text-xs', showWatchlist && 'bg-primary/15 text-primary hover:bg-primary/20')}
            aria-label="Toggle watchlist panel"
            aria-expanded={showWatchlist}
            onClick={() => setShowWatchlist(!showWatchlist)}
          >
            <span>Lists</span>
            <ChevronDown className={cn('h-3.5 w-3.5 transition-transform', showWatchlist && 'rotate-180')} aria-hidden="true" />
          </Button>
          <div role="group" aria-label="Workspace actions" className="ml-auto flex items-center gap-0.5 border-l border-border pl-1.5">
            <ChartToolButton
              label="Fullscreen"
              className="h-7 w-7 text-muted-foreground hover:text-foreground"
              icon={<Maximize2 className="h-3.5 w-3.5" />}
              shortcut="F"
              aria-pressed={fullscreen}
              onClick={handleFullscreen}
            />
            <ChartToolButton
              label="Workspace tools"
              className={cn('h-7 w-7', showWorkspaceTools ? 'bg-primary/15 text-primary' : 'text-muted-foreground hover:text-foreground')}
              icon={<Settings2 className="h-3.5 w-3.5" />}
              aria-expanded={showWorkspaceTools}
              aria-controls="chart-workspace-controls"
              onClick={() => setShowWorkspaceTools(value => !value)}
            />
            <ChartToolButton
              label="Layouts"
              className={cn('h-7 w-7', showLayouts ? 'bg-primary/15 text-primary' : 'text-muted-foreground hover:text-foreground')}
              icon={<LayoutGrid className="h-3.5 w-3.5" />}
              aria-expanded={showLayouts}
              onClick={() => setShowLayouts(value => !value)}
            />
            <ChartToolButton
              label={replaying ? 'Return to live' : 'Bar Replay'}
              className={cn('h-7 w-7', replaying ? 'bg-warning/15 text-warning' : 'text-muted-foreground hover:text-foreground')}
              icon={replaying ? <Radio className="h-3.5 w-3.5" /> : <Rewind className="h-3.5 w-3.5" />}
              aria-pressed={replaying}
              disabled={!replaying && historyBars.length < 2}
              onClick={() => {
                setReplayIndex(replaying ? null : Math.max(0, historyBars.length - 30));
                setReplayPlaying(false); fittedScope.current = '';
              }}
            />
          </div>
        </div>
      </div>

      <section id="chart-workspace-controls" hidden={!showWorkspaceTools} aria-label="Workspace controls">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2 border-b border-border bg-card/95 px-3 py-2 text-xs">
          <label className="flex items-center gap-1.5 text-muted-foreground">
            <span>Layout</span>
            <select
              className="h-7 rounded-md border border-border bg-muted/40 px-2 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              aria-label="Price pane layout"
              value={multiPane ? 'multi' : 'single'}
              onChange={event => {
                const pricePaneLayout = event.target.value === 'multi' ? 'multi' : 'single';
                setWorkspace(previous => ({ ...previous, pricePaneLayout }));
                setPaneMessage('');
              }}
            >
              <option value="single">Single chart</option><option value="multi">Multiple charts</option>
            </select>
          </label>
          {multiPane && <form className="flex items-center gap-1.5" onSubmit={addPricePane}>
            <input className="h-7 w-24 rounded-md border border-border bg-background px-2 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary" aria-label="Pane symbol" placeholder="Symbol"
              value={paneInput} onChange={event => { setPaneInput(event.target.value); setPaneMessage(''); }} />
            <Button type="submit" variant="outline" size="sm" className="h-7 px-2 text-xs" disabled={replaying || paneSymbols.length >= MAX_COMPANION_PANES}>Add pane</Button>
            <span className="text-[11px] text-muted-foreground">{1 + paneSymbols.length}/4</span>
          </form>}
          {paneMessage && <span role="status" className="text-xs text-warning">{paneMessage}</span>}
          {multiPane && replaying && <span className="text-[11px] text-muted-foreground">Companion charts hidden during replay.</span>}
          <span className="h-4 w-px bg-border" aria-hidden="true" />
          <form className="flex items-center gap-1.5" onSubmit={event => {
            event.preventDefault(); const next = normalizeChartSymbol(compareInput);
            if (next && chartInstrumentKey(next) !== instrument) setCompareSymbol(next);
          }}>
            <input className="h-7 w-24 rounded-md border border-border bg-background px-2 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary" aria-label="Compare symbol" placeholder="Compare…" value={compareInput}
              onChange={event => setCompareInput(event.target.value)} />
            <Button type="submit" variant="outline" size="sm" className="h-7 px-2 text-xs" disabled={replaying}>Compare</Button>
            {compareSymbol && <Button variant="ghost" size="sm" className="h-7 px-2 text-xs text-muted-foreground hover:text-destructive" onClick={() => { setCompareSymbol(''); setCompareInput(''); }}>Remove {formatStockSymbol(compareSymbol)}</Button>}
          </form>
          {compareSymbol && <Button size="sm" variant={comparePane ? 'secondary' : 'ghost'} className="h-7 px-2 text-xs" aria-pressed={comparePane} onClick={() => setComparePane(value => !value)}>{comparePane ? 'Use overlay' : 'Separate chart'}</Button>}
          <span className="h-4 w-px bg-border" aria-hidden="true" />
          <div className="flex flex-wrap items-center gap-1">
            <Button size="sm" variant={strategyOverlay ? 'secondary' : 'ghost'} className="h-7 px-2 text-xs" aria-pressed={strategyOverlay} onClick={() => setStrategyOverlay(value => !value)}>ORB levels</Button>
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" disabled={replaying || !chartData.length} onClick={() => openPaperRisk()}>Paper R:R</Button>
            <Button size="sm" variant={tradeOverlay ? 'secondary' : 'ghost'} className="h-7 px-2 text-xs" aria-pressed={tradeOverlay} disabled={replaying} onClick={() => setTradeOverlay(value => !value)}>Paper trades</Button>
          </div>
          {compareHistory.isError && <span role="status" className="text-xs text-warning">Comparison unavailable</span>}
          <span className="h-4 w-px bg-border" aria-hidden="true" />
          <select
            aria-label="Chart theme"
            className="h-7 rounded-md border border-border bg-muted/40 px-2 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
            value={workspace.theme}
            onChange={event => setWorkspace(previous => ({ ...previous, theme: event.target.value as typeof workspace.theme }))}
          >
            <option value="inherit">Follow terminal</option><option value="dark">Dark chart</option><option value="light">Light chart</option>
          </select>
          <div role="group" aria-label="Price scale controls" className="ml-auto flex flex-wrap items-center gap-1.5">
            <label className="flex items-center gap-1.5 text-muted-foreground">
              <span>Scale</span>
              <select
                className="h-7 rounded-md border border-border bg-muted/40 px-2 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                value={workspace.priceScale ?? 'linear'}
                onChange={event => {
                  const priceScale = event.target.value === 'logarithmic' ? 'logarithmic' : 'linear';
                  setWorkspace(previous => ({ ...previous, priceScale }));
                }}
              >
                <option value="linear">Linear</option>
                <option value="logarithmic">Logarithmic</option>
              </select>
            </label>
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => chartRef.current?.priceScale('right').applyOptions({ autoScale: true })}>
              Reset scale
            </Button>
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" aria-keyshortcuts="0" onClick={fitChart}>Fit chart</Button>
          </div>
        </div>
      </section>
      {replaying && (
        <section className="flex flex-wrap items-center gap-2 border-b border-border bg-muted/20 px-3 py-2 text-xs" aria-label="Replay controls">
          <Button size="sm" className="h-7 px-3 text-xs" onClick={() => setReplayPlaying(value => !value)}>{replayPlaying ? 'Pause' : 'Play'}</Button>
          <Button size="sm" variant="outline" className="h-7 px-2.5 text-xs" onClick={() => setReplayIndex(value => Math.min(historyBars.length - 1, (value ?? 0) + 1))}>Step</Button>
          <select
            aria-label="Replay speed"
            value={replaySpeed}
            onChange={event => setReplaySpeed(Number(event.target.value))}
            className="h-7 rounded-md border border-border bg-muted/40 px-2 font-mono text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
          >
            <option value={1}>1×</option><option value={2}>2×</option><option value={4}>4×</option>
          </select>
          <input
            aria-label="Replay bar"
            type="range"
            min={0}
            max={historyBars.length - 1}
            value={replayIndex ?? 0}
            className="h-1.5 w-44 min-w-[120px] cursor-pointer accent-primary"
            onChange={event => { setReplayPlaying(false); setReplayIndex(Number(event.target.value)); fittedScope.current = ''; }}
          />
          <Button size="sm" variant="outline" className="h-7 px-2.5 text-xs" onClick={() => {
            setReplayPlaying(false); setReplayIndex(null); fittedScope.current = '';
          }}>Return to live</Button>
          <span role="status" className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-warning/15 px-2.5 py-0.5 text-[11px] font-medium text-warning">
            <span className="h-1.5 w-1.5 rounded-full bg-warning" aria-hidden="true" />
            Live updates & alerts paused
          </span>
        </section>
      )}
      {workspaceSaveFailed && <div className="flex flex-wrap items-center gap-2 border-b bg-card px-3 py-2 text-sm">
        <p role="status" className="text-warning">Workspace changes are available for this session. Browser storage is unavailable.</p>
        <Button size="sm" variant="outline" onClick={persistWorkspace}>Retry workspace storage</Button>
      </div>}
      {showLayouts && (
        <section className="flex flex-wrap items-center gap-2 border-b border-border bg-card/95 px-3 py-2 text-xs" aria-label="Named chart layouts">
          <div className="flex items-center gap-1.5">
            <input
              className="h-7 w-40 rounded-md border border-border bg-background px-2 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              aria-label="Layout name"
              placeholder="Layout name…"
              value={layoutName}
              onChange={event => setLayoutName(event.target.value)}
            />
            <Button size="sm" className="h-7 px-2.5 text-xs" disabled={!layoutName.trim()} onClick={saveLayout}>Save layout</Button>
          </div>
          <span className="h-4 w-px bg-border" aria-hidden="true" />
          <div className="flex flex-wrap items-center gap-1.5">
            <select
              aria-label="Saved layout"
              value={selectedLayout}
              className="h-7 rounded-md border border-border bg-muted/40 px-2 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              onChange={event => {
                const item = layouts.find(row => row.id === event.target.value);
                setSelectedLayout(event.target.value); setLayoutName(item?.name ?? '');
              }}
            >
              <option value="">Choose layout…</option>
              {layouts.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
            <Button size="sm" variant="outline" className="h-7 px-2.5 text-xs" disabled={!selected} onClick={loadLayout}>Load</Button>
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" disabled={!selected || !layoutName.trim()} onClick={() => setLayouts(previous => previous.map(item => item.id === selectedLayout ? { ...item, name: layoutName.trim().slice(0, 60) } : item))}>Rename</Button>
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" disabled={!selected} onClick={() => {
              if (!selected) return;
              const copy = { ...selected, id: crypto.randomUUID(), name: `${selected.name} copy` };
              setLayouts(previous => [...previous, copy]); setSelectedLayout(copy.id); setLayoutName(copy.name);
            }}>Duplicate</Button>
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs text-muted-foreground hover:text-destructive" disabled={!selected} onClick={() => { setLayouts(previous => previous.filter(item => item.id !== selectedLayout)); setSelectedLayout(''); }}>Delete</Button>
          </div>
          {layoutSaveFailed ? (
            <div className="ml-auto flex items-center gap-2">
              <span role="status" className="text-warning">Session only — storage unavailable</span>
              <Button size="sm" variant="outline" className="h-7 px-2 text-xs" onClick={retryLayoutSave}>Retry</Button>
            </div>
          ) : layoutFeedback && <span role="status" className="ml-auto text-[11px] text-muted-foreground">{layoutFeedback}</span>}
        </section>
      )}
      {showIndicators && (
        <section className="space-y-2 border-b border-border bg-card/95 px-3 py-2" aria-label="Indicator settings">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5">
              <select
                aria-label="Indicator kind"
                className="h-7 rounded-md border border-border bg-muted/40 px-2.5 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                value={addKind}
                onChange={event => setAddKind(event.target.value as IndicatorKind)}
              >
                {INDICATOR_KINDS.map(kind => <option key={kind} value={kind}>{indicatorName(kind)}</option>)}
              </select>
              <Button
                size="sm"
                className="h-7 gap-1 px-2.5 text-xs"
                onClick={() => setWorkspace(previous => ({ ...previous, indicators: [...previous.indicators, { id: crypto.randomUUID(), kind: addKind, period: indicatorPeriod(addKind), color: studyColors[addKind], visible: true }] }))}
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Add
              </Button>
            </div>
            <span className="h-4 w-px bg-border" aria-hidden="true" />
            <select
              aria-label="Strategy overlay preset"
              value=""
              className="h-7 rounded-md border border-border bg-muted/40 px-2.5 text-xs text-muted-foreground focus:text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              onChange={event => {
                const preset = STRATEGY_PRESETS.find(p => p.id === event.target.value);
                if (!preset) return;
                setWorkspace(previous => ({
                  ...previous,
                  indicators: preset.items.map(item => ({
                    id: crypto.randomUUID(),
                    kind: item.kind,
                    period: item.period ?? indicatorPeriod(item.kind),
                    color: studyColors[item.kind],
                    visible: true,
                  })),
                }));
                if (preset.orbOverlay) setStrategyOverlay(true);
                setFeedback(`Applied ${preset.label} preset.`);
              }}
            >
              <option value="" disabled>Presets…</option>
              {STRATEGY_PRESETS.map(preset => (
                <option key={preset.id} value={preset.id}>{preset.label}</option>
              ))}
            </select>
            {workspace.indicators.length > 0 && (
              <div className="ml-auto flex items-center gap-2">
                <span className="text-[11px] text-muted-foreground">
                  {workspace.indicators.filter(i => i.visible).length}/{workspace.indicators.length} active
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-7 px-2 text-xs text-muted-foreground hover:text-destructive"
                  onClick={() => setWorkspace(previous => ({ ...previous, indicators: [] }))}
                >
                  Clear all
                </Button>
              </div>
            )}
          </div>
          {workspace.indicators.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {workspace.indicators.map((item, index) => (
                <div
                  key={item.id}
                  className={cn(
                    'flex items-center gap-1.5 rounded-full border border-border/70 bg-muted/30 py-0.5 pl-1.5 pr-1 text-xs transition-colors hover:border-border hover:bg-muted/50',
                    !item.visible && 'opacity-55',
                  )}
                >
                  <label
                    title={`Change ${indicatorName(item.kind)} color`}
                    className="relative flex h-3.5 w-3.5 shrink-0 cursor-pointer items-center justify-center rounded-full ring-1 ring-white/20"
                    style={{ backgroundColor: item.color }}
                  >
                    <input
                      type="color"
                      className="sr-only"
                      value={item.color}
                      aria-label={`${item.kind} color`}
                      onChange={event => patchIndicator(item.id, { color: event.target.value })}
                    />
                  </label>
                  <button
                    type="button"
                    aria-pressed={item.visible}
                    title={item.visible ? `Hide ${indicatorName(item.kind)}` : `Show ${indicatorName(item.kind)}`}
                    onClick={() => patchIndicator(item.id, { visible: !item.visible })}
                    className={cn(
                      'cursor-pointer whitespace-nowrap font-medium text-foreground focus-visible:outline focus-visible:outline-primary',
                      !item.visible && 'line-through text-muted-foreground',
                    )}
                  >
                    {indicatorName(item.kind)}
                  </button>
                  {configurableIndicators.has(item.kind) && (
                    <input
                      className="h-5 w-11 rounded bg-background/70 px-1 text-center font-mono text-[11px] tabular-nums text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                      type="number"
                      min={2}
                      max={250}
                      aria-label={`${item.kind} period`}
                      defaultValue={item.period}
                      onBlur={event => {
                        const period = Math.min(250, Math.max(2, Math.round(Number(event.target.value) || item.period)));
                        event.target.value = String(period);
                        patchIndicator(item.id, { period });
                      }}
                    />
                  )}
                  {item.visible && item.kind === 'VWAP' && !RESOLUTIONS[timeframe].minutes && (
                    <span className="rounded bg-warning/15 px-1 text-[10px] text-warning">Intraday</span>
                  )}
                  {item.visible && item.kind === 'Volume Profile' && (
                    <span className="rounded bg-muted px-1 text-[10px] text-muted-foreground">Visible</span>
                  )}
                  <span className="flex items-center gap-0.5 border-l border-border/60 pl-1 text-[11px] text-muted-foreground">
                    <button
                      type="button"
                      aria-label={`Move ${item.kind} earlier`}
                      disabled={!index}
                      onClick={() => moveIndicator(index, -1)}
                      className="rounded px-0.5 hover:bg-muted hover:text-foreground disabled:opacity-30"
                    >
                      ↑
                    </button>
                    <button
                      type="button"
                      aria-label={`Move ${item.kind} later`}
                      disabled={index === workspace.indicators.length - 1}
                      onClick={() => moveIndicator(index, 1)}
                      className="rounded px-0.5 hover:bg-muted hover:text-foreground disabled:opacity-30"
                    >
                      ↓
                    </button>
                    <button
                      type="button"
                      aria-label={`Remove ${item.kind}`}
                      onClick={() => setWorkspace(previous => ({ ...previous, indicators: previous.indicators.filter(row => row.id !== item.id) }))}
                      className="rounded px-1 text-xs leading-none hover:bg-destructive/15 hover:text-destructive"
                    >
                      ×
                    </button>
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
      {!replaying && chartData.length > 0 && (paperRiskEditor?.scope === scope || linkedPositionRequest) && (
        <PaperRiskPanel key={paperRiskEditor?.drawingId ?? linkedPositionRequest ?? scope} positions={paperPositions}
          drawing={editedPaperDrawing} initialPositionId={linkedPositionRequest ?? undefined}
          onClose={closePaperRisk} onSave={savePaperRisk} />
      )}
      {showAlerts && (
        <section className="space-y-2 border-b border-border bg-card/95 px-3 py-2 text-xs" aria-label="Chart alerts">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-2">
              <Bell className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
              <strong className="text-xs font-semibold tracking-tight text-foreground">
                Alerts for {formatStockSymbol(symbol)}
              </strong>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Button size="sm" variant={monitorAlerts ? 'secondary' : 'ghost'} className="h-7 px-2 text-xs" aria-pressed={monitorAlerts} disabled={replaying} onClick={() => setMonitorAlerts(value => !value)}>
                {monitorAlerts ? 'Stop monitoring' : 'Monitor while open'}
              </Button>
              <Button size="sm" variant={showAlertAudit ? 'secondary' : 'ghost'} className="h-7 px-2 text-xs" aria-pressed={showAlertAudit} onClick={() => setShowAlertAudit(value => !value)}>
                History
              </Button>
              <Button size="sm" variant="outline" className="h-7 px-2.5 text-xs" disabled={replaying || alertsNeedKey || checkAlerts.isPending} onClick={() => checkAlerts.mutate()}>
                Check now
              </Button>
              <Button size="sm" className="h-7 gap-1 px-2.5 text-xs" disabled={replaying || saveAlert.isPending} onClick={() => openPriceAlert(quote?.price ?? chartData.at(-1)?.close ?? 0)}>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                New alert
              </Button>
            </div>
            <span className="ml-auto text-[11px] text-muted-foreground">
              {alertQuery.isPending ? 'Loading…' : !alertQuery.isError && !activeAlerts.length ? 'No alerts saved' : `${activeAlerts.length} saved`}
            </span>
          </div>
          {alertDraft && (
            <form
              className="flex flex-wrap items-center gap-2 rounded-lg border border-border/80 bg-muted/25 p-2.5"
              onSubmit={event => { event.preventDefault(); if (!replaying && !alertsNeedKey && !saveAlert.isPending) saveAlert.mutate(alertDraft); }}
            >
              <span className="rounded bg-background/70 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-foreground">
                {formatStockSymbol(alertDraft.symbol)}
              </span>
              <select
                aria-label="Alert condition"
                value={alertDraft.direction}
                onChange={event => setAlertDraft({ ...alertDraft, direction: event.target.value, price: event.target.value.startsWith('rsi_') ? 70 : alertDraft.price })}
                className="h-7 rounded-md border border-border bg-background px-2 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              >
                <option value="above">At or above</option><option value="below">At or below</option>
                <option value="cross_above">Crosses above</option><option value="cross_below">Crosses below</option>
                <option value="enter_range">Enters range</option><option value="leave_range">Leaves range</option>
                <option value="rsi_above">Daily RSI crosses above</option><option value="rsi_below">Daily RSI crosses below</option>
                <option value="ma_cross_above">Daily SMA crosses above</option><option value="ma_cross_below">Daily SMA crosses below</option>
              </select>
              {!alertDraft.direction.startsWith('ma_') && (
                <input
                  className="h-7 w-24 rounded-md border border-border bg-background px-2 font-mono text-xs tabular-nums text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                  aria-label="Alert price"
                  type="number"
                  ref={alertPriceInputRef}
                  min={alertDraft.direction.startsWith('rsi_') ? '0.01' : '1'}
                  step={alertDraft.direction.startsWith('rsi_') ? '0.01' : '1'}
                  required
                  value={alertDraft.price || ''}
                  onChange={event => setAlertDraft({ ...alertDraft, price: Number(event.target.value) })}
                />
              )}
              {['enter_range', 'leave_range'].includes(alertDraft.direction) && (
                <label className="flex items-center gap-1.5 text-muted-foreground">
                  Upper
                  <input
                    className="h-7 w-24 rounded-md border border-border bg-background px-2 font-mono text-xs tabular-nums text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                    type="number"
                    min="1"
                    step="1"
                    required
                    value={alertDraft.upper ?? ''}
                    onChange={event => setAlertDraft({ ...alertDraft, upper: Number(event.target.value) })}
                  />
                </label>
              )}
              {/^(rsi|ma)_/.test(alertDraft.direction) && (
                <label className="flex items-center gap-1.5 text-muted-foreground">
                  Period
                  <input
                    className="h-7 w-16 rounded-md border border-border bg-background px-2 font-mono text-xs tabular-nums text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                    type="number"
                    min={2}
                    max={200}
                    required
                    value={alertDraft.period ?? 14}
                    onChange={event => setAlertDraft({ ...alertDraft, period: Number(event.target.value) })}
                  />
                </label>
              )}
              {alertDraft.direction.startsWith('ma_') && (
                <label className="flex items-center gap-1.5 text-muted-foreground">
                  Slow
                  <input
                    className="h-7 w-16 rounded-md border border-border bg-background px-2 font-mono text-xs tabular-nums text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                    type="number"
                    min={3}
                    max={250}
                    required
                    value={alertDraft.slow ?? 21}
                    onChange={event => setAlertDraft({ ...alertDraft, slow: Number(event.target.value) })}
                  />
                </label>
              )}
              <label className="flex items-center gap-1.5 text-muted-foreground">
                Expires
                <input
                  type="date"
                  value={alertDraft.expires ?? ''}
                  onChange={event => setAlertDraft({ ...alertDraft, expires: event.target.value })}
                  className="h-7 rounded-md border border-border bg-background px-2 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </label>
              <div className="flex flex-wrap items-center gap-3 px-1 text-muted-foreground">
                <label className="flex cursor-pointer items-center gap-1.5 hover:text-foreground">
                  <input type="checkbox" className="h-3.5 w-3.5 accent-primary" checked={alertDraft.sessionOnly ?? true} onChange={event => setAlertDraft({ ...alertDraft, sessionOnly: event.target.checked })} />
                  NSE session
                </label>
                <label className="flex cursor-pointer items-center gap-1.5 hover:text-foreground">
                  <input type="checkbox" className="h-3.5 w-3.5 accent-primary" checked={alertDraft.rearm ?? false} onChange={event => setAlertDraft({ ...alertDraft, rearm: event.target.checked })} />
                  Repeat
                </label>
                {typeof Notification !== 'undefined' && (
                  <label className="flex cursor-pointer items-center gap-1.5 hover:text-foreground">
                    <input type="checkbox" className="h-3.5 w-3.5 accent-primary" checked={alertDraft.browser ?? false} onChange={async event => {
                      if (!event.target.checked) { setAlertDraft({ ...alertDraft, browser: false }); return; }
                      const permission = await Notification.requestPermission().catch(() => 'denied');
                      if (permission === 'granted') setAlertDraft(previous => previous ? { ...previous, browser: true } : null);
                      else setFeedback('Browser notifications were not enabled');
                    }} />
                    Browser
                  </label>
                )}
                <label className="flex cursor-pointer items-center gap-1.5 hover:text-foreground">
                  <input type="checkbox" className="h-3.5 w-3.5 accent-primary" checked={alertDraft.telegram ?? true} onChange={event => setAlertDraft({ ...alertDraft, telegram: event.target.checked })} />
                  Telegram
                </label>
              </div>
              <div className="ml-auto flex items-center gap-1.5">
                <Button size="sm" variant="ghost" type="button" className="h-7 px-2 text-xs" onClick={() => setAlertDraft(null)}>Cancel</Button>
                <Button size="sm" type="submit" className="h-7 px-3 text-xs" disabled={saveAlert.isPending || replaying || alertsNeedKey}>
                  {saveAlert.isPending ? 'Saving…' : 'Save alert'}
                </Button>
              </div>
            </form>
          )}
          {alertsNeedKey && <AlertApiAccess<{ rules: AlertRule[] }> onConnect={rules => {
            saveAlert.reset();
            deleteAlert.reset();
            pauseAlert.reset();
            checkAlerts.reset();
            queryClient.setQueryData(['chart-alert-rules'], rules);
            void queryClient.resetQueries({ queryKey: ['chart-alert-audit'] });
          }} />}
          {feedback === ALERT_SAVED_MESSAGE && (
            <div ref={alertConfirmation} tabIndex={-1} role="group" aria-label={feedback}
              className="rounded-md bg-bullish/15 px-2 py-1 text-xs font-medium text-bullish">
              <span aria-hidden="true">{feedback}</span>
            </div>
          )}
          {!alertsNeedKey && alertError && (
            <p role="alert" className="text-xs text-warning">{saveAlert.isError ? 'Alert rejected. ' : ''}{alertErrorMessage(alertError)}</p>
          )}
          {activeAlerts.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {activeAlerts.map(rule => {
                const statusLabel = rule.paused ? 'Paused' : rule.expires && rule.expires < sessionDay ? 'Expired' : rule.rung ? 'Triggered' : 'Active';
                const dotColor = statusLabel === 'Active' ? 'bg-bullish' : statusLabel === 'Triggered' ? 'bg-warning' : 'bg-muted-foreground';
                return (
                  <div key={rule.id} className="flex items-center gap-1.5 rounded-full border border-border/70 bg-muted/30 py-0.5 pl-2.5 pr-1 text-xs">
                    <span className={cn('h-1.5 w-1.5 shrink-0 rounded-full', dotColor)} aria-hidden="true" />
                    <span className="font-mono font-medium text-foreground">{rule.type} {formatQuotePrice(rule.price)}</span>
                    <span className="text-[10px] text-muted-foreground">{statusLabel}</span>
                    <span className="flex items-center gap-0.5 border-l border-border/60 pl-1">
                      <button type="button" disabled={alertsNeedKey || pauseAlert.isPending}
                        onClick={() => pauseAlert.mutate(rule)}
                        className="rounded px-1.5 py-0.5 text-[11px] text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-40">
                        {rule.paused ? 'Resume' : 'Pause'}
                      </button>
                      <button aria-label="Delete alert" type="button" disabled={alertsNeedKey || deleteAlert.isPending}
                        onClick={() => deleteAlert.mutate(rule.id)}
                        className="rounded px-1 text-xs leading-none text-muted-foreground hover:bg-destructive/15 hover:text-destructive disabled:opacity-40">
                        ×
                      </button>
                    </span>
                  </div>
                );
              })}
            </div>
          )}
          {showAlertAudit && (
            <div className="max-h-32 w-full space-y-1 overflow-auto rounded-md border border-border/70 bg-muted/20 p-2 text-[11px]" aria-label="Alert audit history">
              {alertAudit.isError ? <p className="text-warning">History unavailable</p> : alertAudit.data?.events?.length
                ? alertAudit.data.events.slice(-20).reverse().map((item, index) => (
                  <p key={index} className="text-muted-foreground">
                    <span className="font-mono text-foreground">{formatStockSymbol(item.symbol)}</span> · {item.event} · {IST_CLOCK_SECONDS.format(new Date(item.time))} IST
                  </p>
                ))
                : <p className="text-muted-foreground">No audit events</p>}
            </div>
          )}
        </section>
      )}
      </div>

      <div className={cn('chart-body', showWatchlist && !compact && 'chart-body-docked')}>
        <dialog ref={watchlistDialog} aria-labelledby="chart-watchlist-title" className="chart-watchlist"
          onCancel={event => { event.preventDefault(); setShowWatchlist(false); }}
          onClick={event => { if (event.target === event.currentTarget && compact) setShowWatchlist(false); }}>
        <div className="chart-watchlist-content" inert={!showWatchlist}>

          <div className="flex items-center justify-between border-b border-border px-3 py-2.5">
            <h2 id="chart-watchlist-title" className="text-sm font-semibold tracking-tight">Watchlist</h2>
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs text-muted-foreground hover:text-foreground" onClick={() => setShowWatchlist(false)}>
              Close
            </Button>
          </div>
          <nav className="grid grid-cols-5 border-b border-border bg-muted/20" aria-label="Chart context">
            {([
              ['watchlist', 'List'],
              ['paper', 'Paper'],
              ['details', 'Details'],
              ['fundamentals', 'Stats'],
              ['news', 'News'],
            ] as const).map(([tab, label]) => (
              <button
                key={tab}
                type="button"
                onClick={() => setContextTab(tab)}
                aria-pressed={contextTab === tab}
                className={cn(
                  'whitespace-nowrap border-b-2 px-1 py-2 text-[11px] font-medium transition-colors focus-visible:outline focus-visible:outline-primary',
                  contextTab === tab
                    ? 'border-primary bg-primary/10 text-primary'
                    : 'border-transparent text-muted-foreground hover:bg-muted/40 hover:text-foreground',
                )}
              >
                {label}
              </button>
            ))}
          </nav>
          {contextTab === 'paper' && (
            <div className="max-h-[65dvh] overflow-auto p-2.5 text-xs space-y-2">
              <div className="flex items-center justify-between gap-2 px-0.5">
                <span className="font-semibold text-foreground">
                  Open Positions ({openPaperPositions.length})
                </span>
                <a
                  href="/paper-trading/positions"
                  className="text-[11px] text-primary hover:underline"
                >
                  Manage
                </a>
              </div>
              {chartPaperTrial.isPending ? (
                <p className="py-4 text-center text-muted-foreground">Loading paper positions…</p>
              ) : chartPaperTrial.error instanceof ApiError && chartPaperTrial.error.status === 401 ? (
                <p className="py-4 text-center text-muted-foreground">
                  Connect API key in{' '}
                  <a href="/paper-trading/auto-trade" className="text-primary underline">Auto Trade</a>
                  {' '}to view positions.
                </p>
              ) : openPaperPositions.length === 0 ? (
                <p className="py-4 text-center text-muted-foreground">No open paper positions.</p>
              ) : (
                <ul className="divide-y divide-border/50 rounded-md border border-border overflow-hidden">
                  {openPaperPositions.map(pos => {
                    const liveQuote = contextQuotes.data?.[chartInstrumentKey(pos.symbol)];
                    const mark = liveQuote?.price ?? pos.current_price;
                    const pnl = Number.isFinite(mark) ? (mark - pos.entry_price) * pos.quantity : pos.unrealized_pnl;
                    const isSelected = chartInstrumentKey(pos.symbol) === currentKey;
                    return (
                      <li key={pos.id}>
                        <button
                          type="button"
                          onClick={() => {
                            handleSymbolChange(pos.symbol);
                            if (compact) setShowWatchlist(false);
                          }}
                          className={cn(
                            'w-full text-left px-2.5 py-2 transition-colors hover:bg-muted/40 space-y-1',
                            isSelected && 'bg-primary/10',
                          )}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-foreground">
                              {formatStockSymbol(pos.symbol)}
                              <span className="ml-1.5 font-normal text-[10px] text-muted-foreground">{pos.quantity} qty</span>
                            </span>
                            <span className={cn('font-mono font-semibold tabular-nums', pnl >= 0 ? 'text-bullish' : 'text-bearish')}>
                              {pnl >= 0 ? '+' : '-'}₹{Math.abs(pnl).toFixed(2)}
                            </span>
                          </div>
                          <div className="flex items-center justify-between gap-2 font-mono text-[10px] tabular-nums text-muted-foreground">
                            <span>E ₹{pos.entry_price.toFixed(2)} → ₹{Number.isFinite(mark) ? mark.toFixed(2) : '—'}</span>
                            <span>
                              <span className="text-bearish/90">SL {pos.stop_loss.toFixed(0)}</span>
                              {' · '}
                              <span className="text-bullish/90">T {pos.target.toFixed(0)}</span>
                            </span>
                          </div>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          )}
          {contextTab !== 'watchlist' && contextTab !== 'paper' && <div className="max-h-[calc(100dvh-160px)] space-y-3 overflow-auto p-3 text-xs">
            {contextTab === 'news' ? news.isPending ? <p className="text-muted-foreground">Loading news…</p> : news.data?.news?.length ? news.data.news.map((item, index) => (
              <p key={index} className="border-b border-border/40 pb-2 leading-snug last:border-b-0">{item.title}</p>
            )) : <p className="text-muted-foreground">No news available</p>
              : details.isPending ? <p className="text-muted-foreground">Loading details…</p> : details.data ? <>
                <div className="space-y-1">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-semibold text-sm text-foreground leading-tight">{details.data.name ?? formatStockSymbol(symbol)}</p>
                      <p className="text-[11px] text-muted-foreground mt-0.5">{formatStockSymbol(symbol)} · {details.data.sector ?? 'Sector unavailable'}</p>
                    </div>
                  </div>
                  {!replaying && quote && (
                    <div className="flex items-baseline gap-2 pt-1 font-mono tabular-nums">
                      <span className="text-xl font-bold text-foreground">{formatQuotePrice(quote.price)}</span>
                      {quote.changePercent != null && (
                        <span className={cn(
                          'rounded px-1.5 py-0.5 text-[11px] font-semibold',
                          quote.changePercent >= 0 ? 'bg-bullish/15 text-bullish' : 'bg-bearish/15 text-bearish',
                        )}>
                          {quote.changePercent >= 0 ? '+' : ''}{quote.changePercent.toFixed(2)}%
                        </span>
                      )}
                    </div>
                  )}
                </div>

                {contextTab === 'details' && !replaying && (
                  <div className="space-y-3 pt-1">
                    {/* Day range visual bar */}
                    {quote?.dayLow != null && quote?.dayHigh != null && quote.dayHigh > quote.dayLow && (
                      <div className="space-y-1.5 rounded-lg border border-border/60 bg-muted/20 p-2.5">
                        <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                          <span>Day range</span>
                          <span className="font-mono">{formatQuotePrice(quote.dayHigh - quote.dayLow)}</span>
                        </div>
                        <div className="relative h-1.5 w-full rounded-full bg-muted">
                          <div
                            className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-card bg-primary shadow"
                            style={{
                              left: `${Math.min(100, Math.max(0, ((quote.price - quote.dayLow) / (quote.dayHigh - quote.dayLow)) * 100))}%`,
                            }}
                          />
                        </div>
                        <div className="flex items-center justify-between font-mono text-[11px] tabular-nums">
                          <span className="text-bearish/90">{formatQuotePrice(quote.dayLow)}</span>
                          <span className="text-bullish/90">{formatQuotePrice(quote.dayHigh)}</span>
                        </div>
                      </div>
                    )}

                    {/* Compact OHLC & Volume grid */}
                    <div className="grid grid-cols-2 gap-1.5">
                      <div className="rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                        <span className="block text-[10px] text-muted-foreground">Open</span>
                        <span className="font-mono font-semibold tabular-nums">{formatQuotePrice(quote?.open)}</span>
                      </div>
                      <div className="rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                        <span className="block text-[10px] text-muted-foreground">Prev close</span>
                        <span className="font-mono font-semibold tabular-nums">{formatQuotePrice(quote?.previousClose)}</span>
                      </div>
                      <div className="rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                        <span className="block text-[10px] text-muted-foreground">Day high</span>
                        <span className="font-mono font-semibold tabular-nums text-bullish/90">{formatQuotePrice(quote?.dayHigh)}</span>
                      </div>
                      <div className="rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                        <span className="block text-[10px] text-muted-foreground">Day low</span>
                        <span className="font-mono font-semibold tabular-nums text-bearish/90">{formatQuotePrice(quote?.dayLow)}</span>
                      </div>
                      <div className="rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                        <span className="block text-[10px] text-muted-foreground">Volume</span>
                        <span className="font-mono font-semibold tabular-nums">{quote?.volume != null ? quote.volume.toLocaleString('en-IN') : '—'}</span>
                      </div>
                      <div className="rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                        <span className="block text-[10px] text-muted-foreground">Change</span>
                        <span className={cn('font-mono font-semibold tabular-nums', (quote?.change ?? 0) >= 0 ? 'text-bullish' : 'text-bearish')}>
                          {quote?.change != null ? `${quote.change >= 0 ? '+' : ''}₹${Math.abs(quote.change).toFixed(2)}` : '—'}
                        </span>
                      </div>
                    </div>

                    {/* Key valuation snapshot */}
                    {(details.data.marketCap != null || details.data.pe != null || details.data.roe != null) && (
                      <div className="space-y-1.5 pt-1 border-t border-border/50">
                        <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">Key stats</p>
                        <div className="grid grid-cols-3 gap-1.5">
                          <div className="rounded-md bg-muted/30 px-2 py-1.5">
                            <span className="block text-[10px] text-muted-foreground">P/E</span>
                            <span className="font-mono font-semibold tabular-nums">{details.data.pe != null ? Number(details.data.pe).toFixed(2) : '—'}</span>
                          </div>
                          <div className="rounded-md bg-muted/30 px-2 py-1.5">
                            <span className="block text-[10px] text-muted-foreground">ROE</span>
                            <span className="font-mono font-semibold tabular-nums">{details.data.roe != null ? `${Number(details.data.roe).toFixed(1)}%` : '—'}</span>
                          </div>
                          <div className="rounded-md bg-muted/30 px-2 py-1.5">
                            <span className="block text-[10px] text-muted-foreground">Alerts</span>
                            <span className="font-mono font-semibold tabular-nums">{activeAlerts.length}</span>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {contextTab === 'fundamentals' && (
                  <div className="grid grid-cols-2 gap-1.5 pt-1">
                    <div className="col-span-2 rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                      <span className="block text-[10px] text-muted-foreground">Market cap</span>
                      <span className="font-mono font-semibold tabular-nums">{formatQuotePrice(details.data.marketCap)}</span>
                    </div>
                    <div className="rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                      <span className="block text-[10px] text-muted-foreground">P/E ratio</span>
                      <span className="font-mono font-semibold tabular-nums">{details.data.pe != null ? Number(details.data.pe).toFixed(2) : '—'}</span>
                    </div>
                    <div className="rounded-md border border-border/50 bg-muted/30 px-2.5 py-2">
                      <span className="block text-[10px] text-muted-foreground">ROE</span>
                      <span className="font-mono font-semibold tabular-nums">{details.data.roe != null ? `${Number(details.data.roe).toFixed(1)}%` : '—'}</span>
                    </div>
                  </div>
                )}
              </> : <p className="text-muted-foreground">Details unavailable</p>}
          </div>}
          {contextTab === 'watchlist' && <div>
            <div className="space-y-1.5 p-2.5">
              <select
                aria-label="Watchlist group"
                value={contextGroup}
                onChange={event => setContextGroup(event.target.value)}
                className="h-8 w-full rounded-md border border-border bg-muted/40 px-2.5 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
              >
                <option value="my">My Watchlist</option><option value="quick">Quick list</option>
                <option value="intraday">Intraday</option><option value="portfolio">Portfolio</option>
                {workspace.groups.map(group => <option key={group.id} value={group.id}>{group.name}</option>)}
              </select>
              <form className="flex items-center gap-1.5" onSubmit={event => {
                event.preventDefault();
                if (!groupName.trim()) return;
                const group = { id: crypto.randomUUID(), name: groupName.trim().slice(0, 40), symbols: [symbol] };
                setWorkspace(previous => ({ ...previous, groups: [...previous.groups, group] }));
                setContextGroup(group.id);
                setGroupName('');
              }}>
                <input
                  aria-label="New group name"
                  placeholder="New group…"
                  className="h-7 min-w-0 flex-1 rounded-md border border-border bg-background px-2 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                  value={groupName}
                  onChange={event => setGroupName(event.target.value)}
                />
                <Button type="submit" size="sm" variant="outline" className="h-7 shrink-0 px-2.5 text-xs">
                  Create
                </Button>
              </form>
              {contextGroup === 'my' && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-7 w-full text-xs"
                  disabled={addWatch.isPending || removeWatch.isPending}
                  onClick={() => {
                    if (inMyWatchlist) {
                      const existing = watchlistQuery.data?.watchlist?.find(item => chartInstrumentKey(item.symbol) === currentKey);
                      removeWatch.mutate(existing?.symbol ?? symbol);
                    } else {
                      addWatch.mutate({
                        symbol,
                        name: details.data?.name ?? formatStockSymbol(symbol),
                        exchange: history.data?.exchange ?? 'NSE',
                      });
                    }
                  }}
                >
                  {inMyWatchlist ? `✓ ${formatStockSymbol(symbol)} in My Watchlist` : `+ Add ${formatStockSymbol(symbol)} to My Watchlist`}
                </Button>
              )}
              {customGroup && (
                <Button type="button" size="sm" variant="outline" className="h-7 w-full text-xs"
                  onClick={() => toggleCustomGroup(customGroup.id)}>
                  {customGroup.symbols.some(item => chartInstrumentKey(item) === currentKey)
                    ? `✓ ${formatStockSymbol(symbol)} in ${customGroup.name}`
                    : `+ Add ${formatStockSymbol(symbol)}`}
                </Button>
              )}
            </div>
            {contextGroup === 'my' && !watchRows.length && <p className="p-3 text-xs text-muted-foreground">{watchlistQuery.isPending ? 'Loading watchlist…' : watchlistQuery.error instanceof ApiError && watchlistQuery.error.status === 401 ? 'Sign in to load My Watchlist, or choose Quick list.' : watchlistQuery.isError ? 'Watchlist unavailable' : 'Watchlist is empty'}</p>}
            {watchRows.length > 0 && (
              <ChartWatchlistTable rows={watchRows} quotes={contextQuotes.data} quoteFailed={contextQuotes.isError} now={clock}
                schedule={exchangeSchedule.data} selectedSymbol={symbol}
                canAlert={!replaying && !saveAlert.isPending} removeDisabled={removeWatch.isPending}
                onSelect={ticker => { handleSymbolChange(ticker); if (compact) setShowWatchlist(false); }} onDetails={ticker => { handleSymbolChange(ticker); setContextTab('details'); }}
                onAlert={(ticker, price) => { if (compact) setShowWatchlist(false); openPriceAlert(price, ticker); }}
                onRemove={contextGroup === 'my' ? ticker => removeWatch.mutate(ticker) : customGroup
                  ? ticker => setWorkspace(previous => ({ ...previous, groups: previous.groups.map(group => group.id === customGroup.id
                    ? { ...group, symbols: group.symbols.filter(item => item !== ticker) } : group) })) : undefined} />
            )}
          </div>}
        </div>
        </dialog>

        <div className="chart-draw">
        {compact && <Button size="sm" variant="outline" aria-expanded={drawSheetOpen} onClick={() => setDrawSheetOpen(true)}>
          Draw
        </Button>}
        <dialog ref={drawingDialog} aria-label="Drawing tools" className="chart-draw-tools"
          onCancel={event => { event.preventDefault(); setDrawSheetOpen(false); }}
          onClick={event => { if (event.target === event.currentTarget && compact) setDrawSheetOpen(false); }}>
          <div className="chart-draw-inner">
          {compact && <Button size="sm" variant="ghost" onClick={() => setDrawSheetOpen(false)}>Close tools</Button>}
          <div className="flex flex-col items-start">
            {([['horizontal', 'Horizontal line', Minus], ['trend', 'Trend line', MoveUpRight], ['alert', 'Place alert', Bell]] as const).map(([tool, label, Icon]) =>
              <ChartToolButton key={tool} label={label} icon={<Icon />} side="right" disabled={(replaying || saveAlert.isPending) && tool === 'alert'}
                aria-pressed={activeTool === tool} onClick={event => {
                  setDraft([]); setKeyboardPoint(null); setActiveTool(activeTool === tool ? null : tool);
                  setDrawSheetOpen(false);
                  if (activeTool !== tool) {
                    if (compact) focusDrawingPlot.current = true;
                    else if (event.detail === 0) containerRef.current?.focus({ preventScroll: true });
                  }
                }} />
            )}
          </div>
          <div className="flex flex-col items-start border-t pt-1">
            <ChartToolButton label="Alerts" icon={<List />} side="right" aria-expanded={showAlerts} onClick={() => { setShowAlerts(value => !value); setDrawSheetOpen(false); }} />
            <ChartToolButton label="Live price line" icon={<Activity />} side="right" aria-pressed={workspace.priceLine}
              onClick={() => setWorkspace(previous => ({ ...previous, priceLine: !previous.priceLine }))} />
            <ChartToolButton label="Snap to OHLC" icon={<Magnet />} side="right" aria-pressed={magnet} onClick={() => setMagnet(value => !value)} />
          </div>
          <select aria-label="Advanced drawing tool" className="border rounded bg-card w-full" value={activeTool && !['horizontal', 'trend', 'alert'].includes(activeTool) ? activeTool : ''}
            onChange={event => { setDraft([]); setKeyboardPoint(null); setActiveTool(event.target.value ? event.target.value as DrawKind : null); if (event.target.value !== 'text') setDrawSheetOpen(false); }}>
            <option value="">More tools</option>
            <option value="channel">Channel</option><option value="rectangle">Rectangle</option><option value="ellipse">Ellipse</option>
            <option value="fibonacci">Fibonacci</option><option value="vertical">Vertical line</option>
            <option value="text">Text annotation</option><option value="measure">Measure</option>
          </select>
          {activeTool === 'text' && <input aria-label="Annotation text" maxLength={120} className="border rounded w-full" value={annotation} onChange={event => setAnnotation(event.target.value)} />}
          {activeTool && <Button size="sm" variant="ghost" className="w-full" onClick={() => containerRef.current?.focus({ preventScroll: true })}>Focus chart</Button>}
          {(drawings.length > 0 || undo.length > 0 || redo.length > 0) && <details>
            <summary>Drawings</summary>
            <div className="chart-drawing-list bg-card border rounded p-2">
              <Button size="sm" disabled={!undo.length} onClick={() => {
                const previous = undo.at(-1); if (!previous) return;
                setRedo(items => [...items, workspace.drawings]); setUndo(items => items.slice(0, -1));
                setWorkspace(state => ({ ...state, drawings: previous }));
              }}>Undo</Button>
              <Button size="sm" disabled={!redo.length} onClick={() => {
                const next = redo.at(-1); if (!next) return;
                setUndo(items => [...items, workspace.drawings]); setRedo(items => items.slice(0, -1));
                setWorkspace(state => ({ ...state, drawings: next }));
              }}>Redo</Button>
              {drawings.map(drawing => <div key={drawing.id} className="flex gap-2">
                <button type="button" onClick={() => replaceDrawings(workspace.drawings.map(item => item.id === drawing.id ? { ...item, visible: !item.visible, updatedAt: new Date().toISOString() } : item))}>{drawing.visible ? 'Hide' : 'Show'} {drawing.kind}</button>
                <button type="button" onClick={() => replaceDrawings([...workspace.drawings, { ...drawing, id: crypto.randomUUID(), locked: false }])}>Copy</button>
                <button type="button" onClick={() => replaceDrawings(workspace.drawings.map(item => item.id === drawing.id ? { ...item, locked: !item.locked } : item))}>{drawing.locked ? 'Unlock' : 'Lock'}</button>
                {drawing.kind === 'measure' && <>
                  {drawing.paperPositionId && <span className="text-xs text-muted-foreground">{paperPositionById.has(drawing.paperPositionId)
                    ? 'Linked paper measurement' : 'Paper position no longer open'}</span>}
                  {!drawing.locked && !replaying && <button type="button" onClick={() => openPaperRisk(drawing.id)}>
                    {drawing.paperPositionId ? 'Edit paper measurement' : 'Link paper position'}
                  </button>}
                </>}
                {!drawing.locked && !drawing.paperPositionId && <details>
                  <summary>Edit</summary>
                  {drawing.points.map((point, index) => <label className="block" key={`${index}:${point.price}`}>Point {index + 1} price
                    <input className="w-24 bg-card border" type="number" step="0.01" defaultValue={point.price.toFixed(2)} onKeyDown={event => {
                      if (event.key === 'Enter') {
                        event.preventDefault();
                        event.currentTarget.closest('details')?.querySelector('summary')?.focus();
                      }
                    }} onBlur={event => {
                      const value = Number(event.target.value);
                      if (!Number.isFinite(value) || value <= 0) {
                        event.currentTarget.value = point.price.toFixed(2);
                        return;
                      }
                      if (value === Number(point.price.toFixed(2))) return;
                      replaceDrawings(workspace.drawings.map(item => item.id === drawing.id ? {
                        ...item, points: item.points.map((p, i) => i === index ? { ...p, price: value } : p), updatedAt: new Date().toISOString(),
                      } : item));
                    }} />
                  </label>)}
                </details>}
                {!drawing.locked && <input className="w-6" aria-label={`Edit ${drawing.kind} color`} type="color" value={drawing.color}
                  onChange={event => replaceDrawings(workspace.drawings.map(item => item.id === drawing.id ? { ...item, color: event.target.value, updatedAt: new Date().toISOString() } : item))} />}
                {drawing.kind === 'horizontal' && <button type="button" disabled={replaying || saveAlert.isPending}
                  onClick={() => openPriceAlert(drawing.points[0].price)}>Create alert at line</button>}
                <button type="button" disabled={drawing.locked} aria-label={`Delete ${drawing.kind} drawing`} onClick={() => replaceDrawings(workspace.drawings.filter(item => item.id !== drawing.id))}>×</button>
              </div>)}
              <button type="button" onClick={() => {
                if (window.confirm('Clear unlocked drawings for this symbol across all intervals?')) replaceDrawings(workspace.drawings.filter(item => item.locked || drawingSymbolKey(item.symbol) !== drawingKey));
              }}>Clear drawings</button>
            </div>
          </details>}
          </div>
        </dialog>
        </div>
        <div className="chart-plot">
          <div className="chart-legend" aria-label="Candle details">
            <span>{formatChartTime(inspectedCandle?.time ?? null)}</span>
            {inspectedCandle && <>
              <span>O {inspectedCandle.open.toFixed(2)}</span>
              <span>H {inspectedCandle.high.toFixed(2)}</span>
              <span>L {inspectedCandle.low.toFixed(2)}</span>
              <span>C {inspectedCandle.close.toFixed(2)}</span>
              <span>V {inspectedCandle.volume?.toLocaleString('en-IN') ?? '—'}</span>
            </>}
            {legendStudies.map(({ key, label, value }) => <span key={key}>{label} {value.toFixed(2)}</span>)}
          </div>
          <div className="chart-canvas">
        <div
          ref={containerRef}
          role="application"
          aria-label="Price chart"
          aria-describedby={activeTool ? drawingKeyboardHint : "chart-inspection-hint"}
          onBlur={event => {
            if (!(event.relatedTarget instanceof HTMLElement && event.relatedTarget.closest('[data-candle-navigation]'))) stopInspection();
          }}
          onPointerDown={event => {
            stopInspection();
            if (event.isPrimary && event.button === 0) drawingPointerStart.current = { x: event.clientX, y: event.clientY };
            else drawingPointerStart.current = null;
          }}
          onPointerCancel={() => { drawingPointerStart.current = null; }}
          onClick={editDrawingOnCanvas}
          tabIndex={0}
          onContextMenu={event => {
            event.preventDefault();
            const pointer = event.clientX || event.clientY ? { x: event.clientX, y: event.clientY } : undefined;
            openChartPriceMenu(event.currentTarget.getBoundingClientRect(), pointer);
          }}
          onKeyDown={event => {
            if (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10')) {
              event.preventDefault();
              openChartPriceMenu(event.currentTarget.getBoundingClientRect());
              return;
            }
            if (!activeTool && (event.key === 'ArrowLeft' || event.key === 'ArrowRight')) {
              event.preventDefault();
              const index = keyboardCandle ? inspectionIndex + (event.key === 'ArrowLeft' ? -1 : 1) : chartData.length - 1;
              inspectCandle(Math.max(0, Math.min(chartData.length - 1, index)));
              return;
            }
            if (!activeTool && event.key === 'Escape') stopInspection();
            handleDrawingKey(event);
          }}
          className="peer absolute inset-0 focus-visible:outline focus-visible:outline-primary"
        />
        <span className="sr-only" id="chart-inspection-hint">Use left and right arrow keys to inspect candles. Press Shift+F10 for price actions.</span>
        <span className="sr-only" aria-live="polite" aria-atomic="true">{keyboardCandle && `${formatChartTime(keyboardCandle.time)}, open ${keyboardCandle.open}, high ${keyboardCandle.high}, low ${keyboardCandle.low}, close ${keyboardCandle.close}, volume ${keyboardCandle.volume ?? 'unavailable'}${legendStudies.map(({ label, value }) => `, ${label} ${value.toFixed(2)}`).join('')}`}</span>
        {eventPanelOpen && <ChartEventsPanel markers={eventMarkers} selected={selectedEventMarker}
          loading={news.isPending || announcements.isPending}
          partialError={news.isError || announcements.isError}
          showMarkers={workspace.eventMarkers === true}
          onToggleMarkers={() => setWorkspace(previous => ({ ...previous, eventMarkers: !previous.eventMarkers }))}
          onSelect={id => setEventPanel({ scope, id })}
          onBack={() => setEventPanel({ scope, id: null })} onClose={closeEvents} />}
        {priceMenu && !replaying && <ChartPriceMenu position={priceMenu} onCreateAlert={openPriceAlert} onResetChart={resetChartPosition} onDismiss={dismissPriceMenu} onTab={tabFromPriceMenu} theme={chartTheme} />}

        <p className={activeTool ? 'absolute bottom-12 left-3 z-20 bg-card border p-1' : 'sr-only'} aria-live="polite" aria-atomic="true">
          {activeTool && (activeTool === 'trend' ? draft.length ? 'Select the second point' : 'Select the first point' : activeTool === 'alert' ? 'Select a price on the chart' : activeTool === 'measure' ? ['Select entry', 'Select target', 'Select stop'][draft.length] : `Select point ${draft.length + 1} of ${DRAWING_POINTS[activeTool]}`)}
        </p>
        {activeTool && <p id={drawingKeyboardHint} className="sr-only peer-focus-visible:not-sr-only peer-focus-visible:absolute peer-focus-visible:bottom-32 peer-focus-visible:left-3 peer-focus-visible:right-2 peer-focus-visible:z-20 peer-focus-visible:rounded peer-focus-visible:border peer-focus-visible:bg-card peer-focus-visible:p-1 peer-focus-visible:text-xs">
          Use left and right to choose a candle and up and down to adjust price. Press Enter to place a point or Escape to cancel.
        </p>}
        {activeTool && keyboardPoint && <span className="sr-only" role="status">
          {formatChartTime(keyboardPoint.time)}, {formatQuotePrice(keyboardPoint.price)}
        </span>}
        {selectedDrawing && <div className="absolute bottom-3 left-3 z-20 flex flex-wrap items-center gap-2 rounded border bg-card px-2 py-1 text-xs">
          <span role="status">{selectedDrawing.locked ? 'Drawing locked'
            : movingDrawingPoint !== undefined ? 'Choose a new position for this point'
            : 'Click a handle to move its point'}</span>
          {movingDrawingPoint !== undefined && <Button size="sm" variant="ghost" onClick={() => setMovingDrawingPoint(undefined)}>Cancel move</Button>}
          {selectedRisk && <span className="tabular-nums">Paper {selectedPaperPosition?.type} · Risk {formatQuotePrice(selectedRisk.risk)} · Reward {formatQuotePrice(selectedRisk.reward)} · Reward/risk {selectedRisk.rewardToRisk.toFixed(2)}:1</span>}
          {selectedDrawing.kind === 'measure' && !selectedDrawing.locked && !replaying &&
            <Button size="sm" variant="ghost" onClick={() => openPaperRisk(selectedDrawing.id)}>
              {selectedDrawing.paperPositionId ? 'Edit paper measurement' : 'Link paper position'}
            </Button>}
          <Button size="sm" variant="ghost" onClick={() => { setSelectedDrawingId(null); setMovingDrawingPoint(undefined); }}>Deselect drawing</Button>
        </div>}
        <p className={feedback && feedback !== ALERT_SAVED_MESSAGE ? 'absolute bottom-20 left-3 z-20 bg-card border p-1' : 'sr-only'}
          aria-live="polite" aria-atomic="true">{feedback === ALERT_SAVED_MESSAGE ? '' : feedback}</p>
        <div className="absolute top-2 left-2 z-10">
          {isLoading && <span className="text-xs text-muted-foreground" role="status">Loading candles…</span>}
          {!isLoading && !chartData.length && <Button size="sm" onClick={handleRefresh}>
            {history.isError ? 'History unavailable' : 'No candles for this interval'} · Retry
          </Button>}
        </div>
        </div>
        </div>
      </div>

      <footer className="chart-footer">
        <select aria-label="Visible range" value={range} onChange={event => applyRange(Number(event.target.value))}>
          <option value={0}>All bars</option><option value={30}>30 bars</option><option value={100}>100 bars</option><option value={250}>250 bars</option>
        </select>
        <Button size="sm" variant="ghost" onClick={fitChart}>Fit chart</Button>
        {RESOLUTIONS[resolution].minutes > 0 && chartData.length > 0 && (
          <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Indian session navigator">
            {INDIAN_SESSION_SEGMENTS.map(seg => (
              <Button
                key={seg.id}
                size="sm"
                variant="ghost"
                title={seg.title}
                onClick={() => {
                  const next = indianSessionRange(chartData, seg.id as IndianSessionSegmentId);
                  if (next) chartRef.current?.timeScale().setVisibleLogicalRange(next);
                }}
              >
                {seg.label}
              </Button>
            ))}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-1" data-candle-navigation
          onBlur={event => {
            if (event.relatedTarget !== containerRef.current && !event.currentTarget.contains(event.relatedTarget)) stopInspection();
          }}>
          <Button size="sm" variant="ghost" aria-pressed={!!keyboardCandle} disabled={!!activeTool || !chartData.length} onClick={event => {
            if (keyboardCandle) { stopInspection(); return; }
            if (event.detail === 0) containerRef.current?.focus({ preventScroll: true });
            inspectCandle(chartData.length - 1);
          }}>Inspect candle</Button>
          {keyboardCandle && <>
            <Button size="sm" variant="ghost" disabled={inspectionIndex <= 0} onClick={() => inspectCandle(inspectionIndex - 1)}>Previous candle</Button>
            <Button size="sm" variant="ghost" disabled={inspectionIndex >= chartData.length - 1} onClick={() => inspectCandle(inspectionIndex + 1)}>Next candle</Button>
            <Button size="sm" variant="outline" disabled={replaying || saveAlert.isPending}
              onClick={() => openPriceAlert(keyboardCandle.close)}>Alert at candle close</Button>
          </>}
        </div>
        <ChartToolButton label="Refresh" icon={<RefreshCw />} onClick={handleRefresh} />
        {!replaying && Number.isFinite(tradeTime) && <span>Last trade {IST_DATE.format(tradeTime)}, {IST_CLOCK_SECONDS.format(tradeTime)} IST</span>}
        {!replaying && receivedAt !== undefined && <span>Quote received {IST_DATE.format(receivedAt)}, {IST_CLOCK_SECONDS.format(receivedAt)} IST</span>}
        <span className="ml-auto">Time (IST)</span>
      </footer>
      {comparePane && comparisonInstrument !== instrument && !replaying && mainChart && seriesRef.current && compareHistory.data?.candles.length ? (
        <ComparisonPane key={compareSymbol} symbol={compareSymbol} main={mainChart} crosshair={paneCrosshair}
          timeline={chartData} comparison={compareHistory.data.candles} theme={chartTheme} />
      ) : null}
      {multiPane && !replaying && companionSymbols.length > 0 && mainChart && (
        <div role="region" aria-label="Companion price charts"
          className={cn('grid shrink-0 grid-cols-1 gap-2 p-2', companionSymbols.length > 1 && 'md:grid-cols-2',
            companionSymbols.length > 2 && '2xl:grid-cols-3')}>
          {companionSymbols.map(ticker => <SymbolChartPane key={ticker} symbol={ticker} resolution={resolution}
            main={mainChart} timeline={chartData} crosshair={paneCrosshair} theme={chartTheme}
            quote={contextQuotes.data?.[chartInstrumentKey(ticker)]?.price} onRemove={() => removePricePane(ticker)}
            onPromote={() => promotePane(ticker)} />)}
        </div>
      )}
      {oscillators.map(({ indicator, series }) => (
        <OscillatorPane key={indicator.id} main={mainChart} indicator={indicator} bars={chartData} series={series}
          theme={chartTheme} height={workspace.paneHeights[indicator.id] ?? 120}
          onResize={height => setWorkspace(previous => ({ ...previous, paneHeights: { ...previous.paneHeights, [indicator.id]: height } }))} />
      ))}
    </div>
  );
}

export default Chart;
