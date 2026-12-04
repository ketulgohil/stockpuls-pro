import { formatStockSymbol } from '@/lib/stockSymbol';
import { useState } from 'react';
import type { Position } from '@/api/endpoints';
import { Button } from '@/components/ui/button';
import { formatQuotePrice } from '@/api/liveQuotes';
import { calculatePaperRisk, paperRiskLevelHint } from './paperRisk';
import type { Drawing } from './workspace';

interface Props {
  positions: Position[];
  drawing?: Drawing;
  initialPositionId?: string;
  onSave: (position: Position, target: number, stop: number) => void;
  onClose: () => void;
}

export function PaperRiskPanel({ positions, drawing, initialPositionId, onSave, onClose }: Props) {
  const [positionId, setPositionId] = useState(drawing?.paperPositionId ?? initialPositionId ?? positions[0]?.id ?? '');
  const [target, setTarget] = useState(drawing ? String(drawing.points[1].price) : '');
  const [stop, setStop] = useState(drawing ? String(drawing.points[2].price) : '');
  const position = positions.find(item => item.id === positionId);
  const measurement = position ? calculatePaperRisk(position, Number(target), Number(stop)) : null;

  return (
    <section aria-label="Paper position risk and reward" className="shrink-0 space-y-2 border-b bg-card p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">Paper position risk and reward</h2>
        <Button size="sm" variant="ghost" onClick={onClose}>Close risk measurement</Button>
      </div>
      {!positions.length ? <p className="text-sm text-muted-foreground">No open paper position for this symbol.</p> : (
        <form className="grid gap-2" onSubmit={event => {
          event.preventDefault();
          if (position && measurement) onSave(position, Number(target), Number(stop));
        }}>
          <div className="flex flex-wrap items-end gap-2 text-sm">
            <label className="grid gap-1">Paper position
              <select className="rounded border bg-card px-2 py-1" value={position ? positionId : ''} onChange={event => setPositionId(event.target.value)}>
                <option value="" disabled>Select a paper position</option>
                {positions.map(item => <option key={item.id} value={item.id}>{formatStockSymbol(item.symbol)} · {item.type} · {item.quantity} shares</option>)}
              </select>
            </label>
            <label className="grid gap-1">Target price
              <input type="number" min="0.01" step="0.01" required value={target} className="w-28 rounded border bg-card px-2 py-1"
                onChange={event => setTarget(event.target.value)} />
            </label>
            <label className="grid gap-1">Stop price
              <input type="number" min="0.01" step="0.01" required value={stop} className="w-28 rounded border bg-card px-2 py-1"
                onChange={event => setStop(event.target.value)} />
            </label>
            <Button type="submit" size="sm" disabled={!measurement}>Save paper measurement</Button>
          </div>
          {position && <p className="text-sm tabular-nums">
            Average entry {formatQuotePrice(position.entryPrice)} · {position.quantity} shares
          </p>}
          {measurement ? <p className="text-sm tabular-nums" aria-label="Estimated paper risk and reward">
            Risk {formatQuotePrice(measurement.risk)} · Reward {formatQuotePrice(measurement.reward)} · Reward/risk {measurement.rewardToRisk.toFixed(2)}:1
          </p> : position && <p className="text-xs text-muted-foreground">{paperRiskLevelHint(position.type)}</p>}
          <p className="text-xs text-muted-foreground">Simulated amounts before fees and slippage.</p>
        </form>
      )}
    </section>
  );
}
