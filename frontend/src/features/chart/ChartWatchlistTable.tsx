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

  return (
    <>
    <label className="flex items-center gap-2 px-2 py-1 text-xs text-muted-foreground">
      <input type="checkbox" checked={extraColumns} onChange={event => {
        setExtraColumns(event.target.checked);
        if (!event.target.checked && additionalColumn(sort.key)) setSort({ key: 'symbol', ascending: true });
      }} />
      Extra columns
    </label>
    <p role="status" className="sr-only">
      Sorted by {COLUMNS.find(column => column.key === sort.key)?.title}, {sort.ascending ? 'ascending' : 'descending'}
    </p>
    <div className="chart-watchlist-table overflow-auto" tabIndex={0} role="region" aria-label="Watchlist quotes, horizontally scrollable">
      <table className="w-full min-w-max text-left text-xs" aria-label="Chart watchlist">
        <thead className="sticky top-0 z-10 border-b border-border bg-card">
          <tr>
            {COLUMNS.filter(({ key }) => extraColumns || !additionalColumn(key)).map(({ key, title }) => (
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
            const changeColor = quote ? quote.change >= 0 ? 'text-bullish' : 'text-bearish' : 'text-muted-foreground';
            return (
              <tr key={symbol} onFocus={() => setFocusedRow({ symbol, index })}
                onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setFocusedRow(undefined); }}
                className={cn('border-b border-border/50 hover:bg-muted/40', selected && 'bg-primary/10')}>
                <th scope="row" className="px-2 py-1 font-normal">
                  <button type="button" className="text-left focus-visible:outline focus-visible:outline-primary"
                    aria-current={selected ? 'true' : undefined} onClick={() => onSelect(symbol)}>
                    <span className="block font-mono font-semibold">{formatStockSymbol(symbol)}</span>
                    <span className="block text-muted-foreground">{status}</span>
                  {name && <span className="block max-w-36 truncate text-muted-foreground" title={formatStockSymbol(name)}>{formatStockSymbol(name)}</span>}
                  </button>
                </th>
                <td className="whitespace-nowrap px-2 text-right font-mono tabular-nums">{formatQuotePrice(quote?.price)}</td>
                {extraColumns && <td className={cn('whitespace-nowrap px-2 text-right font-mono tabular-nums', changeColor)}>
                  {quote && quote.change > 0 ? '+' : ''}{formatQuotePrice(quote?.change)}
                </td>}
                <td className={cn('whitespace-nowrap px-2 text-right font-mono tabular-nums', changeColor)}>{formatQuoteChange(quote?.changePercent)}</td>
                {extraColumns && <td className="whitespace-nowrap px-2 text-right font-mono tabular-nums">
                  {typeof quote?.volume === 'number' && Number.isFinite(quote.volume) ? VOLUME_FORMAT.format(quote.volume) : '—'}
                </td>}
                {extraColumns && <td className="whitespace-nowrap px-2">
                  <span className={session === 'Market open' ? 'text-bullish' : 'text-muted-foreground'}>{exchange} · {session}</span>
                  {quote && <div className="text-muted-foreground">
                    <span className="block">Trade <FeedTime value={quote.tradeTimestamp} /></span>
                    {quote.receivedAt !== undefined && <span className="block">Received <FeedTime value={new Date(quote.receivedAt).toISOString()} /></span>}
                  </div>}
                </td>}
                <td className="whitespace-nowrap px-1">
                  <details>
                    <summary aria-label={`Actions for ${formatStockSymbol(symbol)}`} className="cursor-pointer px-2 py-2">More</summary>
                    <div className="flex flex-col items-start">
                  <Button size="sm" variant="ghost" aria-label={`Details for ${formatStockSymbol(symbol)}`} onClick={() => onDetails(symbol)}>Details</Button>
                  <Button size="sm" variant="ghost" aria-label={`Create alert for ${formatStockSymbol(symbol)}`} disabled={!canAlert} onClick={() => onAlert(symbol, quote?.price ?? 0)}>Alert</Button>
                  {onRemove && <Button size="sm" variant="ghost" aria-label={`Remove ${formatStockSymbol(symbol)} from watchlist`} disabled={removeDisabled} onClick={() => onRemove(symbol)}>Remove</Button>}
                    </div>
                  </details>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
    </>
  );
}
