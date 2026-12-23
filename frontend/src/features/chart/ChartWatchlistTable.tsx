import { formatStockSymbol } from '@/lib/stockSymbol';
import { chartWatchlistExchange, exchangeSessionState, quoteDisplayState, type ExchangeSchedule } from './sessions';
import { FeedTime } from '@/features/feeds/FeedEntry';
import { chartInstrumentKey } from './workspace';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { cn } from '@/components/ui/cn';
import { formatQuoteChange, formatQuotePrice, type LiveQuote } from '@/api/liveQuotes';

const COLUMNS = [
  { key: 'symbol', title: 'Symbol' },
  { key: 'price', title: 'Last price' },
  { key: 'change', title: 'Change' },
  { key: 'changePercent', title: 'Change %' },
  { key: 'volume', title: 'Volume' },
  { key: 'marketState', title: 'Market state' },
] as const;

type SortKey = typeof COLUMNS[number]['key'];
const VOLUME_FORMAT = new Intl.NumberFormat('en-IN');

function sortNumber(left: number | undefined, right: number | undefined, direction: number) {
  const a = typeof left === 'number' && Number.isFinite(left) ? left : undefined;
  const b = typeof right === 'number' && Number.isFinite(right) ? right : undefined;
  if (a === undefined) return b === undefined ? 0 : 1;
  if (b === undefined) return -1;
  return (a - b) * direction;
}

interface Props {
  rows: readonly { symbol: string; name?: string; exchange?: string }[];
  quotes?: Record<string, LiveQuote>;
  quoteFailed: boolean;
  now: number;
  schedule?: ExchangeSchedule;
  selectedSymbol: string;
  canAlert: boolean;
  removeDisabled?: boolean;
  onSelect: (symbol: string) => void;
  onDetails: (symbol: string) => void;
  onAlert: (symbol: string, price: number) => void;
  onRemove?: (symbol: string) => void;
}

export function ChartWatchlistTable({
  rows, quotes, quoteFailed, now, schedule, selectedSymbol, canAlert, removeDisabled,
  onSelect, onDetails, onAlert, onRemove,
}: Props) {
  const [sort, setSort] = useState<{ key: SortKey; ascending: boolean }>({ key: 'symbol', ascending: true });
  const [extraColumns, setExtraColumns] = useState(false);
  const additionalColumn = (key: SortKey) => key === 'change' || key === 'volume' || key === 'marketState';
  const [focusedRow, setFocusedRow] = useState<{ symbol: string; index: number }>();
  const direction = sort.ascending ? 1 : -1;
  const sortedRows = rows.map(row => {
    const quote = quotes?.[chartInstrumentKey(row.symbol)];
    const exchange = chartWatchlistExchange(row.symbol, row.exchange);
    const session = exchangeSessionState(schedule, exchange, now);
    return { ...row, exchange, session, quote, status: quoteDisplayState(quote, now, session, quoteFailed) };
  }).sort((a, b) => {
    const alphabetical = a.symbol.localeCompare(b.symbol);
    const key = sort.key;
    if (key === 'symbol') return alphabetical * direction;
    if (key === 'marketState') return (a.session.localeCompare(b.session) || a.status.localeCompare(b.status)) * direction || alphabetical;
    return sortNumber(a.quote?.[key], b.quote?.[key], direction) || alphabetical;
  });

  if (focusedRow) {
    const index = sortedRows.findIndex(row => row.symbol === focusedRow.symbol);
    if (index >= 0 && index !== focusedRow.index) sortedRows.splice(focusedRow.index, 0, ...sortedRows.splice(index, 1));
  }

  function sortBy(key: SortKey) {
    setFocusedRow(undefined);
    setSort(previous => ({
      key, ascending: previous.key === key ? !previous.ascending : key === 'symbol' || key === 'marketState',
    }));
  }

  const hasAnyDelayed = sortedRows.some(row => row.status && row.status !== 'Live');

  return (
    <>
    <div className="flex items-center justify-between gap-2 border-y border-border/60 bg-muted/20 px-3 py-1.5 text-[11px] text-muted-foreground">
      <span className="truncate">
        {sortedRows.length} {sortedRows.length === 1 ? 'symbol' : 'symbols'}
        {hasAnyDelayed && !extraColumns ? ' · Last known' : ''}
      </span>
      <label className="flex shrink-0 cursor-pointer items-center gap-1.5 hover:text-foreground">
        <input
          type="checkbox"
          className="h-3.5 w-3.5 accent-primary"
          checked={extraColumns}
          onChange={event => {
            setExtraColumns(event.target.checked);
            if (!event.target.checked && additionalColumn(sort.key)) setSort({ key: 'symbol', ascending: true });
          }}
        />
        <span>Columns</span>
      </label>
    </div>
    <p role="status" className="sr-only">
      Sorted by {COLUMNS.find(column => column.key === sort.key)?.title}, {sort.ascending ? 'ascending' : 'descending'}
    </p>
    <div className="chart-watchlist-table overflow-auto" tabIndex={0} role="region" aria-label="Watchlist quotes, horizontally scrollable">
      {!extraColumns ? (
        <table className="w-full table-fixed text-left text-xs" aria-label="Chart watchlist">
          <thead className="sticky top-0 z-10 border-b border-border bg-card/95 backdrop-blur-sm">
            <tr className="text-[11px] text-muted-foreground">
              <th scope="col" aria-sort={sort.key === 'symbol' ? (sort.ascending ? 'ascending' : 'descending') : undefined} className="w-[46%] p-0 font-medium">
                <button type="button" className="flex w-full items-center gap-1 px-3 py-2 text-left hover:text-foreground focus-visible:outline focus-visible:outline-primary"
                  onClick={() => sortBy('symbol')}>
                  <span>Symbol</span>
                  <span className="text-[10px]" aria-hidden="true">{sort.key === 'symbol' ? (sort.ascending ? '↑' : '↓') : ''}</span>
                </button>
              </th>
              <th scope="col" aria-sort={sort.key === 'price' || sort.key === 'changePercent' ? (sort.ascending ? 'ascending' : 'descending') : undefined} className="w-[42%] p-0 text-right font-medium">
                <div className="flex items-center justify-end gap-1 pr-1">
                  <button type="button" className="py-2 pl-1 hover:text-foreground focus-visible:outline focus-visible:outline-primary"
                    onClick={() => sortBy('price')}>
                    Last{sort.key === 'price' ? (sort.ascending ? ' ↑' : ' ↓') : ''}
                  </button>
                  <span aria-hidden="true">/</span>
                  <button type="button" className="py-2 pr-1 hover:text-foreground focus-visible:outline focus-visible:outline-primary"
                    onClick={() => sortBy('changePercent')}>
                    Chg%{sort.key === 'changePercent' ? (sort.ascending ? ' ↑' : ' ↓') : ''}
                  </button>
                </div>
              </th>
              <th scope="col" className="w-[12%] p-0" aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {sortedRows.map(({ symbol, name, quote, status }, index) => {
              const selected = chartInstrumentKey(symbol) === chartInstrumentKey(selectedSymbol);
              const displaySym = formatStockSymbol(symbol);
              const displayName = name ? formatStockSymbol(name) : '';
              const showSubName = Boolean(displayName) && displayName.toUpperCase() !== displaySym.toUpperCase();
              const isUp = quote ? quote.change >= 0 : false;
              const changeColor = quote ? (isUp ? 'text-bullish' : 'text-bearish') : 'text-muted-foreground';
              const badgeBg = quote ? (isUp ? 'bg-bullish/15 text-bullish' : 'bg-bearish/15 text-bearish') : 'text-muted-foreground';
              return (
                <tr key={symbol}
                  onFocus={() => setFocusedRow({ symbol, index })}
                  onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setFocusedRow(undefined); }}
                  className={cn(
                    'border-b border-border/40 transition-colors hover:bg-muted/40',
                    selected && 'bg-primary/10 shadow-[inset_2px_0_0_var(--color-primary)]',
                  )}>
                  <th scope="row" className="p-0 font-normal">
                    <button type="button"
                      title={`${displaySym}${showSubName ? ` — ${displayName}` : ''} (${status})`}
                      aria-current={selected ? 'true' : undefined}
                      onClick={() => onSelect(symbol)}
                      className="block w-full truncate px-3 py-2 text-left focus-visible:outline focus-visible:outline-primary">
                      <span className="block truncate font-mono text-[12px] font-semibold leading-tight text-foreground">{displaySym}</span>
                      {showSubName && (
                        <span className="mt-0.5 block truncate text-[10px] leading-tight text-muted-foreground">{displayName}</span>
                      )}
                    </button>
                  </th>
                  <td className="p-0 text-right align-middle">
                    <button type="button" onClick={() => onSelect(symbol)}
                      className="block w-full px-1 py-2 text-right focus-visible:outline focus-visible:outline-primary">
                      <span className="block font-mono text-[12px] font-medium leading-tight tabular-nums text-foreground">
                        {formatQuotePrice(quote?.price)}
                      </span>
                      <span className={cn('mt-0.5 inline-block rounded px-1 py-0.5 font-mono text-[10px] font-medium leading-none tabular-nums', badgeBg, !quote && changeColor)}>
                        {formatQuoteChange(quote?.changePercent)}
                      </span>
                    </button>
                  </td>
                  <td className="relative p-0 text-center align-middle">
                    <details className="inline-block text-left">
                      <summary aria-label={`Actions for ${displaySym}`}
                        className="cursor-pointer list-none rounded px-1.5 py-2 text-base leading-none text-muted-foreground hover:bg-muted hover:text-foreground">
                        ⋮
                      </summary>
                      <div className="absolute right-1 z-20 mt-0.5 flex min-w-[110px] flex-col rounded-md border border-border bg-card p-1 shadow-lg">
                        <Button size="sm" variant="ghost" className="h-7 justify-start text-xs" aria-label={`Details for ${displaySym}`} onClick={() => onDetails(symbol)}>Details</Button>
                        <Button size="sm" variant="ghost" className="h-7 justify-start text-xs" aria-label={`Create alert for ${displaySym}`} disabled={!canAlert} onClick={() => onAlert(symbol, quote?.price ?? 0)}>Alert</Button>
                        {onRemove && <Button size="sm" variant="ghost" className="h-7 justify-start text-xs text-destructive hover:text-destructive" aria-label={`Remove ${displaySym} from watchlist`} disabled={removeDisabled} onClick={() => onRemove(symbol)}>Remove</Button>}
                      </div>
                    </details>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <table className="w-full min-w-max text-left text-xs" aria-label="Chart watchlist">
          <thead className="sticky top-0 z-10 border-b border-border bg-card">
            <tr>
              {COLUMNS.map(({ key, title }) => (
                <th key={key} scope="col" aria-sort={sort.key === key ? (sort.ascending ? 'ascending' : 'descending') : undefined}
                  className={cn('p-0 font-semibold', key !== 'symbol' && key !== 'marketState' && 'text-right')}>
                  <button type="button" className="whitespace-nowrap px-2 py-2 hover:bg-muted focus-visible:outline focus-visible:outline-primary"
                    title={key === 'marketState' ? 'Sort by session and quote status' : undefined}
                    onClick={() => sortBy(key)}>
                    {title}<span className="ml-1 inline-block w-3" aria-hidden="true">{sort.key === key ? sort.ascending ? '↑' : '↓' : ''}</span>
                  </button>
                </th>
              ))}
              <th scope="col" className="px-2" aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {sortedRows.map(({ symbol, name, quote, status, exchange, session }, index) => {
              const selected = chartInstrumentKey(symbol) === chartInstrumentKey(selectedSymbol);
              const displaySym = formatStockSymbol(symbol);
              const displayName = name ? formatStockSymbol(name) : '';
              const showSubName = Boolean(displayName) && displayName.toUpperCase() !== displaySym.toUpperCase();
              const changeColor = quote ? quote.change >= 0 ? 'text-bullish' : 'text-bearish' : 'text-muted-foreground';
              return (
                <tr key={symbol} onFocus={() => setFocusedRow({ symbol, index })}
                  onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setFocusedRow(undefined); }}
                  className={cn('border-b border-border/50 hover:bg-muted/40', selected && 'bg-primary/10')}>
                  <th scope="row" className="px-2 py-1.5 font-normal">
                    <button type="button" className="text-left focus-visible:outline focus-visible:outline-primary"
                      aria-current={selected ? 'true' : undefined} onClick={() => onSelect(symbol)}>
                      <span className="block font-mono font-semibold">{displaySym}</span>
                      <span className="block text-[10px] text-muted-foreground">{status}</span>
                      {showSubName && <span className="block max-w-36 truncate text-[10px] text-muted-foreground" title={displayName}>{displayName}</span>}
                    </button>
                  </th>
                  <td className="whitespace-nowrap px-2 text-right font-mono tabular-nums">{formatQuotePrice(quote?.price)}</td>
                  <td className={cn('whitespace-nowrap px-2 text-right font-mono tabular-nums', changeColor)}>
                    {quote && quote.change > 0 ? '+' : ''}{formatQuotePrice(quote?.change)}
                  </td>
                  <td className={cn('whitespace-nowrap px-2 text-right font-mono tabular-nums', changeColor)}>{formatQuoteChange(quote?.changePercent)}</td>
                  <td className="whitespace-nowrap px-2 text-right font-mono tabular-nums">
                    {typeof quote?.volume === 'number' && Number.isFinite(quote.volume) ? VOLUME_FORMAT.format(quote.volume) : '—'}
                  </td>
                  <td className="whitespace-nowrap px-2">
                    <span className={session === 'Market open' ? 'text-bullish' : 'text-muted-foreground'}>{exchange} · {session}</span>
                    {quote && <div className="text-[10px] text-muted-foreground">
                      <span className="block">Trade <FeedTime value={quote.tradeTimestamp} /></span>
                      {quote.receivedAt !== undefined && <span className="block">Received <FeedTime value={new Date(quote.receivedAt).toISOString()} /></span>}
                    </div>}
                  </td>
                  <td className="whitespace-nowrap px-1">
                    <details>
                      <summary aria-label={`Actions for ${displaySym}`} className="cursor-pointer px-2 py-2">More</summary>
                      <div className="flex flex-col items-start">
                        <Button size="sm" variant="ghost" aria-label={`Details for ${displaySym}`} onClick={() => onDetails(symbol)}>Details</Button>
                        <Button size="sm" variant="ghost" aria-label={`Create alert for ${displaySym}`} disabled={!canAlert} onClick={() => onAlert(symbol, quote?.price ?? 0)}>Alert</Button>
                        {onRemove && <Button size="sm" variant="ghost" aria-label={`Remove ${displaySym} from watchlist`} disabled={removeDisabled} onClick={() => onRemove(symbol)}>Remove</Button>}
                      </div>
                    </details>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
    </>
  );
}
