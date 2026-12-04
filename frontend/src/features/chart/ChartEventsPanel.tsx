import { useEffect, useRef } from 'react';
import { Button } from '@/components/ui/button';
import type { ChartEventMarker } from './events';

const formatTimestamp = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const formatDay = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric',
});

interface Props {
  markers: ChartEventMarker[];
  selected?: ChartEventMarker;
  loading: boolean;
  partialError: boolean;
  showMarkers: boolean;
  onToggleMarkers: () => void;
  onSelect: (id: string) => void;
  onBack: () => void;
  onClose: () => void;
}

export function ChartEventsPanel({ markers, selected, loading, partialError, showMarkers, onToggleMarkers, onSelect, onBack, onClose }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [selected?.id]);

  return (
    <section aria-label="Chart events" className="absolute right-2 top-2 z-30 max-h-[calc(100%-1rem)] w-80 max-w-[calc(100%-1rem)] overflow-auto rounded-lg border bg-card shadow-lg"
      onKeyDown={event => {
        if (event.key !== 'Escape') return;
        event.stopPropagation();
        onClose();
      }}>
      <header className="flex items-center justify-between gap-2 border-b p-2">
        <h2 ref={heading} tabIndex={-1} className="px-1 text-sm font-semibold">{selected ? 'Event details' : 'Chart events'}</h2>
        <Button size="sm" variant="ghost" onClick={onClose}>Close</Button>
      </header>
      {selected ? (
        <>
          <Button size="sm" variant="ghost" onClick={onBack}>All events</Button>
          <ul className="divide-y text-sm">
            {selected.events.map(event => (
              <li key={JSON.stringify([event.kind, event.time, event.url ?? event.title])} className="space-y-1 px-3 py-2">
                <p className="text-xs text-muted-foreground">{event.category} · {event.source}</p>
                <h3 className="font-medium">{event.title}</h3>
                <p className="text-xs text-muted-foreground">Published {event.dateOnly ? formatDay.format(event.time) : `${formatTimestamp.format(event.time)} IST`}</p>
                {event.summary && event.summary !== event.title && <p className="text-xs text-muted-foreground">{event.summary}</p>}
                {event.url && <a className="inline-block py-1 text-primary underline underline-offset-2" href={event.url} target="_blank" rel="noopener noreferrer">
                  Open {event.kind === 'filing' ? 'filing' : 'article'} <span className="sr-only">(opens in a new tab)</span>
                </a>}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <>
          <label className="flex items-center gap-2 px-3 py-2 text-sm">
            <input type="checkbox" checked={showMarkers} onChange={onToggleMarkers} /> Show markers on chart
          </label>
          {loading && <p className="px-3 py-2 text-sm text-muted-foreground" role="status">Loading events…</p>}
          {partialError && <p className="px-3 py-2 text-sm text-warning" role="status">Some event sources are unavailable.</p>}
          {!loading && !markers.length && <p className="px-3 py-2 text-sm text-muted-foreground">No dated events in the loaded candles.</p>}
          <ul className="divide-y text-sm">
            {[...markers].reverse().map(marker => (
              <li key={marker.id}>
                <button type="button" className="block w-full px-3 py-2 text-left hover:bg-muted" onClick={() => onSelect(marker.id)}>
                  <span className="block text-xs text-muted-foreground">
                    {formatDay.format(marker.events[0].time)} · {marker.events.length === 1 ? marker.events[0].category : `${marker.events.length} events`}
                  </span>
                  <span className="block">{marker.events[0].title}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
