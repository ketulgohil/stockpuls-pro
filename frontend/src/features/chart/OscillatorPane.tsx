import { chartPalette, type ChartTheme } from '@/styles/terminalTheme';
import { useEffect, useRef } from 'react';
import { ColorType, createChart, type IChartApi, type ISeriesApi } from 'lightweight-charts';
import { configurableIndicators, type Point } from './indicators';
import type { ChartBar, Indicator } from './workspace';

interface Props {
  indicator: Indicator;
  bars: ChartBar[];
  series: Point[][];
  main: IChartApi | null;
  height: number;
  theme: ChartTheme;
  onResize: (height: number) => void;
}

export function OscillatorPane({ indicator, bars, series, main, height, theme, onResize }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const pane = useRef<IChartApi | null>(null);
  const lines = useRef<ISeriesApi<'Line' | 'Histogram'>[]>([]);

  useEffect(() => {
    const element = container.current;
    if (!element || !main) return;
    const palette = chartPalette(theme);
    const chart = createChart(element, {
      layout: { background: { type: ColorType.Solid, color: palette.surface }, textColor: palette.secondary },
      timeScale: { visible: false },
      rightPriceScale: { minimumWidth: 64, borderColor: palette.divider },
      handleScroll: false, handleScale: false,
      grid: { vertLines: { color: palette.grid }, horzLines: { color: palette.grid } },
      crosshair: {
        vertLine: { color: palette.outline, labelBackgroundColor: palette.divider },
        horzLine: { color: palette.outline, labelBackgroundColor: palette.divider },
      },
    });
    pane.current = chart;
    const resize = () => {
      if (element.clientWidth > 0 && element.clientHeight > 0) chart.resize(element.clientWidth, element.clientHeight);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();
    const timeScale = main.timeScale();
    const sync = () => {
      const visible = timeScale.getVisibleLogicalRange();
      if (visible && chart.timeScale().getVisibleLogicalRange()) chart.timeScale().setVisibleLogicalRange(visible);
    };
    timeScale.subscribeVisibleLogicalRangeChange(sync);
    return () => {
      timeScale.unsubscribeVisibleLogicalRangeChange(sync);
      observer.disconnect();
      chart.remove();
      pane.current = null;
      lines.current = [];
    };
  }, [main, theme]);

  useEffect(() => {
    const chart = pane.current;
    if (!chart) return;
    while (lines.current.length < series.length) {
      const options = { priceLineVisible: false };
      lines.current.push(indicator.kind === 'MACD' && lines.current.length === 2
        ? chart.addHistogramSeries(options) : chart.addLineSeries({ ...options, lineWidth: 1 }));
    }
    series.forEach((points, index) => {
      const lookup = new Map(points.map(point => [point.time, point]));
      const palette = chartPalette(theme);
      lines.current[index].applyOptions({ color: [indicator.color, palette.warning, palette.falling][index] });
      lines.current[index].setData(bars.map(bar => lookup.get(bar.time) ?? { time: bar.time }));
    });
    const visible = main?.timeScale().getVisibleLogicalRange();
    if (visible && bars.length) chart.timeScale().setVisibleLogicalRange(visible);
  }, [main, theme, indicator.color, indicator.kind, bars, series]);

  return (
    <section className="border-t bg-card" aria-label={`${indicator.kind} indicator pane`}>
      <div className="flex items-center justify-between px-2 text-xs">
        <span>{indicator.kind}{configurableIndicators.has(indicator.kind) ? ` (${indicator.period})` : ''}
          {indicator.kind === 'Open Interest' && !series[0]?.length && ' · No data. Enter a futures or options instrument key in the symbol field.'}</span>
        <input aria-label={`${indicator.kind} pane height`} type="range" min={90} max={240} value={height}
          onChange={event => onResize(Number(event.target.value))} />
      </div>
      <div ref={container} style={{ height }} />
    </section>
  );
}
