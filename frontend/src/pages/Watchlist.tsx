import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Bookmark, RefreshCw } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { LivePrice } from '@/components/ui/LivePrice';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { FeedTime } from '@/features/feeds/FeedEntry';
import { ResearchTableRegion } from '@/features/research/researchTable';
import '@/features/research/research.css';
import { formatStockSymbol } from '@/lib/stockSymbol';

interface Stock {
  symbol: string;
  name: string;
}

interface Note {
  id: number;
  symbol: string;
  note: string;
  created_at: string;
}

interface AlertRule {
  id: string;
  symbol: string;
  label: string;
  type: string;
  price?: number;
  paused?: boolean;
  rung?: boolean;
}

const LIST = ['saved-watchlist'] as const;
const NOTES = ['watchlist-notes'] as const;
const ALERTS = ['watchlist-alert-rules'] as const;

function nseKey(symbol: string) {
  return symbol.trim().toUpperCase().replace(/\.NS$/, '');
}

function errorText(error: Error) {
  if (error instanceof ApiError) {
    const detail = (error.details as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Could not complete this request. Try again.';
}

export function Watchlist() {
  const client = useQueryClient();
  const [filter, setFilter] = useState('');
  const [lookup, setLookup] = useState('');
  const [term, setTerm] = useState('');
  const [selected, setSelected] = useState<string>();
  const [confirmRemove, setConfirmRemove] = useState<string>();
  const [syncMessage, setSyncMessage] = useState('');

  const saved = useQuery({
    queryKey: LIST,
    queryFn: ({ signal }) => api.get<{ watchlist: Stock[] }>('/watchlist', { signal, params: { include_quotes: false } }),
    retry: false,
  });
  const rows = saved.data?.watchlist ?? [];
  const quotes = useLiveQuotes(rows.map(row => row.symbol));
  const allStocks = useQuery({
    queryKey: ['watchlist-all-stocks'],
    queryFn: ({ signal }) => api.get<Stock[]>('/api/stocks', { signal }),
    enabled: Boolean(saved.data),
    staleTime: 5 * 60_000,
    retry: false,
  });
  const results = useQuery({
    queryKey: ['watchlist-symbol-search', term],
    queryFn: ({ signal }) => api.get<Stock[]>('/stocks/search', { signal, params: { query: term } }),
    enabled: Boolean(term) && Boolean(saved.data), retry: false,
  });
  const notes = useQuery({
    queryKey: NOTES,
    queryFn: ({ signal }) => api.get<{ notes: Note[] }>('/features/notes', { signal }),
    enabled: Boolean(selected), retry: false,
  });
  const alerts = useQuery({
    queryKey: ALERTS,
    queryFn: ({ signal }) => api.get<{ rules: AlertRule[] }>('/alerts/rules', { signal }),
    enabled: Boolean(selected), retry: false,
  });
  const signals = useQuery({
    queryKey: ['signals', 'daily'],
    queryFn: ({ signal }) => api.get<{
      session_date: string;
      signals: Array<{ symbol: string; indicator: string; type: string }>;
    }>('/signals/daily', { signal, timeout: 45_000 }),
    enabled: rows.length > 0, staleTime: 60_000, refetchInterval: 300_000, retry: false,
  });
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{
      labels: Record<string, string>;
      stocks: Array<{ symbol: string; ltp: number | null; change_percent: number | null; indicators: string[]; video_watch: boolean }>;
    }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
  const eligibleByKey = new Map(
    (eligible.data?.stocks ?? []).map(item => [nseKey(item.symbol), item]),
  );
  const videoStocks = (eligible.data?.stocks ?? []).filter(item => item.video_watch);
  const eligibleLabels = eligible.data?.labels ?? {};

  const add = useMutation({
    mutationFn: (stock: Stock) => api.post('/watchlist', stock),
    onSuccess: () => {
      setTerm('');
      setLookup('');
      return client.invalidateQueries({ queryKey: LIST });
    },
  });
  const remove = useMutation({
    mutationFn: (symbol: string) => api.delete(`/watchlist/${encodeURIComponent(symbol)}`),
    onSuccess: (_, symbol) => {
      if (selected === symbol) setSelected(undefined);
      setConfirmRemove(undefined);
      return client.invalidateQueries({ queryKey: LIST });
    },
  });
  const syncNifty = useMutation({
    mutationFn: () => api.post<{ added_count: number; total_watchlist: number; source: string }>('/portfolio/watchlist/sync-nifty50'),
    onSuccess: data => {
      setSyncMessage(data.added_count > 0
        ? `Added ${data.added_count} NIFTY 50 stocks (${data.source}). Total: ${data.total_watchlist}.`
        : `All NIFTY 50 stocks already saved (${data.source}).`);
      return client.invalidateQueries({ queryKey: LIST });
    },
  });
  const note = useMutation({
    mutationFn: (input: { symbol: string; note: string }) => api.post('/features/notes', input),
    onSuccess: () => client.invalidateQueries({ queryKey: NOTES }),
  });
  const alert = useMutation({
    mutationFn: (input: { symbol: string; type: string; price: number }) => api.post('/alerts/rules', input),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ALERTS }),
        client.invalidateQueries({ queryKey: ['chart-alert-rules'] }),
      ]);
    },
  });

  const active = rows.find(row => row.symbol === selected);
  const matching = (symbol: string) => active && nseKey(symbol) === nseKey(active.symbol);
  const filtered = rows.filter(row => `${row.symbol} ${row.name}`.toLowerCase().includes(filter.trim().toLowerCase()));
  const protectedFeed = saved.error instanceof ApiError && saved.error.status === 401;
  const gainersCount = rows.filter(row => (quotes.data?.[row.symbol.toUpperCase()]?.changePercent ?? 0) > 0).length;
  const losersCount = rows.filter(row => (quotes.data?.[row.symbol.toUpperCase()]?.changePercent ?? 0) < 0).length;
  const setupCount = rows.filter(row => (eligibleByKey.get(nseKey(row.symbol))?.indicators.length ?? 0) > 0).length;

  return (
    <div className="research-workspace space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="flex items-center gap-2 text-2xl font-bold">
            <Bookmark className="h-6 w-6 text-primary" aria-hidden="true" /> Watchlist
          </h1>
          {rows.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="rounded-full bg-muted px-2.5 py-0.5 font-medium text-foreground">Saved {rows.length}</span>
              <span className="rounded-full bg-success/10 px-2.5 py-0.5 font-medium text-bullish">Gainers {gainersCount}</span>
              <span className="rounded-full bg-destructive/10 px-2.5 py-0.5 font-medium text-bearish">Losers {losersCount}</span>
              <span className="rounded-full bg-primary/10 px-2.5 py-0.5 font-medium text-primary">With Setups {setupCount}</span>
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!protectedFeed && (
            <Button variant="outline" size="sm" disabled={syncNifty.isPending} onClick={() => syncNifty.mutate()}>
              {syncNifty.isPending ? 'Syncing…' : 'Sync NIFTY 50'}
            </Button>
          )}
          <Button variant="outline" size="sm" disabled={saved.isFetching} onClick={() => {
          void saved.refetch();
          if (rows.length) {
            void quotes.refetch();
            void signals.refetch();
          }
          if (selected) {
            void notes.refetch();
            void alerts.refetch();
          }
        }}>
          <RefreshCw className="h-4 w-4" aria-hidden="true" /> Refresh
        </Button>
        </div>
      </div>
      {syncMessage && <p role="status" className="text-xs text-muted-foreground">{syncMessage}</p>}
      <div className="text-sm text-muted-foreground" role="status">
        {protectedFeed ? <span>
          Connect your StockPulse API key in <Link className="underline" to="/paper-trading/auto-trade">Paper Trading → Auto Trade</Link>.
        </span> : saved.isError ? 'Could not load the saved watchlist.'
          : saved.isPending ? 'Loading saved watchlist…' : `${rows.length} saved stocks`}
        {rows.length > 0 && quotes.isError && <p>Market quotes unavailable.</p>}
        {rows.length > 0 && signals.isError && <p>Daily signals unavailable.</p>}
        {signals.data && <p>Daily technical signals · Session {signals.data.session_date}</p>}
      </div>
      {videoStocks.length > 0 && (
        <Card className="card-dashboard">
          <CardBody className="space-y-2 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-foreground">From Strategy Lab Videos</h2>
              <span className="text-xs text-muted-foreground">Auto-watched by Paper Auto-Trade</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {videoStocks.map(item => {
                const alreadySaved = rows.some(row => nseKey(row.symbol) === nseKey(item.symbol));
                return (
                  <div key={item.symbol} className="flex items-center gap-2 rounded-md border border-border bg-muted/30 px-3 py-1.5 text-xs">
                    <span className="font-mono font-semibold text-foreground">{formatStockSymbol(item.symbol)}</span>
                    {item.ltp !== null && <span className="font-mono text-muted-foreground">{formatQuotePrice(item.ltp)}</span>}
                    <Button size="sm" variant="ghost" asChild>
                      <Link to={`/chart?symbol=${encodeURIComponent(item.symbol)}`}>Chart</Link>
                    </Button>
                    {!protectedFeed && saved.data && !alreadySaved && (
                      <Button size="sm" variant="outline" disabled={add.isPending}
                        onClick={() => add.mutate({ symbol: `${item.symbol}.NS`, name: item.symbol })}>
                        + Save
                      </Button>
                    )}
                    {alreadySaved && <span className="text-[11px] text-success">Saved</span>}
                  </div>
                );
              })}
            </div>
          </CardBody>
        </Card>
      )}
      {saved.data && !protectedFeed && <Card className="card-dashboard">
        <CardBody className="space-y-4 p-4">
          <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
            event.preventDefault();
            const next = lookup.trim();
            if (next === term) void results.refetch();
            else setTerm(next);
          }}>
            <label className="flex flex-col gap-1 text-sm">Find a stock to add
              <Input value={lookup} placeholder="Type symbol or name…" onChange={event => setLookup(event.target.value)} maxLength={60} />
            </label>
            <Button type="submit" disabled={!lookup.trim() || results.isFetching}>Search</Button>
          </form>
          {(() => {
            const q = lookup.trim().toLowerCase();
            if (term && q === term.toLowerCase()) {
              return results.isPending ? <p role="status">Searching…</p> : results.isError
                ? <p role="alert">Stock search unavailable.</p> : results.data?.length
                  ? <ul className="divide-y divide-border">
                    {results.data.map(stock => <li key={stock.symbol} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                      <span><strong>{formatStockSymbol(stock.symbol)}</strong> · {stock.name}</span>
                      <Button size="sm" variant="outline" disabled={add.isPending || rows.some(row => nseKey(row.symbol) === nseKey(stock.symbol))}
                        onClick={() => add.mutate(stock)}>Add {formatStockSymbol(stock.symbol)}</Button>
                    </li>)}
                  </ul> : <p>No stocks match that search.</p>;
            }
            const pool = (Array.isArray(allStocks.data) ? allStocks.data : []).filter(stock => !rows.some(row => nseKey(row.symbol) === nseKey(stock.symbol)));
            const suggestions = (q
              ? pool.filter(stock => `${stock.symbol} ${stock.name ?? ''}`.toLowerCase().includes(q))
              : pool
            ).slice(0, 8);
            if (!suggestions.length) return q ? <p className="text-xs text-muted-foreground">No matching stocks found — press Search to query all stocks.</p> : null;
            return (
              <div className="space-y-1.5">
                <p className="text-xs text-muted-foreground">{q ? `Matches for "${lookup.trim()}"` : 'Quick add stocks'}</p>
                <div className="flex flex-wrap gap-1.5">
                  {suggestions.map(stock => (
                    <Button
                      key={stock.symbol}
                      size="sm"
                      variant="outline"
                      disabled={add.isPending}
                      onClick={() => add.mutate({ symbol: stock.symbol, name: stock.name || formatStockSymbol(stock.symbol) })}
                    >
                      + {formatStockSymbol(stock.symbol)}
                    </Button>
                  ))}
                </div>
              </div>
            );
          })()}
          {(add.error ?? remove.error) && <p role="alert" className="text-sm text-warning">
            {errorText((add.error ?? remove.error)!)}
          </p>}
          {!rows.length && <p className="text-sm text-muted-foreground">Your watchlist is empty.</p>}
          {rows.length > 0 && <>
            <label className="flex max-w-xs flex-col gap-1 text-sm">Filter saved stocks
              <Input value={filter} onChange={event => setFilter(event.target.value)} />
            </label>
            {!filtered.length ? <p className="text-sm text-muted-foreground">No saved stocks match that filter.</p>
              : <ResearchTableRegion label="Saved watchlist">
                <table className="w-full text-sm">
                  <thead><tr className="border-b border-border bg-muted/30">
                    {['Stock', 'Last price', 'Change', 'Setups', 'Last trade', 'Daily signals', 'Actions'].map(name =>
                      <th key={name} scope="col" className="px-3 py-2 text-left">{name}</th>)}
                  </tr></thead>
                  <tbody className="divide-y divide-border">
                    {filtered.map(row => {
                      const quote = quotes.data?.[row.symbol.toUpperCase()];
                      const labels = signals.data?.signals.filter(signal => nseKey(signal.symbol) === nseKey(row.symbol))
                        .map(signal => `${signal.type} · ${signal.indicator}`) ?? [];
                      const setupInfo = eligibleByKey.get(nseKey(row.symbol));
                      const chg = quote?.changePercent;
                      return <tr key={row.symbol}>
                        <td className="px-3 py-2"><strong>{formatStockSymbol(row.symbol)}</strong><p>{row.name}</p></td>
                        <td className="px-3 py-2 tabular-nums"><LivePrice value={quote?.price} /></td>
                        <td className={`px-3 py-2 tabular-nums font-medium ${chg !== undefined ? (chg >= 0 ? 'text-bullish' : 'text-bearish') : ''}`}>{formatQuoteChange(chg)}</td>
                        <td className="px-3 py-2">
                          {setupInfo && setupInfo.indicators.length > 0 ? (
                            <div className="flex flex-wrap gap-1">
                              {setupInfo.indicators.slice(0, 3).map(tag => (
                                <span key={tag} className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                                  {eligibleLabels[tag] ?? tag}
                                </span>
                              ))}
                            </div>
                          ) : '—'}
                        </td>
                        <td className="px-3 py-2">{quote?.tradeTimestamp ? <FeedTime value={quote.tradeTimestamp} /> : '—'}</td>
                        <td className="px-3 py-2">{labels.join(', ') || '—'}</td>
                        <td className="px-3 py-2">
                          <div className="flex flex-wrap gap-1">
                            <Button size="sm" variant="ghost" asChild><Link to={`/chart?symbol=${encodeURIComponent(row.symbol)}`}>Chart</Link></Button>
                            <Button size="sm" variant="outline" onClick={() => {
                              setSelected(selected === row.symbol ? undefined : row.symbol);
                              note.reset();
                              alert.reset();
                            }} aria-expanded={selected === row.symbol}>Notes and alerts</Button>
                            {confirmRemove === row.symbol ? (
                              <>
                                <Button size="sm" variant="primary" disabled={remove.isPending}
                                  onClick={() => remove.mutate(row.symbol)}
                                  aria-label="Confirm removal">Confirm removal</Button>
                                <Button size="sm" variant="ghost" onClick={() => setConfirmRemove(undefined)}>Cancel</Button>
                              </>
                            ) : (
                              <Button size="sm" variant="ghost" disabled={remove.isPending}
                                onClick={() => setConfirmRemove(row.symbol)}
                                aria-label={`Remove ${formatStockSymbol(row.symbol)}`}>Remove</Button>
                            )}
                          </div>
                        </td>
                      </tr>;
                    })}
                  </tbody>
                </table>
              </ResearchTableRegion>}
          </>}
        </CardBody>
      </Card>}

      {active && !protectedFeed && <Card key={active.symbol} className="card-dashboard">
        <CardHeader className="px-4 pb-2"><CardTitle>{formatStockSymbol(active.symbol)} notes and alerts</CardTitle></CardHeader>
        <CardBody className="grid gap-6 px-4 pb-4 md:grid-cols-2">
          <section className="space-y-3" aria-label="Stock notes">
            <h3 className="text-sm font-semibold">Notes</h3>
            {notes.isError ? <p role="alert">Notes unavailable.</p> : notes.isPending ? <p>Loading notes…</p>
              : notes.data?.notes.some(row => matching(row.symbol)) ? <ul className="divide-y divide-border">
                {notes.data.notes.filter(row => matching(row.symbol)).map(row =>
                  <li key={`${row.symbol}-${row.id}`} className="py-2 text-sm">{row.note}</li>)}
              </ul> : <p>No saved notes for this stock.</p>}
            <form className="space-y-2" onSubmit={event => {
              event.preventDefault();
              const form = event.currentTarget;
              const text = String(new FormData(form).get('note') ?? '').trim();
              if (text) note.mutate({ symbol: active.symbol, note: text }, { onSuccess: () => form.reset() });
            }}>
              <label className="flex flex-col gap-1 text-sm">New note
                <Input name="note" required maxLength={2000} />
              </label>
              <Button type="submit" size="sm" disabled={note.isPending}>Save note</Button>
            </form>
            {note.error && <p role="alert">{errorText(note.error)}</p>}
          </section>
          <section className="space-y-3" aria-label="Price alerts">
            <h3 className="text-sm font-semibold">Alert rules</h3>
            {alerts.isError ? <p role="alert">Alert rules unavailable.</p> : alerts.isPending ? <p>Loading alert rules…</p>
              : alerts.data?.rules.some(row => matching(row.symbol)) ? <ul className="divide-y divide-border">
                {alerts.data.rules.filter(row => matching(row.symbol)).map(row => <li key={row.id} className="py-2 text-sm">
                  {row.label} · {formatQuotePrice(row.price)} · {row.paused ? 'Paused' : row.rung ? 'Triggered' : 'Armed'}
                </li>)}
              </ul> : <p>No saved rules for this stock.</p>}
            <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
              event.preventDefault();
              const form = event.currentTarget;
              const fields = new FormData(form);
              const price = Number(fields.get('price'));
              if (Number.isFinite(price) && price > 0) alert.mutate({
                symbol: active.symbol, type: String(fields.get('type')), price,
              }, { onSuccess: () => form.reset() });
            }}>
              <label className="flex flex-col gap-1 text-sm">Condition
                <select name="type" className="rounded border border-border bg-background px-3 py-2">
                  <option value="above">Price above</option><option value="below">Price below</option>
                </select>
              </label>
              <label className="flex flex-col gap-1 text-sm">Threshold (₹)
                <Input name="price" type="number" min="0.01" step="0.01" required />
              </label>
              <Button type="submit" size="sm" disabled={alert.isPending}>Create alert</Button>
            </form>
            {alert.error && <p role="alert">{errorText(alert.error)}</p>}
          </section>
        </CardBody>
      </Card>}
    </div>
  );
}

export default Watchlist;
