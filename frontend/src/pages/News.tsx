import { formatStockSymbol } from '@/lib/stockSymbol';
import { FeedEntry, FeedStatus, FeedTime, formatFeedTime } from '@/features/feeds/FeedEntry';
import '@/features/feeds/feeds.css';

import { useEffect, useMemo, useRef, useState } from 'react';
import { Newspaper, Filter, Search, RefreshCw, ExternalLink, Calendar, TrendingUp, TrendingDown, AlertTriangle, Tag, BookOpen, Zap } from 'lucide-react';
import { Card, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';
import { useQuery } from '@tanstack/react-query';
import { request, api } from '@/api/client';

type NewsCategory = 'market' | 'earnings' | 'ipo' | 'macro' | 'sector' | 'regulatory' | 'all';
type NewsSentiment = 'bullish' | 'bearish' | 'neutral';

interface NewsItem {
  id: string;
  headline: string;
  summary: string;
  source: string;
  url?: string;
  publishedAt: string | null;
  category: NewsCategory;
  sentiment: NewsSentiment;
  sentimentSource: 'provider' | 'estimated';
  symbols: string[];
  tags: string[];
}

interface NewsApiItem {
  id?: string | number;
  title?: string;
  headline?: string;
  summary?: string;
  source?: string;
  link?: string;
  url?: string;
  time?: string;
  publishedAt?: string | number;
  published?: string | number;
  kind?: string;
  ticker?: string;
  topics?: string[];
  symbols?: string[];
  tags?: string[];
  sentiment?: string;
  category?: string;
  imageUrl?: string;
}

interface NewsApiResponse {
  items?: NewsApiItem[];
  news?: NewsApiItem[];
  checked?: string;
  updated_at?: string;
  provider?: string;
  status?: 'current' | 'stale';
}

const SENTIMENT_HINTS = {
  bullish: /(surge|jump|rise|gain|hits|record|beats|upgrade|profit|rally|buy)/i,
  bearish: /(fall|drop|cut|slump|loss|downgrade|decline|sell|probe|penalty)/i,
};

function inferCategory(item: NewsApiItem): NewsCategory {
  const text = `${item.title ?? ''} ${item.summary ?? ''} ${(item.topics ?? []).join(' ')}`.toLowerCase();
  if (/ipo|listing|grey market/.test(text)) return 'ipo';
  if (/earnings|results|profit|revenue|q[1-4]\b/.test(text)) return 'earnings';
  if (/rbi|inflation|gdp|fed|macro|budget/.test(text)) return 'macro';
  if (/sebi|regulat|compliance|penalty/.test(text)) return 'regulatory';
  if (/sector|auto|pharma|metal|bank|it stocks/.test(text)) return 'sector';
  return 'market';
}

function inferSentiment(item: NewsApiItem): NewsSentiment {
  const explicit = String(item.sentiment ?? '').toLowerCase();
  if (explicit === 'positive' || explicit === 'bullish') return 'bullish';
  if (explicit === 'negative' || explicit === 'bearish') return 'bearish';
  if (explicit === 'neutral') return 'neutral';

  const text = `${item.title ?? ''} ${item.summary ?? ''}`;
  if (SENTIMENT_HINTS.bullish.test(text)) return 'bullish';
  if (SENTIMENT_HINTS.bearish.test(text)) return 'bearish';
  return 'neutral';
}

function articleTimestamp(value: NewsApiItem['publishedAt']): string | null {
  if (value === undefined) return null;
  const timestamp = typeof value === 'number' && Math.abs(value) < 1e12 ? value * 1000 : value;
  const date = new Date(timestamp);
  return Number.isFinite(date.getTime()) ? date.toISOString() : null;
}

function articleURL(value?: string) {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : undefined;
  } catch {
    return undefined;
  }
}

function decodeEntities(value: string): string {
  return value
    .replaceAll('&amp;', '&')
    .replaceAll('&quot;', '"')
    .replaceAll('&#39;', "'")
    .replaceAll('&apos;', "'")
    .replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>');
}

function mapNewsItem(item: NewsApiItem): NewsItem {
  const headline = decodeEntities(item.headline?.trim() || item.title?.trim() || 'Untitled market update');
  const publishedAt = articleTimestamp(item.publishedAt ?? item.published ?? item.time);
  const url = articleURL(item.url ?? item.link);
  const source = decodeEntities(item.source?.trim() || 'Source unavailable');
  const sentiment = String(item.sentiment ?? '').toLowerCase();

  return {
    id: item.id != null ? String(item.id) : url ?? JSON.stringify([source, headline, publishedAt]),
    headline,
    summary: decodeEntities(item.summary ?? ''),
    source,
    url,
    publishedAt,
    category: CATEGORIES.find(category => category.value !== 'all' && category.value === item.category)?.value ?? inferCategory(item),
    sentiment: inferSentiment(item),
    sentimentSource: ['bullish', 'bearish', 'positive', 'negative', 'neutral'].includes(sentiment) ? 'provider' : 'estimated',
    symbols: Array.isArray(item.symbols) ? item.symbols.filter(symbol => typeof symbol === 'string')
      : (item.ticker ? [item.ticker.replace(/\.(NS|BO)$/i, '')] : []),
    tags: item.tags ?? item.topics ?? [],
  };
}

const CATEGORIES: { value: NewsCategory; label: string; icon: typeof Newspaper }[] = [
  { value: 'all', label: 'All', icon: Newspaper },
  { value: 'market', label: 'Market', icon: TrendingUp },
  { value: 'earnings', label: 'Earnings', icon: BookOpen },
  { value: 'ipo', label: 'IPO', icon: Zap },
  { value: 'macro', label: 'Macro', icon: Calendar },
  { value: 'sector', label: 'Sector', icon: Tag },
  { value: 'regulatory', label: 'Regulatory', icon: AlertTriangle },
];

const SENTIMENT_COLORS: Record<NewsSentiment, { bg: string; text: string; icon: typeof TrendingUp | typeof TrendingDown | typeof AlertTriangle }> = {
  bullish: { bg: 'bg-bullish/10', text: 'text-bullish', icon: TrendingUp },
  bearish: { bg: 'bg-bearish/10', text: 'text-bearish', icon: TrendingDown },
  neutral: { bg: 'bg-warning/10', text: 'text-warning', icon: AlertTriangle },
};

function latestFirst(a: NewsItem, b: NewsItem) {
  const left = a.publishedAt ? Date.parse(a.publishedAt) : -Infinity;
  const right = b.publishedAt ? Date.parse(b.publishedAt) : -Infinity;
  return right - left || a.id.localeCompare(b.id);
}

const EMPTY_NEWS: NewsItem[] = [];
type NewsFeed = {
  articles: NewsItem[];
  provider?: string;
  checked?: string;
  updatedAt?: string;
  status: 'current' | 'stale';
};

export function News() {
  const [category, setCategory] = useState<NewsCategory>('all');
  const [mySetupsOnly, setMySetupsOnly] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState<'latest' | 'sentiment'>('latest');
  const eligible = useQuery({
    queryKey: ['paper-eligible-stocks'],
    queryFn: () => api.get<{ stocks: Array<{ symbol: string }> }>('/api/paper/eligible-stocks'),
    staleTime: 30_000,
  });
  const setupSymbols = useMemo(
    () => new Set((eligible.data?.stocks ?? []).map(s => s.symbol.toUpperCase())),
    [eligible.data],
  );

  const [visibleFeed, setVisibleFeed] = useState<NewsFeed>();
  const heading = useRef<HTMLHeadingElement>(null);
  const feed = useQuery({
    queryKey: ['market-news'],
    queryFn: async ({ signal }) => {
      const response = await request<NewsApiResponse>('/news', { signal });
      const articles = [...new Map((response.items ?? response.news ?? [])
        .map(mapNewsItem).map(article => [article.id, article])).values()].sort(latestFirst);
      return {
        articles, provider: response.provider, checked: response.checked, updatedAt: response.updated_at,
        status: response.status ?? 'current',
      } satisfies NewsFeed;
    },
    retry: false,
    refetchInterval: 60_000,
  });
  useEffect(() => {
    if (!feed.data) return;
    const latest = feed.data;
    setVisibleFeed(current => !current?.articles.length || !latest.articles.length ? latest : current);
  }, [feed.data]);

  const newsData = visibleFeed?.articles ?? EMPTY_NEWS;
  const isLoading = !visibleFeed && !feed.isError;
  const hasUpdates = Boolean(visibleFeed && feed.data?.status === 'current' && visibleFeed.articles !== feed.data.articles);
  const showingStale = newsData.length > 0 && (feed.isError || feed.data?.status === 'stale');

  const filteredNews = useMemo(() => {
    let result = [...newsData];

    if (category !== 'all') {
      result = result.filter(n => n.category === category);
    }

    if (mySetupsOnly && setupSymbols.size > 0) {
      result = result.filter(n => {
        if (n.symbols.some(s => setupSymbols.has(formatStockSymbol(s).toUpperCase()))) return true;
        const hay = `${n.headline} ${n.summary}`.toUpperCase();
        for (const sym of setupSymbols) {
          if (sym.length >= 3 && hay.includes(sym)) return true;
        }
        return false;
      });
    }

    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      result = result.filter(n =>
        n.headline.toLowerCase().includes(query) ||
        n.summary.toLowerCase().includes(query) ||
        n.source.toLowerCase().includes(query) ||
        n.symbols.some(s => s.toLowerCase().includes(query)) ||
        n.tags.some(t => t.toLowerCase().includes(query))
      );
    }

    if (sortBy === 'sentiment') {
      result.sort((a, b) => {
        const sentimentOrder = { bullish: 0, neutral: 1, bearish: 2 };
        return sentimentOrder[a.sentiment] - sentimentOrder[b.sentiment] || latestFirst(a, b);
      });
    } else {
      result.sort(latestFirst);
    }

    return result;
  }, [newsData, category, mySetupsOnly, setupSymbols, searchQuery, sortBy]);

  const sentimentCounts = useMemo(() => ({
    bullish: newsData.filter(n => n.sentiment === 'bullish').length,
    bearish: newsData.filter(n => n.sentiment === 'bearish').length,
    neutral: newsData.filter(n => n.sentiment === 'neutral').length,
  }), [newsData]);

  return (
    <div className="feed-workspace space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Newspaper className="h-6 w-6 text-primary" aria-hidden="true" />
            Financial News & Sentiment
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Market headlines with publisher, publication time, and sentiment.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-sm">
          <Button
            variant="outline"
            size="sm"
            className="shrink-0 whitespace-nowrap min-h-[44px] sm:min-h-0"
            onClick={() => { if (!feed.isFetching) void feed.refetch(); }}
            aria-disabled={feed.isFetching}
          >
            <RefreshCw className={cn('h-4 w-4', feed.isFetching && 'animate-spin')} />
            Check for updates
          </Button>
          <span className="text-xs text-muted-foreground">
            Feed checked: {feed.data?.checked ? formatFeedTime(feed.data.checked) : feed.dataUpdatedAt ? formatFeedTime(feed.dataUpdatedAt) : '—'}
          </span>
        </div>
      </div>

      <div className="flex min-h-10 flex-wrap items-center gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs">
        <span role="status">
          {showingStale ? 'Showing earlier headlines. The latest provider check failed.'
            : feed.isError ? 'News feed unavailable. Try again shortly.'
            : isLoading ? 'Loading publisher headlines…'
            : !newsData.length ? 'The publisher feed returned no headlines.'
            : hasUpdates ? 'Updated headlines are available.' : visibleFeed?.provider || 'Publisher feed'}
          {showingStale && visibleFeed?.updatedAt && <> Last successful fetch <FeedTime value={visibleFeed.updatedAt} />.</>}
        </span>
        <Button size="sm" variant="outline" disabled={!hasUpdates} onClick={() => {
          if (feed.data) setVisibleFeed(feed.data);
          heading.current?.focus({ preventScroll: true });
        }}>Show updated headlines</Button>
      </div>

      {/* Sentiment Summary */}
      <div className="grid grid-cols-1 gap-2 min-[360px]:grid-cols-3">
        <SentimentCard
          title="Bullish"
          count={sentimentCounts.bullish}
          color="text-bullish"
          icon={TrendingUp}
        />
        <SentimentCard
          title="Neutral"
          count={sentimentCounts.neutral}
          color="text-warning"
          icon={AlertTriangle}
        />
        <SentimentCard
          title="Bearish"
          count={sentimentCounts.bearish}
          color="text-bearish"
          icon={TrendingDown}
        />
      </div>

      {/* Filters */}
      <Card className="card-dashboard">
        <CardBody className="p-0 px-lg py-lg">
          <div className="flex flex-col sm:flex-row gap-md items-start sm:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden="true" />
              <Input
                type="text"
                aria-label="Search headlines, symbols, or tags"
                placeholder="Search headlines, symbols, or tags…"
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                className="pl-10 h-9"
              />
            </div>
            <div className="flex flex-wrap gap-sm">
              <Button
                variant={mySetupsOnly ? 'primary' : 'outline'}
                size="sm"
                onClick={() => setMySetupsOnly(v => !v)}
                aria-pressed={mySetupsOnly}
                className="transition-colors flex items-center gap-1"
              >
                My Setups ({setupSymbols.size})
              </Button>
              {CATEGORIES.map((cat) => (
                <Button
                  key={cat.value}
                  variant={category === cat.value ? 'primary' : 'outline'}
                  size="sm"
                  onClick={() => setCategory(cat.value)}
                  aria-pressed={category === cat.value}
                  className="transition-colors flex items-center gap-1"
                >
                  <cat.icon className="h-3.5 w-3.5" />
                  {cat.label}
                </Button>
              ))}
            </div>
            <div className="flex items-center gap-sm">
              <Select
                value={sortBy}
                onChange={e => setSortBy(e.target.value as 'latest' | 'sentiment')}
                options={[
                  { value: 'latest', label: 'Latest First' },
                  { value: 'sentiment', label: 'By Sentiment' },
                ]}
                aria-label="Sort headlines"
                placeholder="Sort"
                size="sm"
                className="w-36"
              />
            </div>
          </div>
        </CardBody>
      </Card>

      <h2 ref={heading} tabIndex={-1} className="text-base font-semibold">Headlines</h2>
      {!isLoading && (
        <div className="space-y-md">
          {filteredNews.map(news => (
            <NewsCard key={news.id} news={news} />
          ))}
        </div>
      )}

      {isLoading && (
        <div className="space-y-md">
          {[1, 2, 3, 4, 5].map(i => (
            <NewsSkeleton key={i} />
          ))}
        </div>
      )}

      {filteredNews.length === 0 && !isLoading && (
        <Card className="card-dashboard">
          <CardBody className="p-lg text-center">
            <Filter className="h-12 w-12 text-muted-foreground/50 mx-auto mb-md" />
            <p className="text-muted-foreground">{newsData.length ? 'No news matches your filters' : feed.isError ? 'Headlines unavailable' : 'No headlines available'}</p>
            {newsData.length > 0 && <p className="text-xs text-muted-foreground/70 mt-xs">Try adjusting your search or category</p>}
          </CardBody>
        </Card>
      )}
    </div>
  );
}

function SentimentCard({ title, count, color, icon: Icon }: { title: string; count: number; color: string; icon: typeof TrendingUp }) {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg text-center">
        <div className="flex items-center justify-center gap-sm mb-sm">
          <Icon className={cn('h-5 w-5', color)} aria-hidden="true" />
          <span className="text-xs text-muted-foreground uppercase tracking-wide">{title}</span>
        </div>
        <div className={cn("font-bold tabular-nums text-2xl", color)}>{count}</div>
      </CardBody>
    </Card>
  );
}

function NewsCard({ news }: { news: NewsItem }) {
  const sentiment = SENTIMENT_COLORS[news.sentiment];
  return (
    <FeedEntry
      instrument={news.symbols.length ? news.symbols.slice(0, 3).map(formatStockSymbol).join(', ') : undefined}
      title={news.headline}
      reason={news.summary}
      metadata={<>
        <span>{news.source}</span>
        <FeedTime value={news.publishedAt} />
      </>}
      status={<>
        <Badge variant="default" size="sm" className={cn(sentiment.bg, sentiment.text)}>
          {news.sentimentSource === 'estimated' ? 'Estimated ' : ''}{news.sentiment}
        </Badge>
        <FeedStatus>{news.category}</FeedStatus>
      </>}
      actions={news.url && <Button variant="outline" size="sm" asChild>
        <a href={news.url} target="_blank" rel="noopener noreferrer" aria-label={`Read ${news.headline} at the source`}>
          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Read at source
        </a>
      </Button>}
    />
  );
}

function NewsSkeleton() {
  return (
    <Card className="card-dashboard">
      <CardBody className="p-lg">
        <div className="space-y-sm">
          <div className="h-6 bg-muted animate-pulse rounded w-3/4" />
          <div className="h-4 bg-muted animate-pulse rounded w-1/2" />
          <div className="h-4 bg-muted animate-pulse rounded w-1/3" />
          <div className="flex gap-md mt-md">
            <div className="h-8 w-24 bg-muted animate-pulse rounded" />
            <div className="h-8 w-24 bg-muted animate-pulse rounded" />
            <div className="h-8 w-24 bg-muted animate-pulse rounded" />
          </div>
        </div>
      </CardBody>
    </Card>
  );
}

export default News;
