import { formatStockSymbol } from '@/lib/stockSymbol';
import { chartPalette } from '@/styles/terminalTheme';
import { useEffect, useMemo, useRef, type ReactNode } from 'react';
import { ColorType, createChart, type IChartApi, type ISeriesApi, type SeriesType, type Time } from 'lightweight-charts';
import type { PaneCrosshair } from './paneCrosshair';
import type { ChartBar } from './workspace';

interface Props {
  symbol: string;
  main: IChartApi;
  timeline: ChartBar[];
  comparison: ChartBar[];
  crosshair: PaneCrosshair;
  kind?: 'line' | 'candles';
  theme: 'dark' | 'light';
  quote?: number;
  actions?: ReactNode;
}

const timeKey = (time: Time) => typeof time === 'object'
  ? `${time.year}-${String(time.month).padStart(2, '0')}-${String(time.day).padStart(2, '0')}` : time;

export function ComparisonPane({ symbol, main, timeline, comparison, crosshair, kind = 'line', theme, quote, actions }: Props) {
  const elementRef = useRef<HTMLDivElement>(null);
  const paneRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<'Line' | 'Candlestick'> | null>(null);
  const paneId = `${kind}:${symbol}`;
  const values = useMemo(() => new Map(comparison.map(bar => [timeKey(bar.time), bar])), [comparison]);
  const valuesRef = useRef(values);
  valuesRef.current = values;

  useEffect(() => {
    const element = elementRef.current;
    if (!element) return;
    const palette = chartPalette(theme);
    const pane = createChart(element, {
      layout: {
        background: { type: ColorType.Solid, color: palette.surface },
        textColor: palette.secondary,
      },
      handleScroll: false, handleScale: false, timeScale: { visible: false }, rightPriceScale: { minimumWidth: 64, borderColor: palette.divider },
      grid: { vertLines: { color: palette.grid }, horzLines: { color: palette.grid } },
      crosshair: {
        vertLine: { color: palette.outline, labelBackgroundColor: palette.divider },
        horzLine: { color: palette.outline, labelBackgroundColor: palette.divider },
      },
    });
    const companion = kind === 'candles'
      ? pane.addCandlestickSeries({
        upColor: palette.rising, downColor: palette.falling, wickUpColor: palette.rising,
        wickDownColor: palette.falling, borderVisible: false, priceLineVisible: false,
      })
      : pane.addLineSeries({ color: palette.warning, priceLineVisible: false });
    paneRef.current = pane;
    seriesRef.current = companion;
    const resize = () => {
      if (element.clientWidth && element.clientHeight) pane.resize(element.clientWidth, element.clientHeight);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();

    const scale = main.timeScale();
    const sync = () => {
      const visible = scale.getVisibleLogicalRange();
      if (visible && pane.timeScale().getVisibleLogicalRange()) pane.timeScale().setVisibleLogicalRange(visible);
    };
    scale.subscribeVisibleLogicalRangeChange(sync);
    const unsubscribe = crosshair.subscribe((time, source) => {
      if (source === paneId) return;
      const bar = time === undefined ? undefined : valuesRef.current.get(timeKey(time));
      if (bar && time !== undefined) pane.setCrosshairPosition(bar.close, time, companion as ISeriesApi<SeriesType>);
      else pane.clearCrosshairPosition();
    });
    pane.subscribeCrosshairMove(({ time }) => crosshair.publish(time, paneId));

    return () => {
      unsubscribe();
      scale.unsubscribeVisibleLogicalRangeChange(sync);
      observer.disconnect();
      pane.remove();
      paneRef.current = null;
      seriesRef.current = null;
    };
  }, [main, crosshair, paneId, kind, theme]);

  useEffect(() => {
    const companion = seriesRef.current;
    if (!companion) return;
    // Preserve the main chart's logical positions, including sessions with no quote for this symbol.
    companion.setData(timeline.map(({ time }) => {
      const bar = values.get(timeKey(time));
      return !bar ? { time } : kind === 'candles' ? { ...bar, time } : { time, value: bar.close };
    }));
    const visible = main.timeScale().getVisibleLogicalRange();
    if (visible && timeline.length) paneRef.current?.timeScale().setVisibleLogicalRange(visible);
  }, [main, timeline, values, kind, theme, paneId]);

  useEffect(() => {
    const series = seriesRef.current;
    if (!series || !quote || !Number.isFinite(quote)) return;
    const line = series.createPriceLine({ price: quote, color: chartPalette(theme).info, lineStyle: 2, lineWidth: 1, title: 'LTP' });
    return () => { if (seriesRef.current === series) series.removePriceLine(line); };
  }, [quote, main, paneId, kind, theme]);

  return <section aria-label={`${formatStockSymbol(symbol)} synchronized chart`} className="min-w-0 shrink-0 border border-border rounded-md bg-card">
    <div className="flex flex-wrap items-center justify-between gap-x-2 border-b px-2 text-xs">
      <span className="py-2 font-semibold">{formatStockSymbol(symbol)} · synchronized to main chart</span>
      {actions}
    </div>
    <div ref={elementRef} className={kind === 'candles' ? 'h-56' : 'h-48'} />
  </section>;
}
