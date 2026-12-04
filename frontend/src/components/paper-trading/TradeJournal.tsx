import { formatStockSymbol } from '@/lib/stockSymbol';

import * as React from 'react';
import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { VirtualizedTable, type Column } from '@/components/ui/virtualized-table';
import { Card, CardHeader, CardTitle, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Select, type SelectOption } from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { usePaperTradingStore } from '@/stores/usePaperTradingStore';
import { Plus, Edit, Trash2, Star, Search } from 'lucide-react';
import { cn, formatNumber, formatDate } from '@/components/ui/cn';

const journalSchema = z.object({
  tradeId: z.string().optional(),
  setup: z.string().min(1, 'Setup is required'),
  thesis: z.string().min(1, 'Thesis is required'),
  emotions: z.string().optional(),
  lessons: z.string().optional(),
  rating: z.number().min(1).max(5),
  tags: z.string().optional(),
});

type JournalFormData = z.infer<typeof journalSchema>;

const RATING_LABELS = [
  { value: 1, label: 'Terrible' },
  { value: 2, label: 'Poor' },
  { value: 3, label: 'Average' },
  { value: 4, label: 'Good' },
  { value: 5, label: 'Excellent' },
];

const COMMON_TAGS = ['ORB', 'VWAP', 'EMA_Cross', 'Breakout', 'Pullback', 'Trend_Follow', 'Reversal', 'Gap', 'News', 'Earnings', 'Support', 'Resistance', 'Volume', 'Divergence', 'Lesson', 'Win', 'Loss'];

export function TradeJournal() {
  const {
    journalEntries,
    trades,
    addJournalEntry,
    updateJournalEntry,
    deleteJournalEntry,
  } = usePaperTradingStore();

  const [showForm, setShowForm] = React.useState(false);
  const [editingEntry, setEditingEntry] = React.useState<typeof journalEntries[0] | null>(null);
  const [filterTag, setFilterTag] = React.useState<string>('all');
  const [searchQuery, setSearchQuery] = React.useState('');
  const [pendingDeleteId, setPendingDeleteId] = React.useState<string | null>(null);

  const form = useForm<JournalFormData>({
    resolver: zodResolver(journalSchema),
    defaultValues: {
      tradeId: '',
      setup: '',
      thesis: '',
      emotions: '',
      lessons: '',
      rating: 3,
      tags: '',
    },
    mode: 'onChange',
  });

  const allTags = React.useMemo(() => {
    const tags = new Set<string>();
    journalEntries.forEach(entry => entry.tags.forEach(tag => tags.add(tag)));
    return Array.from(tags).sort();
  }, [journalEntries]);

  const filteredEntries = React.useMemo(() => {
    let result = [...journalEntries];

    if (filterTag !== 'all') {
      result = result.filter(entry => entry.tags.includes(filterTag));
    }

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(entry =>
        entry.symbol.toLowerCase().includes(query) ||
        entry.setup.toLowerCase().includes(query) ||
        entry.thesis.toLowerCase().includes(query) ||
        entry.lessons?.toLowerCase().includes(query) ||
        entry.tags.some(tag => tag.toLowerCase().includes(query))
      );
    }

    return result.sort((a, b) => b.date - a.date);
  }, [journalEntries, filterTag, searchQuery]);

  const handleSubmit = (data: JournalFormData) => {
    const tagArray = (data.tags || '').split(',').map(t => t.trim()).filter(Boolean);

    if (editingEntry) {
      updateJournalEntry(editingEntry.id, {
        ...data,
        tags: tagArray,
      });
    } else {
      const trade = data.tradeId ? trades.find(t => t.id === data.tradeId) : null;
      addJournalEntry({
        ...data,
        tags: tagArray,
        symbol: trade?.symbol || 'N/A',
        date: Date.now(),
        tradeId: data.tradeId || '',
        emotions: data.emotions || '',
        lessons: data.lessons || '',
      });
    }

    form.reset({ tradeId: '', setup: '', thesis: '', emotions: '', lessons: '', rating: 3, tags: '' });
    setShowForm(false);
    setEditingEntry(null);
  };

  const handleEdit = (entry: typeof journalEntries[0]) => {
    setEditingEntry(entry);
    form.reset({
      tradeId: entry.tradeId,
      setup: entry.setup,
      thesis: entry.thesis,
      emotions: entry.emotions,
      lessons: entry.lessons,
      rating: entry.rating,
      tags: entry.tags.join(', '),
    });
    setShowForm(true);
  };

  const handleDelete = (id: string) => {
    setPendingDeleteId(id);
  };

  const closedTrades = trades.filter(t => t.pnl !== 0);

  const tradeOptions: SelectOption[] = [
    { value: '', label: 'No trade linked' },
    ...closedTrades.map(trade => ({
      value: trade.id,
      label: `${formatStockSymbol(trade.symbol)} - ${trade.side} ${formatNumber(trade.quantity)} @ ₹${trade.entryPrice} → ₹${trade.exitPrice} (${trade.pnl >= 0 ? '+' : ''}{formatCurrency(trade.pnl)})`,
    })),
  ];

  const ratingOptions: SelectOption[] = RATING_LABELS.map(r => ({
    value: r.value.toString(),
    label: `${r.value} - ${r.label}`,
  }));

  const tagOptions: SelectOption[] = [
    { value: 'all', label: 'All Tags' },
    ...allTags.map(tag => ({ value: tag, label: tag })),
  ];

  const columns: Column<typeof journalEntries[0]>[] = [
    { key: 'date', header: 'Date', width: 110, render: (entry) => <span className="text-sm font-mono text-muted-foreground">{formatDate(entry.date)}</span> },
    { key: 'symbol', header: 'Symbol', width: 90, render: (entry) => <span className="font-semibold font-mono text-foreground">{formatStockSymbol(entry.symbol)}</span> },
    { key: 'rating', header: 'Rating', width: 80, render: (entry) => (
      <div className="flex items-center gap-1">
        {[...Array(5)].map((_, i) => (
          <Star key={i} className={cn('h-3.5 w-3.5', i < entry.rating ? 'fill-yellow-400 text-yellow-400' : 'text-muted-foreground')} />
        ))}
      </div>
    )},
    { key: 'setup', header: 'Setup', width: 200, render: (entry) => <span className="text-sm text-foreground truncate max-w-[180px]">{entry.setup}</span> },
    { key: 'thesis', header: 'Thesis', width: 250, render: (entry) => <span className="text-sm text-muted-foreground truncate max-w-[230px]">{entry.thesis}</span> },
    { key: 'lessons', header: 'Lessons', width: 200, render: (entry) => <span className="text-sm text-info truncate max-w-[180px]">{entry.lessons || '—'}</span> },
    { key: 'tags', header: 'Tags', width: 150, render: (entry) => (
      <div className="flex flex-wrap gap-1">
        {entry.tags.slice(0, 4).map(tag => (
          <Badge key={tag} variant="default" size="sm" className="h-5 px-1.5">{tag}</Badge>
        ))}
        {entry.tags.length > 4 && (
          <Badge variant="default" size="sm" className="h-5 px-1.5">+{entry.tags.length - 4}</Badge>
        )}
      </div>
    )},
    { key: 'actions', header: '', width: 70, render: (entry) => (
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => handleEdit(entry)} aria-label="Edit entry">
          <Edit className="h-3.5 w-3.5" />
        </Button>
        <Button variant="ghost" size="icon" className="h-7 w-7 text-destructive" onClick={() => handleDelete(entry.id)} aria-label="Delete entry">
          <Trash2 className="h-3.5 w-3.5" />
        </Button>
      </div>
    )},
  ];

  return (
    <Card className="h-full flex flex-col">
      <CardHeader className="p-4 pb-2">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2">
            <CardTitle className="text-base font-semibold">Trade Journal</CardTitle>
            <Badge variant="default" size="sm">{journalEntries.length}</Badge>
          </div>
          <div className="flex items-center gap-2">
            <Select
              options={tagOptions}
              value={filterTag}
              onChange={(e) => setFilterTag(e.target.value)}
              className="w-[160px]"
            />
            <Button variant="outline" size="sm" onClick={() => { setShowForm(!showForm); if (!showForm) { setEditingEntry(null); form.reset({ tradeId: '', setup: '', thesis: '', emotions: '', lessons: '', rating: 3, tags: '' }); } }}>
              <Plus className="h-3.5 w-3.5 mr-1" />
              Add Entry
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardBody className="p-4 pt-0 flex-1 min-h-0 overflow-hidden">
        {/* Add/Edit Form */}
        {showForm && (
          <div className="mb-4 p-4 bg-muted/50 border border-border rounded-lg animate-in slide-in-from-top-2 duration-fast">
            <form onSubmit={form.handleSubmit(handleSubmit)} className="space-y-3">
              <div className="flex flex-wrap gap-3">
                <div className="flex-1 min-w-[200px]">
                  <label className="text-xs font-medium text-muted-foreground mb-1 block">Linked Trade</label>
                  <Controller
                    name="tradeId"
                    control={form.control}
                    render={({ field }) => (
                      <Select
                        options={tradeOptions}
                        placeholder="Select trade (optional)"
                        value={field.value}
                        onChange={(e) => field.onChange(e.target.value)}
                      />
                    )}
                  />
                </div>
                <div className="w-[80px]">
                  <label className="text-xs font-medium text-muted-foreground mb-1 block">Rating</label>
                  <Controller
                    name="rating"
                    control={form.control}
                    render={({ field }) => (
                      <Select
                        options={ratingOptions}
                        value={field.value.toString()}
                        onChange={(e) => field.onChange(parseInt(e.target.value, 10))}
                      />
                    )}
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1 block">Setup *</label>
                <Controller
                  name="setup"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      {...field}
                      placeholder="e.g., ORB Breakout on 15m timeframe"
                      className="text-sm"
                    />
                  )}
                />
                {form.formState.errors.setup && (
                  <p className="text-xs text-destructive mt-1">{form.formState.errors.setup.message}</p>
                )}
              </div>

              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1 block">Thesis *</label>
                <Controller
                  name="thesis"
                  control={form.control}
                  render={({ field }) => (
                    <Textarea
                      {...field}
                      placeholder="Why you took this trade..."
                      className="text-sm min-h-[60px]"
                      rows={2}
                    />
                  )}
                />
                {form.formState.errors.thesis && (
                  <p className="text-xs text-destructive mt-1">{form.formState.errors.thesis.message}</p>
                )}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-medium text-muted-foreground mb-1 block">Emotions</label>
                  <Controller
                    name="emotions"
                    control={form.control}
                    render={({ field }) => (
                      <Textarea
                        {...field}
                        placeholder="How did you feel?"
                        className="text-sm min-h-[60px]"
                        rows={2}
                      />
                    )}
                  />
                </div>
                <div>
                  <label className="text-xs font-medium text-muted-foreground mb-1 block">Lessons Learned</label>
                  <Controller
                    name="lessons"
                    control={form.control}
                    render={({ field }) => (
                      <Textarea
                        {...field}
                        placeholder="What did you learn?"
                        className="text-sm min-h-[60px]"
                        rows={2}
                      />
                    )}
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1 block">Tags (comma separated)</label>
                <Controller
                  name="tags"
                  control={form.control}
                  render={({ field }) => (
                    <Input
                      {...field}
                      placeholder="ORB, VWAP, Breakout, Lesson"
                      className="text-sm"
                    />
                  )}
                />
                <div className="flex flex-wrap gap-1 mt-1">
                  {COMMON_TAGS.map(tag => (
                    <button
                      key={tag}
                      type="button"
                      onClick={() => {
                        const current = form.watch('tags') || '';
                        const tags = current.split(',').map(t => t.trim()).filter(Boolean);
                        if (!tags.includes(tag)) {
                          form.setValue('tags', [...tags, tag].join(', '));
                        }
                      }}
                      className="px-2 py-0.5 text-xs rounded bg-muted hover:bg-accent transition-colors"
                    >
                      {tag}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="ghost" size="sm" onClick={() => { setShowForm(false); setEditingEntry(null); form.reset({ tradeId: '', setup: '', thesis: '', emotions: '', lessons: '', rating: 3, tags: '' }); }}>
                  Cancel
                </Button>
                <Button type="submit" size="sm">
                  {editingEntry ? 'Update' : 'Save'} Entry
                </Button>
              </div>
            </form>
          </div>
        )}

        {/* Journal Entries Table */}
        <div className="relative">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
              <Input
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                placeholder="Search entries..."
                className="pl-8 pr-2 py-1.5 text-sm"
              />
            </div>
          </div>

          {filteredEntries.length === 0 ? (
            <div className="h-[300px] flex flex-col items-center justify-center text-muted-foreground">
              <div className="text-4xl mb-2">📓</div>
              <p className="text-sm">No journal entries yet</p>
              <p className="text-xs mt-1">Click "Add Entry" to start journaling your trades</p>
            </div>
          ) : (
            <VirtualizedTable
              items={filteredEntries}
              columns={columns}
              rowHeight={56}
              height={400}
              overscan={5}
            />
          )}
        </div>
      </CardBody>
      <ConfirmDialog
        open={pendingDeleteId !== null}
        title="Delete journal entry?"
        description="This action cannot be undone."
        confirmLabel="Delete"
        destructive
        onConfirm={() => {
          if (pendingDeleteId) deleteJournalEntry(pendingDeleteId);
          setPendingDeleteId(null);
        }}
        onCancel={() => setPendingDeleteId(null)}
      />
    </Card>
  );
}