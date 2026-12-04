import type { IChartApi, ISeriesApi, ISeriesPrimitive, ISeriesPrimitivePaneView, SeriesType, Time } from 'lightweight-charts';
import type { Drawing } from './workspace';
import { drawingTimeMilliseconds } from './drawingTimeline';

type Pixel = { x: number; y: number };

const HIT_RADIUS = 8;
const FIBONACCI_RATIOS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];

function segmentDistance(target: Pixel, start: Pixel, end: Pixel) {
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const lengthSquared = dx * dx + dy * dy;
  const progress = lengthSquared
    ? Math.max(0, Math.min(1, ((target.x - start.x) * dx + (target.y - start.y) * dy) / lengthSquared))
    : 0;
  return Math.hypot(target.x - start.x - progress * dx, target.y - start.y - progress * dy);
}

const colorFallback = '#ffffff';

export function drawingPrimitive(
  chart: IChartApi,
  series: ISeriesApi<SeriesType>,
  drawing: Drawing,
  timeCoordinate: (time: Time) => number | null,
  selected = false,
  movingPoint?: number,
  paperRiskLabel?: string,
  handleColor = colorFallback,
): ISeriesPrimitive<Time> {
  const project = (): Pixel[] | null => {
    const coordinates = drawing.points.map(point => ({
      x: drawing.kind === 'horizontal' ? Math.round(chart.timeScale().width() / 2) : timeCoordinate(point.time),
      y: series.priceToCoordinate(point.price),
    }));
    return coordinates.every(point => point.x !== null && point.y !== null) ? coordinates as Pixel[] : null;
  };
  const channelDelta = (start: Pixel, end: Pixel, offset: Pixel) =>
    offset.y - (start.y + (offset.x - start.x) * (end.y - start.y) / (end.x - start.x));
  const hitTest: NonNullable<ISeriesPrimitive<Time>['hitTest']> = (x, y) => {
    const coordinates = project();
    if (!coordinates) return null;
    const [start, end, offset] = coordinates;
    const hit = (part?: number) => ({
      externalId: `drawing:${drawing.id}${part === undefined ? '' : `:${part}`}`,
      zOrder: 'top' as const,
      cursorStyle: part === undefined ? 'pointer' : 'crosshair',
    });
    if (selected && !drawing.locked) {
      const index = coordinates.findIndex((point, index) => !(drawing.paperPositionId && index === 0) && Math.hypot(x - point.x, y - point.y) <= HIT_RADIUS);
      if (index >= 0) return hit(index);
    }

    const near = (a: Pixel, b: Pixel) => segmentDistance({ x, y }, a, b) <= HIT_RADIUS;
    switch (drawing.kind) {
      case 'horizontal': return Math.abs(y - start.y) <= HIT_RADIUS ? hit() : null;
      case 'vertical': return Math.abs(x - start.x) <= HIT_RADIUS ? hit() : null;
      case 'text':
        return x >= start.x - HIT_RADIUS && x <= start.x + (drawing.text?.length ?? 0) * 7 + HIT_RADIUS &&
          y >= start.y - 16 && y <= start.y + HIT_RADIUS ? hit() : null;
      case 'rectangle': {
        const a = { x: start.x, y: end.y };
        const b = { x: end.x, y: start.y };
        return near(start, a) || near(a, end) || near(end, b) || near(b, start) ? hit() : null;
      }
      case 'ellipse': {
        const rx = Math.abs(end.x - start.x) / 2;
        const ry = Math.abs(end.y - start.y) / 2;
        if (!rx || !ry) return near(start, end) ? hit() : null;
        const radial = Math.hypot((x - (start.x + end.x) / 2) / rx, (y - (start.y + end.y) / 2) / ry);
        return Math.abs(radial - 1) * Math.min(rx, ry) <= HIT_RADIUS ? hit() : null;
      }
      case 'channel': {
        if (end.x === start.x) return null;
        const delta = channelDelta(start, end, offset);
        return near(start, end) || near({ x: start.x, y: start.y + delta }, { x: end.x, y: end.y + delta }) ? hit() : null;
      }
      case 'fibonacci': {
        const [first, second] = drawing.points;
        const found = FIBONACCI_RATIOS.some(ratio => {
          const level = series.priceToCoordinate(first.price + (second.price - first.price) * ratio);
          return level !== null && near({ x: start.x, y: level }, { x: end.x, y: level });
        });
        return found ? hit() : null;
      }
      case 'measure':
        return near(start, end) || near({ x: start.x, y: offset.y }, { x: end.x, y: offset.y }) ? hit() : null;
      case 'trend': return near(start, end) ? hit() : null;
    }
  };
  const view: ISeriesPrimitivePaneView = {
    zOrder: () => 'top',
    renderer: () => ({
      draw(target) {
        const coordinates = project();
        if (!coordinates) return;
        const [start, end, offset] = coordinates;
        target.useMediaCoordinateSpace(({ context, mediaSize }) => {
          const color = drawing.color;
          context.save();
          context.strokeStyle = color;
          context.fillStyle = color;
          context.lineWidth = 1.5;
          context.font = '12px system-ui';
          const line = (a: Pixel, b: Pixel) => {
            context.beginPath(); context.moveTo(a.x, a.y); context.lineTo(b.x, b.y); context.stroke();
          };
          switch (drawing.kind) {
            case 'horizontal': break;
            case 'vertical': {
              line({ x: start.x, y: 0 }, { x: start.x, y: mediaSize.height });
              const time = drawing.points[0].time;
              const label = typeof time === 'number'
                ? new Date(time * 1000).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' })
                : String(time);
              context.fillText(label, start.x + 4, mediaSize.height - 8);
              break;
            }
            case 'text':
              context.fillText(drawing.text ?? '', start.x + 4, start.y);
              break;
            case 'rectangle': {
              const width = end.x - start.x;
              const height = end.y - start.y;
              context.globalAlpha = 0.12;
              context.fillRect(start.x, start.y, width, height);
              context.globalAlpha = 1;
              context.strokeRect(start.x, start.y, width, height);
              break;
            }
            case 'ellipse':
              context.beginPath();
              context.ellipse((start.x + end.x) / 2, (start.y + end.y) / 2,
                Math.abs(end.x - start.x) / 2, Math.abs(end.y - start.y) / 2, 0, 0, 2 * Math.PI);
              context.globalAlpha = 0.12;
              context.fill();
              context.globalAlpha = 1;
              context.stroke();
              break;
            case 'channel': {
              if (end.x === start.x) break;
              const delta = channelDelta(start, end, offset);
              line(start, end);
              line({ x: start.x, y: start.y + delta }, { x: end.x, y: end.y + delta });
              break;
            }
            case 'fibonacci': {
              const first = drawing.points[0].price;
              const delta = drawing.points[1].price - first;
              for (const ratio of FIBONACCI_RATIOS) {
                const price = first + ratio * delta;
                const y = series.priceToCoordinate(price);
                if (y === null) continue;
                line({ x: start.x, y }, { x: end.x, y });
                context.fillText(`${(ratio * 100).toFixed(1)}% · ${price.toFixed(2)}`, Math.min(start.x, end.x) + 4, y - 3);
              }
              break;
            }
            case 'measure': {
              const [first, second, stop] = drawing.points;
              const delta = second.price - first.price;
              const percent = first.price ? delta / first.price * 100 : 0;
              const scale = chart.timeScale();
              const from = scale.coordinateToLogical(start.x);
              const to = scale.coordinateToLogical(end.x);
              const bars = from !== null && to !== null ? Math.abs(Math.round(to - from)) : 0;
              const minutes = Math.round(Math.abs(drawingTimeMilliseconds(second.time) - drawingTimeMilliseconds(first.time)) / 60000);
              line(start, end);
              line({ x: start.x, y: offset.y }, { x: end.x, y: offset.y });
              const risk = Math.abs(first.price - stop.price);
              const rr = risk ? ` · R/R ${(Math.abs(delta) / risk).toFixed(2)}` : '';
              context.fillText(paperRiskLabel ?? `${bars} bars · ${minutes}m · ${delta.toFixed(2)} (${percent.toFixed(2)}%)${rr}`, Math.min(start.x, end.x) + 4, Math.min(start.y, end.y) - 6);
              break;
            }
            case 'trend':
              line(start, end);
              break;
          }
          if (selected && !drawing.locked) {
            coordinates.forEach((point, index) => {
              if (drawing.paperPositionId && index === 0) return;
              context.beginPath();
              context.arc(point.x, point.y, index === movingPoint ? 6 : 4.5, 0, 2 * Math.PI);
              context.fillStyle = handleColor;
              context.fill();
              context.strokeStyle = color;
              context.lineWidth = 2;
              context.stroke();
            });
          } else if (selected && drawing.locked) {
            context.fillStyle = color;
            context.fillText('Locked', start.x + 8, start.y - 8);
          }
          context.restore();
        });
      },
    }),
  };
  return { paneViews: () => [view], hitTest };
}
