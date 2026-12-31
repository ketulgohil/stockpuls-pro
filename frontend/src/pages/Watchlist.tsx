import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Bookmark, Check, Layers, Pencil, Plus, RefreshCw, Search, Trash2, TrendingUp, StickyNote, Bell, X } from 'lucide-react';
import { api, ApiError } from '@/api/client';
import { formatQuoteChange, formatQuotePrice, useLiveQuotes } from '@/api/liveQuotes';
import { LivePrice } from '@/components/ui/LivePrice';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { FeedTime } from '@/features/feeds/FeedEntry';
import { cn } from '@/components/ui/cn';
import { formatStockSymbol } from '@/lib/stockSymbol';

interface Stock {
  symbol: string;
  name: string;
}

interface ChartWatchlistGroup {
  id: string;
  name: string;
  symbols: string[];
}

interface ChartWorkspaceResponse {
  status: string;
  workspace: {
    groups?: ChartWatchlistGroup[];
    [key: string]: unknown;
  } | null;
}

interface DisplayRow extends Stock {
  groups: string[];
  isSaved: boolean;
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
const CHART_WS = ['chart-workspace-watchlists'] as const;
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
  const [activeTab, setActiveTab] = useState<string>('all');
  const [filter, setFilter] = useState('');
  const [lookup, setLookup] = useState('');
  const [term, setTerm] = useState('');
  const [selected, setSelected] = useState<string>();
  const [confirmRemove, setConfirmRemove] = useState<string>();
  const [syncMessage, setSyncMessage] = useState('');
  const [creatingGroup, setCreatingGroup] = useState(false);
  const [newGroupName, setNewGroupName] = useState('');
  const [renamingGroup, setRenamingGroup] = useState(false);
  const [renameGroupValue, setRenameGroupValue] = useState('');
  const [confirmDeleteGroup, setConfirmDeleteGroup] = useState(false);

  const saved = useQuery({
    queryKey: LIST,
    queryFn: ({ signal }) => api.get<{ watchlist: Stock[] }>('/watchlist', { signal, params: { include_quotes: false } }),
    retry: false,
  });

  const chartWorkspace = useQuery({
    queryKey: CHART_WS,
    queryFn: ({ signal }) => api.get<ChartWorkspaceResponse>('/chart/workspace', { signal }),
    staleTime: 30_000,
    retry: false,
  });

  const savedRows = useMemo(() => saved.data?.watchlist ?? [], [saved.data]);
  const chartGroups = useMemo<ChartWatchlistGroup[]>(
    () => (Array.isArray(chartWorkspace.data?.workspace?.groups) ? chartWorkspace.data!.workspace!.groups! : []),
    [chartWorkspace.data],
  );

  // Build unified lookup of all stocks across Saved + all Live Chart watchlists
  const allRows = useMemo<DisplayRow[]>(() => {
    const byKey = new Map<string, DisplayRow>();
    for (const row of savedRows) {
      const key = nseKey(row.symbol);
      byKey.set(key, {
        symbol: row.symbol,
        name: row.name || formatStockSymbol(row.symbol),
        groups: [],
        isSaved: true,
      });
    }
    for (const group of chartGroups) {
      for (const sym of group.symbols ?? []) {
        const key = nseKey(sym);
        const existing = byKey.get(key);
        if (existing) {
          if (!existing.groups.includes(group.name)) existing.groups.push(group.name);
        } else {
          byKey.set(key, {
            symbol: sym,
            name: formatStockSymbol(sym),
            groups: [group.name],
            isSaved: false,
          });
        }
      }
    }
    return Array.from(byKey.values());
  }, [savedRows, chartGroups]);

  const activeGroup = chartGroups.find(g => g.id === activeTab);

  // Rows belonging to the currently selected tab
  const tabRows = useMemo<DisplayRow[]>(() => {
    if (activeTab === 'all') return allRows;
    if (activeTab === 'saved') return allRows.filter(r => r.isSaved);
    if (activeGroup) {
      const allowed = new Set((activeGroup.symbols ?? []).map(nseKey));
      return allRows.filter(r => allowed.has(nseKey(r.symbol)));
    }
    return allRows;
  }, [activeTab, activeGroup, allRows]);

  const allSymbols = useMemo(() => allRows.map(r => r.symbol), [allRows]);
  const quotes = useLiveQuotes(allSymbols);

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
    enabled: Boolean(term) && Boolean(saved.data),
    retry: false,
  });

  const notes = useQuery({
    queryKey: NOTES,
    queryFn: ({ signal }) => api.get<{ notes: Note[] }>('/features/notes', { signal }),
    enabled: Boolean(selected),
    retry: false,
  });

  const alerts = useQuery({
    queryKey: ALERTS,
    queryFn: ({ signal }) => api.get<{ rules: AlertRule[] }>('/alerts/rules', { signal }),
    enabled: Boolean(selected),
    retry: false,
  });

  const signals = useQuery({
    queryKey: ['signals', 'daily'],
    queryFn: ({ signal }) => api.get<{
      session_date: string;
      signals: Array<{ symbol: string; indicator: string; type: string }>;
    }>('/signals/daily', { signal, timeout: 45_000 }),
    enabled: allRows.length > 0,
    staleTime: 60_000,
    refetchInterval: 300_000,
    retry: false,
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

  const eligibleByKey = useMemo(
    () => new Map((eligible.data?.stocks ?? []).map(item => [nseKey(item.symbol), item])),
    [eligible.data],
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

  const saveGroups = useMutation({
    mutationFn: (nextGroups: ChartWatchlistGroup[]) => {
      const ws = chartWorkspace.data?.workspace ?? {};
      return api.put('/chart/workspace', { workspace: { ...ws, groups: nextGroups } });
    },
    onSuccess: () => client.invalidateQueries({ queryKey: CHART_WS }),
  });

  const addToGroup = useMutation({
    mutationFn: ({ groupId, symbol }: { groupId: string; symbol: string }) => {
      const ws = chartWorkspace.data?.workspace ?? {};
      const nextGroups = chartGroups.map(g => {
        if (g.id !== groupId) return g;
        if (g.symbols.some(s => nseKey(s) === nseKey(symbol))) return g;
        return { ...g, symbols: [...g.symbols, symbol] };
      });
      return api.put('/chart/workspace', { workspace: { ...ws, groups: nextGroups } });
    },
    onSuccess: () => {
      setTerm('');
      setLookup('');
      return client.invalidateQueries({ queryKey: CHART_WS });
    },
  });

  const removeFromGroup = useMutation({
    mutationFn: ({ groupId, symbol }: { groupId: string; symbol: string }) => {
      const ws = chartWorkspace.data?.workspace;
      if (!ws) throw new Error('Chart workspace not loaded');
      const nextGroups = chartGroups.map(g =>
        g.id === groupId
          ? { ...g, symbols: g.symbols.filter(s => nseKey(s) !== nseKey(symbol)) }
          : g,
      );
      return api.put('/chart/workspace', { workspace: { ...ws, groups: nextGroups } });
    },
    onSuccess: (_, vars) => {
      if (selected && nseKey(selected) === nseKey(vars.symbol)) setSelected(undefined);
      setConfirmRemove(undefined);
      return client.invalidateQueries({ queryKey: CHART_WS });
    },
  });

  const handleCreateGroup = (e: React.FormEvent) => {
    e.preventDefault();
    const name = newGroupName.trim();
    if (!name) return;
    const id = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `grp-${Date.now()}`;
    saveGroups.mutate(
      [...chartGroups, { id, name, symbols: [] }],
      {
        onSuccess: () => {
          setNewGroupName('');
          setCreatingGroup(false);
          setActiveTab(id);
        },
      },
    );
  };

  const handleRenameGroup = (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeGroup) return;
    const name = renameGroupValue.trim();
    if (!name) return;
    saveGroups.mutate(
      chartGroups.map(g => (g.id === activeGroup.id ? { ...g, name } : g)),
      {
        onSuccess: () => {
          setRenamingGroup(false);
          setRenameGroupValue('');
        },
      },
    );
  };

  const handleDeleteGroup = () => {
    if (!activeGroup) return;
    saveGroups.mutate(
      chartGroups.filter(g => g.id !== activeGroup.id),
      {
        onSuccess: () => {
          setConfirmDeleteGroup(false);
          setRenamingGroup(false);
          setActiveTab('all');
        },
      },
    );
  };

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

  const active = allRows.find(row => row.symbol === selected);
  const matching = (symbol: string) => active && nseKey(symbol) === nseKey(active.symbol);
  const filtered = tabRows.filter(row =>
    `${row.symbol} ${row.name} ${row.groups.join(' ')}`.toLowerCase().includes(filter.trim().toLowerCase()),
  );
  const protectedFeed = saved.error instanceof ApiError && saved.error.status === 401;

  const gainersCount = tabRows.filter(row => (quotes.data?.[row.symbol.toUpperCase()]?.changePercent ?? 0) > 0).length;
  const losersCount = tabRows.filter(row => (quotes.data?.[row.symbol.toUpperCase()]?.changePercent ?? 0) < 0).length;
  const setupCount = tabRows.filter(row => (eligibleByKey.get(nseKey(row.symbol))?.indicators.length ?? 0) > 0).length;
  const isFetchingAny = saved.isFetching || chartWorkspace.isFetching || quotes.isFetching;

  const handleRemove = (row: DisplayRow) => {
    if (activeGroup) {
      removeFromGroup.mutate({ groupId: activeGroup.id, symbol: row.symbol });
    } else if (row.isSaved) {
      remove.mutate(row.symbol);
    }
  };

  return (
    <div className="space-y-4 min-w-0">
      {/* Header */}
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-foreground">
            <Bookmark className="h-5 w-5 text-primary" aria-hidden="true" />
            Watchlists
          </h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            {protectedFeed
              ? <span>Connect your StockPulse API key in <Link className="underline text-primary" to="/paper-trading/auto-trade">Paper Trading → Auto Trade</Link>.</span>
              : <>Unified view across Saved and Live Chart watchlists{signals.data ? ` · Signals ${signals.data.session_date}` : ''}</>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!protectedFeed && (
            <Button variant="outline" size="sm" disabled={syncNifty.isPending} onClick={() => syncNifty.mutate()}>
              {syncNifty.isPending ? 'Syncing…' : 'Sync NIFTY 50'}
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            disabled={isFetchingAny}
            onClick={() => {
              void saved.refetch();
              void chartWorkspace.refetch();
              if (allSymbols.length) {
                void quotes.refetch();
                void signals.refetch();
              }
              if (selected) {
                void notes.refetch();
                void alerts.refetch();
              }
            }}
          >
            <RefreshCw className={cn('h-3.5 w-3.5 mr-1', isFetchingAny && 'animate-spin')} aria-hidden="true" />
            Refresh
          </Button>
        </div>
      </header>

      {syncMessage && <p role="status" className="text-xs text-muted-foreground">{syncMessage}</p>}

      {/* Summary metrics for active tab */}
      <dl className="grid grid-cols-2 sm:grid-cols-4 border border-border rounded-xl bg-card overflow-hidden font-mono tabular-nums">
        <div className="px-4 py-3">
          <dt className="font-sans text-xs text-muted-foreground">Stocks</dt>
          <dd className="text-lg font-semibold text-foreground mt-0.5">{tabRows.length}</dd>
        </div>
        <div className="px-4 py-3 border-l border-border">
          <dt className="font-sans text-xs text-muted-foreground">Gainers</dt>
          <dd className="text-lg font-semibold text-bullish mt-0.5">{gainersCount}</dd>
        </div>
        <div className="px-4 py-3 border-t sm:border-t-0 sm:border-l border-border">
          <dt className="font-sans text-xs text-muted-foreground">Losers</dt>
          <dd className="text-lg font-semibold text-bearish mt-0.5">{losersCount}</dd>
        </div>
        <div className="px-4 py-3 border-t border-l sm:border-t-0 border-border">
          <dt className="font-sans text-xs text-muted-foreground">With setups</dt>
          <dd className="text-lg font-semibold text-primary mt-0.5">{setupCount}</dd>
        </div>
      </dl>

      {/* Watchlist switcher tabs (All + Saved + every Live Chart group) */}
      <div className="space-y-2">
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1" role="tablist" aria-label="Watchlist groups">
          {[
            { id: 'all', label: 'All', count: allRows.length },
            { id: 'saved', label: 'Saved', count: savedRows.length },
            ...chartGroups.map(g => ({ id: g.id, label: g.name, count: g.symbols?.length ?? 0 })),
          ].map(tab => {
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => {
                  setActiveTab(tab.id);
                  setConfirmRemove(undefined);
                  setRenamingGroup(false);
                  setConfirmDeleteGroup(false);
                }}
                className={cn(
                  'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium whitespace-nowrap transition-colors shrink-0',
                  isActive
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border bg-card text-muted-foreground hover:text-foreground hover:border-foreground/30',
                )}
              >
                <span>{tab.label}</span>
                <span className={cn('rounded-full px-1.5 py-0.2 font-mono text-[10px]', isActive ? 'bg-primary-foreground/20' : 'bg-muted')}>
                  {tab.count}
                </span>
              </button>
            );
          })}
          {!protectedFeed && (
            <button
              type="button"
              onClick={() => {
                setCreatingGroup(v => !v);
                setNewGroupName('');
              }}
              className="inline-flex items-center gap-1 rounded-full border border-dashed border-border px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground hover:border-foreground/40 whitespace-nowrap shrink-0 transition-colors"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              New group
            </button>
          )}
        </div>

        {/* Create new group inline form */}
        {creatingGroup && !protectedFeed && (
          <form onSubmit={handleCreateGroup} className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-card px-3 py-2">
            <Input
              value={newGroupName}
              onChange={e => setNewGroupName(e.target.value)}
              placeholder="New group name (e.g., Swing Picks)…"
              maxLength={40}
              className="h-8 flex-1 min-w-[180px] text-xs"
              autoFocus
              required
            />
            <Button type="submit" size="sm" className="h-8 text-xs" disabled={!newGroupName.trim() || saveGroups.isPending}>
              <Check className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
              Create
            </Button>
            <Button type="button" size="sm" variant="ghost" className="h-8 text-xs" onClick={() => setCreatingGroup(false)}>
              Cancel
            </Button>
          </form>
        )}

        {/* Rename / Delete controls for active Live Chart group */}
        {activeGroup && !protectedFeed && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 bg-muted/20 px-3 py-2 text-xs">
            {renamingGroup ? (
              <form onSubmit={handleRenameGroup} className="flex flex-wrap items-center gap-2 flex-1">
                <Input
                  value={renameGroupValue}
                  onChange={e => setRenameGroupValue(e.target.value)}
                  maxLength={40}
                  className="h-7 flex-1 min-w-[160px] text-xs"
                  autoFocus
                  required
                />
                <Button type="submit" size="sm" className="h-7 px-2.5 text-xs" disabled={!renameGroupValue.trim() || saveGroups.isPending}>
                  Save name
                </Button>
                <Button type="button" size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => setRenamingGroup(false)}>
                  Cancel
                </Button>
              </form>
            ) : (
              <>
                <span className="text-muted-foreground">
                  Group: <strong className="text-foreground">{activeGroup.name}</strong> · synced with Live Chart
                </span>
                <div className="flex items-center gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="h-7 px-2 text-xs"
                    onClick={() => {
                      setRenameGroupValue(activeGroup.name);
                      setRenamingGroup(true);
                      setConfirmDeleteGroup(false);
                    }}
                  >
                    <Pencil className="h-3 w-3 mr-1" aria-hidden="true" />
                    Rename
                  </Button>
                  {confirmDeleteGroup ? (
                    <>
                      <Button
                        type="button"
                        size="sm"
                        variant="primary"
                        className="h-7 px-2 text-xs"
                        disabled={saveGroups.isPending}
                        onClick={handleDeleteGroup}
                      >
                        Confirm delete
                      </Button>
                      <Button type="button" size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => setConfirmDeleteGroup(false)}>
                        <X className="h-3 w-3" aria-hidden="true" />
                      </Button>
                    </>
                  ) : (
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      className="h-7 px-2 text-xs text-destructive hover:bg-destructive/10"
                      disabled={saveGroups.isPending}
                      onClick={() => setConfirmDeleteGroup(true)}
                    >
                      <Trash2 className="h-3 w-3 mr-1" aria-hidden="true" />
                      Delete
                    </Button>
                  )}
                </div>
              </>
            )}
          </div>
        )}

        {saveGroups.error && (
          <p role="alert" className="text-xs text-destructive">{errorText(saveGroups.error as Error)}</p>
        )}
      </div>

      {/* Strategy Lab video picks */}
      {videoStocks.length > 0 && (
        <Card className="border border-border rounded-xl bg-card">
          <CardBody className="space-y-2 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">From Strategy Lab Videos</h2>
              <span className="text-xs text-muted-foreground">Auto-watched by Paper Auto-Trade</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {videoStocks.map(item => {
                const alreadySaved = allRows.some(row => nseKey(row.symbol) === nseKey(item.symbol));
                return (
                  <div key={item.symbol} className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/20 px-2.5 py-1 text-xs">
                    <Link to={`/chart?symbol=${encodeURIComponent(item.symbol)}`} className="font-mono font-semibold text-foreground hover:text-primary">
                      {formatStockSymbol(item.symbol)}
                    </Link>
                    {item.ltp !== null && <span className="font-mono tabular-nums text-muted-foreground">{formatQuotePrice(item.ltp)}</span>}
                    {!protectedFeed && saved.data && !alreadySaved && (
                      <button
                        type="button"
                        disabled={add.isPending}
                        onClick={() => add.mutate({ symbol: `${item.symbol}.NS`, name: item.symbol })}
                        className="text-primary hover:underline font-medium"
                      >
                        + Save
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </CardBody>
        </Card>
      )}

      {/* Main Watchlist Card */}
      <Card className="border border-border rounded-xl bg-card overflow-hidden">
        <div className="p-4 border-b border-border space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            {/* Filter existing rows */}
            <div className="relative flex-1 min-w-[180px] max-w-xs">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
              <Input
                value={filter}
                placeholder={`Filter ${activeGroup ? activeGroup.name : activeTab === 'saved' ? 'saved stocks' : 'all watchlists'}…`}
                onChange={event => setFilter(event.target.value)}
                className="h-9 pl-8 text-sm"
                aria-label="Filter watchlist stocks"
              />
            </div>

            {/* Add new stock to Saved */}
            {saved.data && !protectedFeed && (
              <form
                className="flex items-center gap-2"
                onSubmit={event => {
                  event.preventDefault();
                  const next = lookup.trim();
                  if (next === term) void results.refetch();
                  else setTerm(next);
                }}
              >
                <Input
                  value={lookup}
                  placeholder={activeGroup ? `Add symbol to ${activeGroup.name}…` : 'Add symbol to Saved…'}
                  onChange={event => setLookup(event.target.value)}
                  maxLength={60}
                  className="h-9 w-44 sm:w-52 text-sm"
                  aria-label="Find a stock to add"
                />
                <Button type="submit" size="sm" disabled={!lookup.trim() || results.isFetching}>
                  <Plus className="h-3.5 w-3.5 mr-1" aria-hidden="true" />
                  Find
                </Button>
              </form>
            )}
          </div>

          {/* Search results or quick add */}
          {saved.data && !protectedFeed && lookup.trim() && (() => {
            const q = lookup.trim().toLowerCase();
            if (term && q === term.toLowerCase()) {
              return results.isPending ? <p className="text-xs text-muted-foreground" role="status">Searching…</p>
                : results.isError ? <p className="text-xs text-destructive" role="alert">Stock search unavailable.</p>
                : results.data?.length ? (
                  <ul className="divide-y divide-border rounded-lg border border-border bg-muted/10">
                    {results.data.slice(0, 8).map(stock => {
                      const already = activeGroup
                        ? activeGroup.symbols.some(s => nseKey(s) === nseKey(stock.symbol))
                        : savedRows.some(row => nseKey(row.symbol) === nseKey(stock.symbol));
                      return (
                        <li key={stock.symbol} className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
                          <span className="truncate"><strong className="font-mono">{formatStockSymbol(stock.symbol)}</strong> · {stock.name}</span>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={add.isPending || addToGroup.isPending || already}
                            onClick={() => activeGroup
                              ? addToGroup.mutate({ groupId: activeGroup.id, symbol: stock.symbol })
                              : add.mutate(stock)}
                          >
                            {already ? (activeGroup ? 'In group' : 'Saved') : `Add ${formatStockSymbol(stock.symbol)}`}
                          </Button>
                        </li>
                      );
                    })}
                  </ul>
                ) : <p className="text-xs text-muted-foreground">No stocks match that search.</p>;
            }
            const pool = (Array.isArray(allStocks.data) ? allStocks.data : []).filter(
              stock => activeGroup
                ? !activeGroup.symbols.some(s => nseKey(s) === nseKey(stock.symbol))
                : !savedRows.some(row => nseKey(row.symbol) === nseKey(stock.symbol)),
            );
            const suggestions = pool.filter(stock => `${stock.symbol} ${stock.name ?? ''}`.toLowerCase().includes(q)).slice(0, 6);
            if (!suggestions.length) return null;
            return (
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-muted-foreground">Quick add:</span>
                {suggestions.map(stock => (
                  <Button
                    key={stock.symbol}
                    size="sm"
                    variant="outline"
                    className="h-7 text-xs"
                    disabled={add.isPending || addToGroup.isPending}
                    onClick={() => activeGroup
                      ? addToGroup.mutate({ groupId: activeGroup.id, symbol: stock.symbol })
                      : add.mutate({ symbol: stock.symbol, name: stock.name || formatStockSymbol(stock.symbol) })}
                  >
                    + {formatStockSymbol(stock.symbol)}
                  </Button>
                ))}
              </div>
            );
          })()}

          {(add.error ?? addToGroup.error ?? remove.error ?? removeFromGroup.error) && (
            <p role="alert" className="text-xs text-destructive">
              {errorText((add.error ?? addToGroup.error ?? remove.error ?? removeFromGroup.error) as Error)}
            </p>
          )}
        </div>

        <CardBody className="p-0">
          {saved.isError && chartWorkspace.isError ? (
            <div className="py-12 px-4 text-center text-sm text-muted-foreground">
              Could not load watchlists.
            </div>
          ) : saved.isPending && chartWorkspace.isPending ? (
            <div className="divide-y divide-border/50" role="status" aria-label="Loading watchlists">
              {Array.from({ length: 6 }).map((_, i) => (
                <div key={i} className="flex items-center justify-between px-4 py-3 animate-pulse">
                  <div className="space-y-1.5">
                    <div className="h-3.5 w-24 rounded bg-muted" />
                    <div className="h-2.5 w-32 rounded bg-muted/70" />
                  </div>
                  <div className="h-3.5 w-16 rounded bg-muted" />
                </div>
              ))}
            </div>
          ) : !filtered.length ? (
            <div className="py-12 px-4 text-center">
              <Layers className="h-10 w-10 text-muted-foreground/40 mx-auto mb-2" aria-hidden="true" />
              <p className="text-sm font-medium text-foreground">
                {tabRows.length === 0 ? 'No stocks in this watchlist yet' : 'No stocks match your filter'}
              </p>
              <p className="text-xs text-muted-foreground mt-1">
                {tabRows.length === 0
                  ? 'Use the search bar above or add stocks in Live Chart.'
                  : 'Try clearing the filter text.'}
              </p>
            </div>
          ) : (
            <>
              {/* Desktop sticky-header table */}
              <div className="hidden md:block max-h-[600px] overflow-y-auto">
                <table className="w-full text-sm border-collapse" aria-label="Watchlist stocks">
                  <thead className="sticky top-0 z-10 bg-card border-b border-border shadow-[0_1px_0_0_var(--color-border)]">
                    <tr className="text-xs font-medium text-muted-foreground">
                      <th scope="col" className="px-4 py-2.5 text-left whitespace-nowrap">Stock</th>
                      <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Last price</th>
                      <th scope="col" className="px-3 py-2.5 text-right whitespace-nowrap">Change %</th>
                      <th scope="col" className="px-3 py-2.5 text-left whitespace-nowrap">Setups</th>
                      <th scope="col" className="px-3 py-2.5 text-left whitespace-nowrap">Last trade</th>
                      <th scope="col" className="px-3 py-2.5 text-left whitespace-nowrap">Daily signals</th>
                      <th scope="col" className="px-4 py-2.5 text-right whitespace-nowrap">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {filtered.map(row => {
                      const quote = quotes.data?.[row.symbol.toUpperCase()];
                      const labels = signals.data?.signals
                        .filter(signal => nseKey(signal.symbol) === nseKey(row.symbol))
                        .map(signal => `${signal.type} · ${signal.indicator}`) ?? [];
                      const setupInfo = eligibleByKey.get(nseKey(row.symbol));
                      const chg = quote?.changePercent;
                      const canRemove = Boolean(activeGroup) || row.isSaved;
                      return (
                        <tr key={row.symbol} className="hover:bg-muted/20 transition-colors">
                          <td className="px-4 py-2.5 align-middle min-w-0">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <Link
                                to={`/chart?symbol=${encodeURIComponent(row.symbol)}`}
                                className="font-semibold font-mono text-foreground hover:text-primary transition-colors"
                              >
                                {formatStockSymbol(row.symbol)}
                              </Link>
                              {row.groups.map(groupName => (
                                <Badge key={groupName} variant="default" size="sm">{groupName}</Badge>
                              ))}
                              {row.isSaved && activeTab === 'all' && row.groups.length === 0 && (
                                <Badge variant="info" size="sm">Saved</Badge>
                              )}
                            </div>
                            {row.name !== formatStockSymbol(row.symbol) && (
                              <p className="text-xs text-muted-foreground truncate max-w-[200px]">{row.name}</p>
                            )}
                          </td>
                          <td className="px-3 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap text-foreground">
                            <LivePrice value={quote?.price} />
                          </td>
                          <td className={cn(
                            'px-3 py-2.5 align-middle text-right font-mono tabular-nums whitespace-nowrap font-semibold',
                            chg !== undefined && (chg >= 0 ? 'text-bullish' : 'text-bearish'),
                          )}>
                            {formatQuoteChange(chg)}
                          </td>
                          <td className="px-3 py-2.5 align-middle">
                            {setupInfo && setupInfo.indicators.length > 0 ? (
                              <div className="flex flex-wrap gap-1">
                                {setupInfo.indicators.slice(0, 2).map(tag => (
                                  <span key={tag} className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary whitespace-nowrap">
                                    {eligibleLabels[tag] ?? tag}
                                  </span>
                                ))}
                              </div>
                            ) : <span className="text-xs text-muted-foreground">—</span>}
                          </td>
                          <td className="px-3 py-2.5 align-middle text-xs text-muted-foreground whitespace-nowrap">
                            {quote?.tradeTimestamp ? <FeedTime value={quote.tradeTimestamp} /> : '—'}
                          </td>
                          <td className="px-3 py-2.5 align-middle text-xs text-muted-foreground max-w-[180px] truncate">
                            {labels.join(', ') || '—'}
                          </td>
                          <td className="px-4 py-2.5 align-middle text-right whitespace-nowrap">
                            <div className="inline-flex items-center justify-end gap-0.5">
                              {!protectedFeed && saved.data && !row.isSaved && (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  className="h-7 px-2 text-xs text-primary"
                                  disabled={add.isPending}
                                  onClick={() => add.mutate({ symbol: row.symbol, name: row.name })}
                                  title="Also save to default watchlist"
                                >
                                  + Save
                                </Button>
                              )}
                              <Button size="icon" variant="ghost" className="h-7 w-7" asChild>
                                <Link
                                  to={`/chart?symbol=${encodeURIComponent(row.symbol)}`}
                                  aria-label={`Open ${formatStockSymbol(row.symbol)} chart`}
                                  title="Open chart"
                                >
                                  <TrendingUp className="h-3.5 w-3.5" aria-hidden="true" />
                                </Link>
                              </Button>
                              <Button
                                size="icon"
                                variant={selected === row.symbol ? 'primary' : 'ghost'}
                                className="h-7 w-7"
                                onClick={() => {
                                  setSelected(selected === row.symbol ? undefined : row.symbol);
                                  note.reset();
                                  alert.reset();
                                }}
                                aria-expanded={selected === row.symbol}
                                aria-label={`Notes and alerts for ${formatStockSymbol(row.symbol)}`}
                                title="Notes and alerts"
                              >
                                <Bell className="h-3.5 w-3.5" aria-hidden="true" />
                              </Button>
                              {canRemove && (confirmRemove === row.symbol ? (
                                <div className="inline-flex items-center gap-1 ml-1">
                                  <Button
                                    size="sm"
                                    variant="primary"
                                    className="h-7 px-2 text-xs"
                                    disabled={remove.isPending || removeFromGroup.isPending}
                                    onClick={() => handleRemove(row)}
                                  >
                                    Confirm
                                  </Button>
                                  <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => setConfirmRemove(undefined)}>
                                    Cancel
                                  </Button>
                                </div>
                              ) : (
                                <Button
                                  size="icon"
                                  variant="ghost"
                                  className="h-7 w-7 text-destructive hover:bg-destructive/10"
                                  disabled={remove.isPending || removeFromGroup.isPending}
                                  onClick={() => setConfirmRemove(row.symbol)}
                                  aria-label={`Remove ${formatStockSymbol(row.symbol)}`}
                                  title={activeGroup ? `Remove from ${activeGroup.name}` : 'Remove from Saved'}
                                >
                                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                                </Button>
                              ))}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* Mobile card list — zero horizontal scroll */}
              <ul className="md:hidden divide-y divide-border/50" aria-label="Watchlist stocks">
                {filtered.map(row => {
                  const quote = quotes.data?.[row.symbol.toUpperCase()];
                  const setupInfo = eligibleByKey.get(nseKey(row.symbol));
                  const chg = quote?.changePercent;
                  const canRemove = Boolean(activeGroup) || row.isSaved;
                  return (
                    <li key={row.symbol} className="p-3.5 space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <Link
                              to={`/chart?symbol=${encodeURIComponent(row.symbol)}`}
                              className="font-semibold font-mono text-sm text-foreground hover:text-primary"
                            >
                              {formatStockSymbol(row.symbol)}
                            </Link>
                            {row.groups.map(groupName => (
                              <Badge key={groupName} variant="default" size="sm">{groupName}</Badge>
                            ))}
                          </div>
                          {row.name !== formatStockSymbol(row.symbol) && (
                            <p className="text-xs text-muted-foreground truncate mt-0.5">{row.name}</p>
                          )}
                        </div>
                        <div className="text-right shrink-0 font-mono tabular-nums">
                          <div className="text-sm font-semibold text-foreground"><LivePrice value={quote?.price} /></div>
                          <div className={cn('text-xs font-semibold', chg !== undefined && (chg >= 0 ? 'text-bullish' : 'text-bearish'))}>
                            {formatQuoteChange(chg)}
                          </div>
                        </div>
                      </div>
                      {setupInfo && setupInfo.indicators.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {setupInfo.indicators.slice(0, 3).map(tag => (
                            <span key={tag} className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                              {eligibleLabels[tag] ?? tag}
                            </span>
                          ))}
                        </div>
                      )}
                      <div className="flex items-center justify-end gap-1">
                        <Button size="sm" variant="outline" className="h-7 px-2 text-xs" asChild>
                          <Link to={`/chart?symbol=${encodeURIComponent(row.symbol)}`}>
                            <TrendingUp className="h-3.5 w-3.5 mr-1" aria-hidden="true" />Chart
                          </Link>
                        </Button>
                        <Button
                          size="sm"
                          variant={selected === row.symbol ? 'primary' : 'outline'}
                          className="h-7 px-2 text-xs"
                          onClick={() => {
                            setSelected(selected === row.symbol ? undefined : row.symbol);
                            note.reset();
                            alert.reset();
                          }}
                        >
                          <StickyNote className="h-3.5 w-3.5 mr-1" aria-hidden="true" />Notes / Alert
                        </Button>
                        {canRemove && (confirmRemove === row.symbol ? (
                          <>
                            <Button size="sm" variant="primary" className="h-7 px-2 text-xs" onClick={() => handleRemove(row)}>Confirm</Button>
                            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => setConfirmRemove(undefined)}>Cancel</Button>
                          </>
                        ) : (
                          <Button
                            size="icon"
                            variant="ghost"
                            className="h-7 w-7 text-destructive"
                            onClick={() => setConfirmRemove(row.symbol)}
                            aria-label={`Remove ${formatStockSymbol(row.symbol)}`}
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          </Button>
                        ))}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </CardBody>
      </Card>

      {/* Selected stock Notes & Alerts panel */}
      {active && !protectedFeed && (
        <Card key={active.symbol} className="border border-border rounded-xl bg-card">
          <CardHeader className="px-4 pb-2 border-b border-border/60">
            <CardTitle className="text-base">{formatStockSymbol(active.symbol)} · Notes &amp; Alerts</CardTitle>
          </CardHeader>
          <CardBody className="grid gap-6 p-4 md:grid-cols-2">
            <section className="space-y-3" aria-label="Stock notes">
              <h3 className="text-sm font-semibold">Notes</h3>
              {notes.isError ? <p className="text-xs text-destructive" role="alert">Notes unavailable.</p>
                : notes.isPending ? <p className="text-xs text-muted-foreground">Loading notes…</p>
                : notes.data?.notes.some(row => matching(row.symbol)) ? (
                  <ul className="divide-y divide-border">
                    {notes.data.notes.filter(row => matching(row.symbol)).map(row => (
                      <li key={`${row.symbol}-${row.id}`} className="py-2 text-sm">{row.note}</li>
                    ))}
                  </ul>
                ) : <p className="text-xs text-muted-foreground">No saved notes for this stock.</p>}
              <form
                className="space-y-2"
                onSubmit={event => {
                  event.preventDefault();
                  const form = event.currentTarget;
                  const text = String(new FormData(form).get('note') ?? '').trim();
                  if (text) note.mutate({ symbol: active.symbol, note: text }, { onSuccess: () => form.reset() });
                }}
              >
                <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
                  New note
                  <Input name="note" required maxLength={2000} className="h-9 text-sm text-foreground" />
                </label>
                <Button type="submit" size="sm" disabled={note.isPending}>Save note</Button>
              </form>
              {note.error && <p className="text-xs text-destructive" role="alert">{errorText(note.error)}</p>}
            </section>
            <section className="space-y-3" aria-label="Price alerts">
              <h3 className="text-sm font-semibold">Alert rules</h3>
              {alerts.isError ? <p className="text-xs text-destructive" role="alert">Alert rules unavailable.</p>
                : alerts.isPending ? <p className="text-xs text-muted-foreground">Loading alert rules…</p>
                : alerts.data?.rules.some(row => matching(row.symbol)) ? (
                  <ul className="divide-y divide-border">
                    {alerts.data.rules.filter(row => matching(row.symbol)).map(row => (
                      <li key={row.id} className="py-2 text-sm">
                        {row.label} · {formatQuotePrice(row.price)} · {row.paused ? 'Paused' : row.rung ? 'Triggered' : 'Armed'}
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-xs text-muted-foreground">No saved rules for this stock.</p>}
              <form
                className="flex flex-wrap items-end gap-2"
                onSubmit={event => {
                  event.preventDefault();
                  const form = event.currentTarget;
                  const fields = new FormData(form);
                  const price = Number(fields.get('price'));
                  if (Number.isFinite(price) && price > 0) alert.mutate({
                    symbol: active.symbol, type: String(fields.get('type')), price,
                  }, { onSuccess: () => form.reset() });
                }}
              >
                <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
                  Condition
                  <select name="type" className="h-9 rounded-md border border-border bg-background px-2.5 text-sm text-foreground">
                    <option value="above">Price above</option>
                    <option value="below">Price below</option>
                  </select>
                </label>
                <label className="flex flex-col gap-1 text-xs font-medium text-muted-foreground">
                  Threshold (₹)
                  <Input name="price" type="number" min="0.01" step="0.01" required className="h-9 w-28 text-sm text-foreground font-mono" />
                </label>
                <Button type="submit" size="sm" disabled={alert.isPending}>Create alert</Button>
              </form>
              {alert.error && <p className="text-xs text-destructive" role="alert">{errorText(alert.error)}</p>}
            </section>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

export default Watchlist;
