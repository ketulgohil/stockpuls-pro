'use client';

import { useState, useCallback, useEffect, useMemo } from 'react';
import { Newspaper, Filter, Search, RefreshCw, ExternalLink, Calendar, TrendingUp, TrendingDown, AlertTriangle, Tag, BookOpen, Zap } from 'lucide-react';
import { Card, CardBody } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { cn } from '@/components/ui/cn';

type NewsCategory = 'market' | 'earnings' | 'ipo' | 'macro' | 'sector' | 'regulatory' | 'all';
type NewsSentiment = 'bullish' | 'bearish' | 'neutral';

interface NewsItem {
  id: string;
  headline: string;
  summary: string;
  source: string;
  url: string;
  publishedAt: string;
  category: NewsCategory;
  sentiment: NewsSentiment;
  symbols: string[];
  tags: string[];
  imageUrl?: string;
}

const MOCK_NEWS: NewsItem[] = [
  {
    id: '1',
    headline: 'Nifty 50 hits fresh all-time high as banking, IT stocks surge',
    summary: 'Benchmark index crosses 24,500 led by HDFC Bank, ICICI Bank, and TCS. FII inflows continue for 5th consecutive session.',
    source: 'Economic Times',
    url: 'https://economictimes.indiatimes.com/markets/stocks/news',
    publishedAt: '2024-11-27T10:30:00Z',
    category: 'market',
    sentiment: 'bullish',
    symbols: ['NIFTY50', 'HDFCBANK', 'ICICIBANK', 'TCS'],
    tags: ['All-time High', 'FII Buying', 'Banking Rally'],
  },
  {
    id: '2',
    headline: 'Reliance Q3 net profit rises 12% to ₹19,200 cr, beats estimates',
    summary: 'O2C margins improve, retail and digital services show strong growth. Board declares interim dividend of ₹10/share.',
    source: 'Moneycontrol',
    url: 'https://www.moneycontrol.com/news/business/earnings',
    publishedAt: '2024-11-27T09:45:00Z',
    category: 'earnings',
    sentiment: 'bullish',
    symbols: ['RELIANCE'],
    tags: ['Beat Estimates', 'Dividend', 'O2C Margin'],
  },
  {
    id: '3',
    headline: 'TCS Q3 results: Net profit up 8% at ₹11,200 cr, revenue grows 4.5%',
    summary: 'IT major maintains FY25 revenue growth guidance of 8-10% in constant currency. Deal TCV at $8.1B.',
    source: 'Business Standard',
    url: 'https://www.business-standard.com/markets',
    publishedAt: '2024-11-27T09:15:00Z',
    category: 'earnings',
    sentiment: 'bullish',
    symbols: ['TCS'],
    tags: ['Guidance Maintained', 'Strong Deal Wins'],
  },
  {
    id: '4',
    headline: 'SBI Q3 profit jumps 28% to ₹17,200 cr, asset quality improves',
    summary: 'Net interest margin stable at 3.4%. Gross NPA ratio declines to 2.12%. Credit growth at 15.2% YoY.',
    source: 'Mint',
    url: 'https://www.livemint.com/market',
    publishedAt: '2024-11-27T08:50:00Z',
    category: 'earnings',
    sentiment: 'bullish',
    symbols: ['SBIN'],
    tags: ['Asset Quality', 'NIM Stable', 'Credit Growth'],
  },
  {
    id: '5',
    headline: 'Infosys cuts FY25 revenue guidance to 4-7% from 4-7.5%',
    summary: 'Q3 net profit falls 7% YoY to ₹6,100 cr. Large deal wins slow down. Voluntary attrition drops to 12.6%.',
    source: 'Reuters',
    url: 'https://www.reuters.com/markets',
    publishedAt: '2024-11-27T08:30:00Z',
    category: 'earnings',
    sentiment: 'bearish',
    symbols: ['INFY'],
    tags: ['Guidance Cut', 'Margin Pressure'],
  },
  {
    id: '6',
    headline: 'Three IPOs to hit market next week, aiming to raise ₹8,500 cr',
    summary: 'Hyundai Motor India, Swiggy, and NTPC Green Energy IPOs lined up. Grey market premiums strong for all three.',
    source: 'CNBC TV18',
    url: 'https://www.cnbctv18.com/market',
    publishedAt: '2024-11-27T07:45:00Z',
    category: 'ipo',
    sentiment: 'bullish',
    symbols: [],
    tags: ['Upcoming IPOs', 'GMP Strong', 'Large Issues'],
  },
  {
    id: '7',
    headline: 'RBI keeps repo rate unchanged at 6.5%, maintains withdrawal of accommodation stance',
    summary: 'MPC votes 5:1 to hold rates. FY25 GDP growth projected at 7.2%. Inflation forecast raised to 4.8% for Q3.',
    source: 'RBI Press Release',
    url: 'https://www.rbi.org.in',
    publishedAt: '2024-11-27T07:00:00Z',
    category: 'macro',
    sentiment: 'neutral',
    symbols: ['BANKNIFTY'],
    tags: ['Rate Hold', 'GDP Growth', 'Inflation'],
  },
  {
    id: '8',
    headline: 'Auto sector: December sales estimates mixed, inventory correction continues',
    summary: '2W segment shows recovery signs. PV inventory at 45-50 days. Discounts rising ahead of year-end.',
    source: 'Auto Components India',
    url: 'https://auto.economictimes.indiatimes.com',
    publishedAt: '2024-11-26T18:30:00Z',
    category: 'sector',
    sentiment: 'neutral',
    symbols: ['MARUTI', 'TATAMOTORS', 'M&M', 'BAJAJ-AUTO'],
    tags: ['Inventory', 'Discounts', '2W Recovery'],
  },
  {
    id: '9',
    headline: 'SEBI proposes tighter F&O norms, higher lot sizes for index derivatives',
    summary: 'New framework aims to protect retail investors. Minimum contract value raised to ₹15L. Weekly expiries limited.',
    source: 'SEBI Consultation Paper',
    url: 'https://www.sebi.gov.in',
    publishedAt: '2024-11-26T16:00:00Z',
    category: 'regulatory',
    sentiment: 'bearish',
    symbols: ['NIFTY50', 'BANKNIFTY'],
    tags: ['F&O Norms', 'Retail Protection', 'Lot Size Hike'],
  },
  {
    id: '10',
    headline: 'Pharma sector: US FDA approvals surge, CDMO space sees strong demand',
    summary: 'Indian pharma gets 15 ANDA approvals in November. CDMO revenue growth 25% YoY. PLI scheme benefits visible.',
    source: 'PharmaBiz',
    url: 'https://www.pharmabiz.com',
    publishedAt: '2024-11-26T14:30:00Z',
    category: 'sector',
    sentiment: 'bullish',
    symbols: ['SUNPHARMA', 'DRREDDY', 'CIPLA', 'AUROPHARMA'],
    tags: ['FDA Approvals', 'CDMO Growth', 'PLI Scheme'],
  },
  {
    id: '11',
    headline: 'FIIs net buyers for 5th straight day, pump ₹1,247 cr in Indian equities',
    summary: 'DIIs turn sellers at ₹892 cr. Monthly FII tally positive at ₹18,500 cr. Banking, auto, capital goods see inflows.',
    source: 'NSE Data',
    url: 'https://www.nseindia.com',
    publishedAt: '2024-11-27T11:00:00Z',
    category: 'market',
    sentiment: 'bullish',
    symbols: ['NIFTY50'],
    tags: ['FII Buying', 'DII Selling', 'Monthly Tally'],
  },
  {
    id: '12',
    headline: 'India VIX falls below 13, lowest in 8 months, indicating calm',
    summary: 'Volatility index drops 8% intraday. Put-call ratio at 1.2. Options data suggests range-bound trade ahead.',
    source: 'BloombergQuint',
    url: 'https://www.bloombergquint.com',
    publishedAt: '2024-11-27T10:45:00Z',
    category: 'market',
    sentiment: 'bullish',
    symbols: ['INDIAVIX'],
    tags: ['Low Volatility', 'PCR', 'Range Bound'],
  },
  {
    id: '13',
    headline: 'Adani Group stocks rally 3-7% after US court dismisses bribery case concerns',
    summary: 'Adani Enterprises, Adani Ports, Adani Green lead gains. Market cap addition of ₹45,000 cr in single session.',
    source: 'ET Now',
    url: 'https://www.etnownews.com',
    publishedAt: '2024-11-27T10:15:00Z',
    category: 'market',
    sentiment: 'bullish',
    symbols: ['ADANIENT', 'ADANIPORTS', 'ADANIGREEN'],
    tags: ['Legal Relief', 'Market Cap Gain'],
  },
  {
    id: '14',
    headline: 'Metal sector: China stimulus hopes lift steel prices, Indian mills benefit',
    summary: 'HRC prices up 4% WoW. Tata Steel, JSW Steel, JSPL see target upgrades. Export duty removal talks progress.',
    source: 'Steel Mint',
    url: 'https://www.steelmint.com',
    publishedAt: '2024-11-26T15:00:00Z',
    category: 'sector',
    sentiment: 'bullish',
    symbols: ['TATASTEEL', 'JSWSTEEL', 'JINDALSTEL', 'SAIL'],
    tags: ['China Stimulus', 'Price Hike', 'Export Duty'],
  },
  {
    id: '15',
    headline: 'HDFC AMC launches Nifty 50 ETF with 0.02% expense ratio, lowest in industry',
    summary: 'New fund offer opens Dec 2. Passive investing AUM crosses ₹7.5L cr. ETF flows accelerate in 2024.',
    source: 'Value Research',
    url: 'https://www.valueresearchonline.com',
    publishedAt: '2024-11-26T12:30:00Z',
    category: 'market',
    sentiment: 'bullish',
    symbols: [],
    tags: ['Low Cost ETF', 'Passive Investing', 'NFO'],
  },
];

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

const formatDate = (dateStr: string): string => {
  const date = new Date(dateStr);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffMins = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);
  const diffDays = Math.floor(diffMs / 86400000);

  if (diffMins < 1) return 'Just now';
  if (diffMins < 60) return `${diffMins}m ago`;
  if (diffHours < 24) return `${diffHours}h ago`;
  if (diffDays < 7) return `${diffDays}d ago`;
  return date.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
};

export function News() {
  const [isLoading, setIsLoading] = useState(true);
  const [category, setCategory] = useState<NewsCategory>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState<'latest' | 'sentiment'>('latest');
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    try {
      await new Promise(resolve => setTimeout(resolve, 300));
      setLastUpdated(new Date());
    } catch {
      // Error handling
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const filteredNews = useMemo(() => {
    let result = [...MOCK_NEWS];

    if (category !== 'all') {
      result = result.filter(n => n.category === category);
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
        return sentimentOrder[a.sentiment] - sentimentOrder[b.sentiment];
      });
    } else {
      result.sort((a, b) => new Date(b.publishedAt).getTime() - new Date(a.publishedAt).getTime());
    }

    return result;
  }, [category, searchQuery, sortBy]);

  const sentimentCounts = useMemo(() => ({
    bullish: MOCK_NEWS.filter(n => n.sentiment === 'bullish').length,
    bearish: MOCK_NEWS.filter(n => n.sentiment === 'bearish').length,
    neutral: MOCK_NEWS.filter(n => n.sentiment === 'neutral').length,
  }), []);

  return (
    <div className="space-y-lg md:space-y-xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-md">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-sm">
            <Newspaper className="h-6 w-6 text-primary" aria-hidden="true" />
            Financial News & Sentiment
          </h1>
          <p className="text-sm text-muted-foreground mt-xs">
            Aggregated news from NSE, BSE, SEBI filings, and premium wires with NLP sentiment scoring
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <Button variant="outline" size="sm" onClick={fetchData} disabled={isLoading}>
            <RefreshCw className={cn('h-4 w-4', isLoading && 'animate-spin')} />
            Refresh
          </Button>
          <span className="text-xs text-muted-foreground hidden sm:inline">
            Updated: {lastUpdated.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
          </span>
        </div>
      </div>

      {/* Sentiment Summary */}
      <div className="grid grid-cols-3 gap-md">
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
                placeholder="Search headlines, symbols, tags..."
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                className="pl-10 h-9"
              />
            </div>
            <div className="flex flex-wrap gap-sm">
              {CATEGORIES.map((cat) => (
                <Button
                  key={cat.value}
                  variant={category === cat.value ? 'primary' : 'outline'}
                  size="sm"
                  onClick={() => setCategory(cat.value)}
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
                placeholder="Sort"
                size="sm"
                className="w-36"
              />
            </div>
          </div>
        </CardBody>
      </Card>

      {/* News Feed */}
      {!isLoading && (
        <div className="space-y-md">
          {filteredNews.map((news, index) => (
            <NewsCard key={news.id} news={news} index={index} />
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
            <p className="text-muted-foreground">No news matches your filters</p>
            <p className="text-xs text-muted-foreground/70 mt-xs">Try adjusting your search or category</p>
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
        <div className="font-bold font-mono text-2xl" style={{ color }}>{count}</div>
      </CardBody>
    </Card>
  );
}

function NewsCard({ news, index }: { news: NewsItem; index: number }) {
  const sentimentConfig = SENTIMENT_COLORS[news.sentiment];
  const SentimentIcon = sentimentConfig.icon;

  return (
    <Card className={cn('card-dashboard hover:shadow-2 transition-shadow', index % 2 === 0 ? 'bg-muted/20' : '')}>
      <CardBody className="p-lg">
        <div className="flex flex-col sm:flex-row sm:items-start gap-md">
          <div className="flex-1 min-w-0">
            <div className="flex items-start justify-between gap-md mb-sm">
              <div className="flex-1">
                <p className="text-lg font-semibold text-foreground leading-snug">{news.headline}</p>
                <p className="text-sm text-muted-foreground mt-sm line-clamp-2">{news.summary}</p>
              </div>
              <div className="flex items-center gap-sm">
                <Badge variant="default" size="sm" className={cn(sentimentConfig.bg, sentimentConfig.text, 'text-[10px]')}>
                  <SentimentIcon className="h-2.5 w-2.5 mr-1" />
                  {news.sentiment.charAt(0).toUpperCase() + news.sentiment.slice(1)}
                </Badge>
                <Badge variant="default" size="sm" className="text-[10px] text-muted-foreground">
                  {news.category.charAt(0).toUpperCase() + news.category.slice(1)}
                </Badge>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-md text-xs text-muted-foreground">
              <span className="flex items-center gap-1">
                <Newspaper className="h-3 w-3" />
                {news.source}
              </span>
              <span className="flex items-center gap-1">
                <Calendar className="h-3 w-3" />
                {formatDate(news.publishedAt)}
              </span>
              {news.symbols.length > 0 && (
                <span className="flex items-center gap-1">
                  <Tag className="h-3 w-3" />
                  {news.symbols.slice(0, 3).join(', ')}
                  {news.symbols.length > 3 && ` +${news.symbols.length - 3}`}
                </span>
              )}
              {news.tags.length > 0 && (
                <span className="flex items-center gap-1 text-primary">
                  {news.tags.slice(0, 2).map(tag => (
                    <Badge key={tag} variant="default" size="sm" className="text-[10px]">{tag}</Badge>
                  ))}
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-col items-end gap-sm sm:flex-row sm:items-center shrink-0">
            <a
              href={news.url}
              target="_blank"
              rel="noopener noreferrer"
              className="btn-primary text-sm px-md py-sm flex items-center gap-1"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Read More
            </a>
          </div>
        </div>
      </CardBody>
    </Card>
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