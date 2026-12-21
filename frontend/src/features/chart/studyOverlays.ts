import type { ISeriesPrimitivePaneView, Logical } from 'lightweight-charts';
import { ichimokuValues, volumeProfile } from './indicators';
import type { ChartBar } from './workspace';

export function profileOverlay(
  bars: ChartBar[],
  visibleRange: () => { from: number; to: number } | null,
  priceToY: (price: number) => number | null,
  color: string,
): ISeriesPrimitivePaneView {
  let rangeKey = '';
  let bins: ReturnType<typeof volumeProfile> = [];
  return {
    renderer: () => ({
      draw: target => target.useMediaCoordinateSpace(({ context, mediaSize }) => {
        const range = visibleRange();
        if (!range) return;
        const from = Math.max(0, Math.ceil(range.from));
        const to = Math.min(bars.length - 1, Math.floor(range.to));
        const nextKey = `${from}:${to}`;
        if (rangeKey !== nextKey) {
          rangeKey = nextKey;
          bins = volumeProfile(bars.slice(from, Math.max(from, to + 1)));
        }
        const peak = Math.max(0, ...bins.map(bin => bin.volume));
        if (!peak) return;
        for (const bin of bins) {
          if (!bin.volume) continue;
          const top = priceToY(bin.high);
          const bottom = priceToY(bin.low);
          if (top === null || bottom === null) continue;
          const width = bin.volume / peak * Math.min(150, mediaSize.width * 0.25);
          context.fillStyle = color + (bin.volume === peak ? 'AD' : '57');
          context.fillRect(mediaSize.width - width, top, width, Math.max(1, bottom - top - 1));
        }
      }),
    }),
  };
}

export function cloudOverlay(
  bars: ChartBar[],
  indexToX: (index: Logical) => number | null,
  priceToY: (price: number) => number | null,
  rising: string,
  falling: string,
): ISeriesPrimitivePaneView {
  const { spanA, spanB } = ichimokuValues(bars);
  return {
    zOrder: () => 'bottom',
    renderer: () => ({
      draw: target => target.useMediaCoordinateSpace(({ context, mediaSize }) => {
        let previous: { x: number; a: number; b: number } | undefined;
        for (let i = 51; i < bars.length; i++) {
          const index = i + 26;
          const x = indexToX(index as Logical);
          const a = priceToY(spanA[i]);
          const b = priceToY(spanB[i]);
          if (x === null || a === null || b === null) continue;
          if (previous && x >= 0 && previous.x <= mediaSize.width) {
            const color = previous.a <= previous.b ? rising : falling;
            context.fillStyle = color + '30';
            context.beginPath();
            context.moveTo(previous.x, previous.a);
            context.lineTo(x, a);
            context.lineTo(x, b);
            context.lineTo(previous.x, previous.b);
            context.closePath();
            context.fill();
            if (index >= bars.length) {
              context.strokeStyle = color + '99';
              context.beginPath();
              context.moveTo(previous.x, previous.a);
              context.lineTo(x, a);
              context.moveTo(previous.x, previous.b);
              context.lineTo(x, b);
              context.stroke();
            }
          }
          previous = { x, a, b };
        }
      }),
    }),
  };
}
