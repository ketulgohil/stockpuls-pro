import * as React from 'react';
import {
  createChart,
  type IChartApi,
  type ISeriesApi,
  type ChartOptions,
  type Time,
  type CandlestickData,
} from 'lightweight-charts';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Maximize2,
  RefreshCw,
  Layers,
  Search,
  ChevronDown,
  Zap,
  TrendingUp,
  TrendingDown,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { cn } from '@/components/ui/cn';
import { useChartWS } from '@/api/websocket';
import { useMemo, useRef } from 'react';

interface CandleData extends CandlestickData {
  time: Time;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

// Fallback mock data for when WS is not available
const MOCK_CANDLES: CandleData[] = (() => {
  const data: CandleData[] = [];
  let basePrice = 2950;
  const now = Math.floor(Date.now() / 1000);

  for (let i = 200; i >= 0; i--) {
    const time = (now - i * 900) as Time; // 15-minute intervals
    const change = (Math.random() - 0.5) * 20;
    basePrice = Math.max(2800, basePrice + change);
    const open = basePrice;
    const high = open + Math.random() * 15;
    const low = open - Math.random() * 15;
    const close = low + Math.random() * (high - low);

    data.push({
      time,
      open: Number(open.toFixed(2)),
      high: Number(high.toFixed(2)),
      low: Number(low.toFixed(2)),
      close: Number(close.toFixed(2)),
      volume: Math.floor(Math.random() * 1000000) + 500000,
    });
  }
  return data;
})();

const WATCHLIST_SYMBOLS = [
  { symbol: 'RELIANCE', name: 'Reliance Industries', ltp: 2980.40, change: 2.15 },
  { symbol: 'TCS', name: 'Tata Consultancy', ltp: 4120.10, change: 1.85 },
  { symbol: 'HDFCBANK', name: 'HDFC Bank', ltp: 1742.60, change: 0.95 },
  { symbol: 'INFY', name: 'Infosys', ltp: 1845.00, change: -0.75 },
  { symbol: 'ICICIBANK', name: 'ICICI Bank', ltp: 1089.30, change: 1.25 },
  { symbol: 'SBIN', name: 'State Bank of India', ltp: 825.40, change: 0.45 },
  { symbol: 'BHARTIARTL', name: 'Bharti Airtel', ltp: 1456.70, change: -0.32 },
  { symbol: 'ITC', name: 'ITC Ltd', ltp: 468.25, change: 0.18 },
  { symbol: 'LT', name: 'Larsen & Toubro', ltp: 3456.80, change: 1.67 },
  { symbol: 'AXISBANK', name: 'Axis Bank', ltp: 1156.90, change: -0.28 },
];

const TIMEFRAME_OPTIONS = [
  { value: '1m', label: '1m' },
  { value: '5m', label: '5m' },
  { value: '15m', label: '15m' },
  { value: '30m', label: '30m' },
  { value: '1h', label: '1h' },
  { value: '1D', label: '1D' },
  { value: '1W', label: '1W' },
];

function convertToChartData(candles: unknown[]): CandleData[] {
  return candles.map((c) => {
    const candle = c as Record<string, unknown>;
    return {
      time: candle.time as Time,
      open: candle.open as number,
      high: candle.high as number,
      low: candle.low as number,
      close: candle.close as number,
      volume: candle.volume as number | undefined,
    };
  });
}

export function Chart() {
  const wrapperRef = React.useRef<HTMLDivElement>(null);
  const containerRef = React.useRef<HTMLDivElement>(null);
  const chartRef = React.useRef<IChartApi | null>(null);
  const seriesRef = React.useRef<ISeriesApi<'Candlestick'> | null>(null);

  const [timeframe, setTimeframe] = React.useState('15m');
  const [symbol, setSymbol] = React.useState('RELIANCE');
  const [showWatchlist, setShowWatchlist] = React.useState(false);
  const [showIndicators, setShowIndicators] = React.useState(false);
  const [useLiveData, setUseLiveData] = React.useState(true);

  // Use WebSocket hook for live chart data
  const { candles: wsCandles, isLoading, isConnected } = useChartWS(symbol, timeframe);

  // Use WS data when connected, fallback to mock - memoized to prevent re-renders
  const chartData = useMemo(() => {
    if (useLiveData && isConnected && wsCandles.length > 0) {
      return convertToChartData(wsCandles);
    }
    return MOCK_CANDLES;
  }, [useLiveData, isConnected, wsCandles]);

  // Stable chart options so we can re-apply them (forces lightweight-charts to
  // re-measure its container and redraw after the height resolves).
  const chartOptions = useMemo(() => {
    return {
      layout: {
        background: { type: 'solid' as const, color: '#020617' },
        textColor: '#F8FAFC',
        fontSize: 11,
        fontFamily: '"Fira Code", "Fira Sans", monospace',
      },
      grid: {
        vertLines: { color: '#1A1E2F', style: 0, visible: true },
        horzLines: { color: '#1A1E2F', style: 0, visible: true },
      },
      crosshair: {
        mode: 1,
        vertLine: { color: '#334155', width: 1, style: 2, visible: true, labelVisible: true, labelBackgroundColor: '#1A1E2F' },
        horzLine: { color: '#334155', width: 1, style: 2, visible: true, labelVisible: true, labelBackgroundColor: '#1A1E2F' },
      },
      rightPriceScale: {
        borderColor: '#1A1E2F',
        scaleMargins: { top: 0.12, bottom: 0.12 },
        autoScale: true,
        mode: 0,
        invertScale: false,
        alignLabels: false,
        borderVisible: false,
        ticksVisible: true,
        visible: true,
      },
      autoSize: true,
      timeScale: {
        borderColor: '#1A1E2F',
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
        allowShiftVisibleRangeOnWhitespaceReplacement: true,
        uniformDistribution: true,
        minimumHeight: 0,
        allowBoldLabels: true,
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
    } as ChartOptions;
  }, []);

  const initializeChart = React.useCallback(() => {
    if (!containerRef.current || chartRef.current) return;

    const chart = createChart(containerRef.current, chartOptions);
    chartRef.current = chart;

    const series = chart.addCandlestickSeries({
      upColor: '#22C55E',
      downColor: '#EF4444',
      borderVisible: false,
      wickUpColor: '#22C55E',
      wickDownColor: '#EF4444',
    });
    seriesRef.current = series;
  }, [chartOptions]);

  const cleanupChart = React.useCallback(() => {
    if (chartRef.current) {
      chartRef.current.remove();
      chartRef.current = null;
      seriesRef.current = null;
    }
  }, []);

  // Track previous chart data to avoid unnecessary updates.
  // Start null so the initial data set fires on mount.
  const prevChartDataRef = useRef<typeof chartData | null>(null);

  // Initialize chart once on mount
  React.useEffect(() => {
    initializeChart();
    return cleanupChart;
  }, [initializeChart, cleanupChart]);

  // Update chart data when it changes (separate from initialization)
  React.useEffect(() => {
    if (seriesRef.current) {
      if (prevChartDataRef.current === null || prevChartDataRef.current !== chartData) {
        seriesRef.current.setData(chartData);
        prevChartDataRef.current = chartData;
      }
      // Force lightweight-charts to re-measure its container and redraw. This is
      // needed because the chart can be created while its flex parent is still
      // 0px tall; re-applying options makes it pick up the resolved height.
      chartRef.current?.applyOptions(chartOptions);
      chartRef.current?.timeScale().fitContent();
    }
  }, [chartData, chartOptions]);

  const handleTimeframeChange = (tf: string) => {
    setTimeframe(tf);
    setUseLiveData(true);
  };

  const handleSymbolChange = (sym: string) => {
    setSymbol(sym);
    setShowWatchlist(false);
    setUseLiveData(true);
  };

  const handleRefresh = () => {
    setUseLiveData(false);
    setTimeout(() => {
      setUseLiveData(true);
      chartRef.current?.applyOptions(chartOptions);
      chartRef.current?.timeScale().fitContent();
    }, 50);
  };

  // Fit content when symbol or timeframe changes
  React.useEffect(() => {
    if (seriesRef.current) {
      chartRef.current?.timeScale().fitContent();
    }
  }, [symbol, timeframe]);

  // ResizeObserver: lightweight-charts needs to re-measure its container when
  // the sidebar toggles or the window resizes, otherwise the chart stays blank
  // (0x0) once the flex height resolves after creation.
  React.useEffect(() => {
    if (!containerRef.current || !chartRef.current) return;

    const resizeObserver = new ResizeObserver(() => {
      chartRef.current?.applyOptions(chartOptions);
      chartRef.current?.timeScale().fitContent();
    });

    resizeObserver.observe(containerRef.current);
    return () => resizeObserver.disconnect();
  }, [chartOptions]);

  const handleFullscreen = () => {
    const el = wrapperRef.current;
    if (!el) return;
    if (!document.fullscreenElement) {
      el.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  };

  const currentSymbol = WATCHLIST_SYMBOLS.find((s) => s.symbol === symbol) || WATCHLIST_SYMBOLS[0];

  return (
    <div ref={wrapperRef} className="relative flex-1 flex flex-col overflow-hidden bg-background">
      {/* Chart Header Bar + Anchored Watchlist Dropdown */}
      <div className="relative shrink-0">
        <div className="flex items-center justify-between gap-3 p-3 rounded-lg bg-card border border-border">
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <div className="relative w-48 md:w-64 shrink-0">
            <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
            <Input
              value={symbol}
              onChange={(e) => handleSymbolChange(e.target.value)}
              placeholder="Search symbol..."
              className="pl-9 pr-3 py-2 text-sm font-mono bg-background border-border focus:ring-primary"
            />
          </div>
          <div className="flex items-center gap-2">
            <span className="font-bold text-base font-mono text-foreground">{currentSymbol.symbol}</span>
            <span className="text-sm font-mono text-muted-foreground">
              ₹{currentSymbol.ltp.toLocaleString()}
            </span>
            <Badge
              variant={currentSymbol.change >= 0 ? 'success' : 'destructive'}
              size="sm"
              className="font-mono whitespace-nowrap"
            >
              {currentSymbol.change >= 0 ? '+' : ''}{currentSymbol.change.toFixed(2)}%
            </Badge>
          </div>
          <Button
            variant="ghost"
            size="icon"
            className="h-9 w-9 ml-2"
            onClick={() => setShowWatchlist(!showWatchlist)}
            aria-label="Watchlist"
          >
            <ChevronDown
              className={cn('h-4 w-4 transition-transform', showWatchlist && 'rotate-180')}
            />
          </Button>
        </div>

        {/* Timeframe segmented control */}
        <div className="flex items-center gap-0.5 bg-muted/50 p-0.5 rounded-md shrink-0">
          {TIMEFRAME_OPTIONS.map((tf) => (
            <button
              key={tf.value}
              type="button"
              onClick={() => handleTimeframeChange(tf.value)}
              className={cn(
                'px-3 py-1.5 text-xs font-mono font-medium rounded-md transition-colors',
                timeframe === tf.value
                  ? 'bg-primary text-on-primary shadow-sm'
                  : 'text-muted-foreground hover:text-foreground hover:bg-muted'
              )}
            >
              {tf.label}
            </button>
          ))}
        </div>

        {/* Action icons */}
        <div className="flex items-center gap-1 shrink-0">
          <Button
            variant="ghost"
            size="icon"
            className="h-9 w-9"
            onClick={() => setShowIndicators(!showIndicators)}
            aria-label={showIndicators ? 'Hide indicators' : 'Show indicators'}
          >
            <Layers className={cn('h-4 w-4', showIndicators && 'text-primary')} />
          </Button>
          <Button variant="ghost" size="icon" className="h-9 w-9" onClick={handleRefresh} aria-label="Refresh">
            <RefreshCw className="h-4 w-4" />
          </Button>
          <Button variant="ghost" size="icon" className="h-9 w-9" onClick={handleFullscreen} aria-label="Fullscreen">
            <Maximize2 className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {/* Watchlist Dropdown */}
      {showWatchlist && (
        <div className="absolute top-full left-0 right-0 z-50 mt-2 bg-card border border-border rounded-lg shadow-lg overflow-hidden animate-in fade-in slide-in-from-top-2 duration-fast">
          <div className="px-4 py-3 border-b border-border flex items-center justify-between">
            <span className="text-xs font-semibold font-mono text-muted-foreground uppercase tracking-wider">
              Watchlist
            </span>
            <Button size="sm" variant="outline" className="h-7" onClick={() => setShowWatchlist(false)}>
              Close
            </Button>
          </div>
          <div className="max-h-64 overflow-y-auto">
            {WATCHLIST_SYMBOLS.map((item) => (
              <button
                key={item.symbol}
                type="button"
                onClick={() => handleSymbolChange(item.symbol)}
                onMouseDown={(e) => e.preventDefault()}
                className={cn(
                  'w-full px-4 py-3 text-left text-sm hover:bg-muted transition-colors border-b border-border/50 last:border-0 flex items-center justify-between',
                  symbol === item.symbol ? 'bg-primary/10 text-primary' : ''
                )}
              >
                <div className="flex-1 min-w-0">
                  <p className="font-semibold font-mono text-foreground truncate">{item.symbol}</p>
                  <p className="text-xs text-muted-foreground truncate">{item.name}</p>
                </div>
                <div className="text-right flex-1 min-w-0">
                  <p className="font-mono text-foreground">{`₹${item.ltp.toLocaleString()}`}</p>
                  <p className={cn('text-xs font-mono', item.change >= 0 ? 'text-bullish' : 'text-bearish')}>
                    {item.change >= 0 ? '+' : ''}{item.change.toFixed(2)}%
                  </p>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
      </div>

      {/* Main Chart Canvas */}
      <div className="flex-1 relative min-h-[400px] flex flex-col" style={{ position: 'relative' }}>
        <div
          ref={containerRef}
          className="flex-1 w-full h-full"
          style={{ position: 'relative', width: '100%', height: '100%' }}
        />

        {/* Chart Overlay Info */}
        <div className="absolute top-3 left-3 right-3 z-10 flex flex-col gap-2 pointer-events-none">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 flex-wrap">
              <Badge
                variant={isConnected ? 'success' : 'warning'}
                className="font-mono text-xs flex items-center gap-1"
              >
                {isConnected ? <Wifi className="h-2.5 w-2.5" /> : <WifiOff className="h-2.5 w-2.5" />}
                {isConnected ? 'LIVE WS' : 'MOCK DATA'}
              </Badge>
              {isLoading && <span className="text-xs text-muted-foreground animate-pulse">Loading…</span>}
              {!isConnected && !isLoading && (
                <Badge variant="warning" className="font-mono text-xs">
                  Fallback: Mock Data
                </Badge>
              )}
              {isConnected && (
                <>
                  <Badge variant="default" className="font-mono text-xs">
                    ORB 15m: ₹2,965 – ₹2,985
                  </Badge>
                  <Badge variant="success" className="font-mono text-xs">
                    VWAP: ₹2,972.10
                  </Badge>
                  <Badge variant="info" className="font-mono text-xs">
                    RSI: 64.2
                  </Badge>
                </>
              )}
              {showIndicators && isConnected && (
                <>
                  <Badge variant="warning" className="font-mono text-xs">
                    EMA 20: ₹2,968.40
                  </Badge>
                  <Badge variant="destructive" className="font-mono text-xs">
                    EMA 50: ₹2,945.20
                  </Badge>
                  <Badge variant="default" className="font-mono text-xs">
                    MACD: +12.4
                  </Badge>
                </>
              )}
            </div>

            <div className="flex items-center gap-3 pointer-events-auto">
              <div className="flex items-center gap-1 text-xs text-muted-foreground font-mono">
                <Zap className="h-3 w-3" />
                <span>
                  {currentSymbol.change >= 0 ? '+' : ''}{currentSymbol.change.toFixed(2)}%
                </span>
              </div>
              <div className="flex items-center gap-1 text-xs text-muted-foreground font-mono">
                <TrendingUp className="h-3 w-3 text-bullish" />
                <span>High: ₹{(currentSymbol.ltp + 15).toLocaleString()}</span>
              </div>
              <div className="flex items-center gap-1 text-xs text-muted-foreground font-mono">
                <TrendingDown className="h-3 w-3 text-bearish" />
                <span>Low: ₹{(currentSymbol.ltp - 25).toLocaleString()}</span>
              </div>
              <Button
                variant="ghost"
                size="icon"
                className="h-8 w-8"
                onClick={() => setUseLiveData(!useLiveData)}
                aria-label={useLiveData ? 'Switch to mock data' : 'Switch to live data'}
                title={useLiveData ? 'Using live WebSocket data' : 'Using mock data (click for live)'}
              >
                {useLiveData ? (
                  <Wifi className="h-3.5 w-3.5 text-bullish" />
                ) : (
                  <WifiOff className="h-3.5 w-3.5 text-warning" />
                )}
              </Button>
            </div>
          </div>
        </div>

        {/* Bottom status bar */}
        <div className="absolute bottom-3 left-3 right-3 flex items-center justify-between pointer-events-none">
          <div className="flex items-center gap-3 text-xs text-muted-foreground font-mono">
            <span>Crosshair: ₹{currentSymbol.ltp.toLocaleString()}</span>
            <span>Volume: 4.8M</span>
            <span>Time: 15:29</span>
          </div>
          <div className="flex items-center gap-1 text-xs text-muted-foreground pointer-events-auto">
            <kbd className="px-1.5 py-0.5 rounded bg-muted border border-border text-[10px]">
              ←/→
            </kbd>
            <span className="text-[10px]">Navigate</span>
            <kbd className="px-1.5 py-0.5 rounded bg-muted border border-border text-[10px] mx-1">
              +/-
            </kbd>
            <span className="text-[10px]">Zoom</span>
            <kbd className="px-1.5 py-0.5 rounded bg-muted border border-border text-[10px]">R</kbd>
            <span className="text-[10px]">Reset</span>
          </div>
        </div>
      </div>
    </div>
  );
}

export default Chart;
