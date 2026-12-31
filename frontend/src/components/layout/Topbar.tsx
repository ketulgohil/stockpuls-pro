import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ApiError } from '@/api/client';
import { formatResearchPriceChange } from '@/features/research/format';
import { formatTrialTime, paperAutoTrialOptions, paperTradeActivity } from '@/features/trading/paperAutoTrial';
import { formatStockSymbol } from '@/lib/stockSymbol';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Menu,
  Search,
  Bell,
  Sliders,
  HelpCircle,
  TrendingUp,
  TrendingDown,
  User,
  Shield,
  Keyboard,
  ExternalLink,
  Sun,
  Moon,
} from 'lucide-react';
import { cn } from '@/components/ui/cn';
import { Button } from '@/components/ui/button';
import { Tooltip } from '@/components/ui/tooltip';
import { Skeleton } from '@/components/ui/skeleton';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuLabel,
} from '@/components/ui/dropdown-menu';
import { useAppStore } from '@/stores/useAppStore';
import { NAV_ITEMS } from '@/config/navigation';
import type { MarketIndex } from '@/api/endpoints';
import { formatQuotePrice, MARKET_INDEX_LABELS, useLiveQuotes } from '@/api/liveQuotes';
import { MarketStatusBadge } from './MarketStatusBadge';
import { GlobalApiKeyButton } from './GlobalApiKeyButton';

interface TopbarProps {
  sidebarCollapsed: boolean;
  chartWorkspace: boolean;
  onOpenMobileMenu?: () => void;
  onOpenSearch?: () => void;
  onOpenHelp?: () => void;
}

function MarketIndexTicker({ indices }: { indices: MarketIndex[] }) {
  return (
    <div className="hidden min-w-0 xl:flex items-center gap-3 overflow-x-auto py-1 scrollbar-none" role="region" aria-label="Market Ticker">
      {indices.map((idx) => {
        // Handle both old and new field names for backward compatibility
        const changePct = idx.changePct ?? idx.changePercent ?? 0;
        const isPositive = idx.isPositive ?? (changePct >= 0);
        
        return (
          <Link
            key={idx.symbol}
            to={`/chart?symbol=${encodeURIComponent(idx.symbol)}`}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-muted/40 border border-border/50 text-xs font-mono shrink-0 whitespace-nowrap transition-colors hover:bg-muted/80 hover:border-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
            title={`Open ${idx.name} live chart — ${idx.price} (${changePct >= 0 ? '+' : ''}${changePct.toFixed(2)}%)`}
            aria-label={`Open ${idx.name} live chart`}
          >
            <span className="font-sans font-medium text-muted-foreground">{idx.name}</span>
            <span className="font-semibold text-foreground">{idx.price.toLocaleString()}</span>
            <span
              className={cn(
                'flex items-center gap-0.5 text-[11px] font-semibold',
                isPositive ? 'text-bullish' : 'text-bearish'
              )}
            >
              {isPositive ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
              {changePct >= 0 ? '+' : ''}{changePct.toFixed(2)}%
            </span>
          </Link>
        );
      })}
    </div>
  );
}

function MarketIndexTickerSkeleton() {
  return (
    <div className="hidden min-w-0 xl:flex items-center gap-3 overflow-x-auto py-1 scrollbar-none" role="region" aria-label="Market Ticker" aria-busy="true">
      {Array.from({ length: 4 }).map((_, i) => (
        <div key={i} className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-muted/40 border border-border/50 text-xs font-mono shrink-0">
          <Skeleton className="h-4 w-20" />
          <Skeleton className="h-4 w-24" />
          <Skeleton className="h-4 w-20" />
        </div>
      ))}
    </div>
  );
}

const PAPER_ACTIVITY_SEEN = 'paper-auto-trade-seen';

function PaperTradeNotifications() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(() => Number(localStorage.getItem(PAPER_ACTIVITY_SEEN)) || 0);
  const trial = useQuery({
    ...paperAutoTrialOptions,
    refetchInterval: query => query.state.error instanceof ApiError && query.state.error.status === 401 ? false : 15000,
  });
  const events = useMemo(() => paperTradeActivity(trial.data).slice(0, 6), [trial.data]);
  const newest = events[0]?.timestamp ?? 0;
  const unread = events.filter(event => event.timestamp > seen).length;
  const needsKey = trial.error instanceof ApiError && trial.error.status === 401;

  useEffect(() => {
    if (!open || newest <= seen) return;
    localStorage.setItem(PAPER_ACTIVITY_SEEN, String(newest));
    setSeen(newest);
  }, [open, newest, seen]);

  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <Tooltip content="Paper trade activity" side="bottom">
        <DropdownMenuTrigger
          aria-label={unread ? `Notifications, ${unread} unread paper trade events` : 'Notifications'}
          className="relative inline-flex h-10 w-10 sm:h-8 sm:w-8 cursor-pointer items-center justify-center rounded-md text-muted-foreground hover:bg-muted/60 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
        >
          <Bell className="h-4 w-4" aria-hidden="true" />
          {unread > 0 && <span aria-hidden="true" className="absolute right-0 top-0 rounded-full bg-primary px-1 text-[10px] font-semibold leading-4 text-primary-foreground">{unread}</span>}
        </DropdownMenuTrigger>
      </Tooltip>
      <span className="sr-only" role="status">{unread > 0 ? `${unread} unread paper trade events` : ''}</span>
      <DropdownMenuContent align="end" className="w-80 max-w-[calc(100vw-1rem)]">
        <DropdownMenuLabel>Paper trade activity</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <div className="max-h-[50vh] overflow-y-auto px-3 py-1 text-xs">
          {trial.isPending && <p className="py-2 text-muted-foreground">Loading paper trade activity…</p>}
          {trial.isError && <p className="py-2 text-warning">
            {needsKey ? 'Connect the paper trial to see trade notifications.' : 'Could not refresh paper trade activity.'}
          </p>}
          {!trial.isPending && !trial.isError && !events.length &&
            <p className="py-2 text-muted-foreground">Paper fills and exits will appear here.</p>}
          <ul className="divide-y divide-border">
            {events.map(event => <li key={event.id} className="space-y-1 py-2">
              <div className="flex items-start justify-between gap-2">
                <span className="font-semibold">{formatStockSymbol(event.symbol)}</span>
                <time dateTime={event.time} className="text-right text-[11px] text-muted-foreground">{formatTrialTime(event.time)} IST</time>
              </div>
              <p>{event.kind} · {event.quantity} shares{event.price === null ? '' : ` at ${formatQuotePrice(event.price)}`}</p>
              {event.reason && <p className="text-muted-foreground">
                {event.reason.toLowerCase().replaceAll('_', ' ')} · gross P&L {formatResearchPriceChange(event.pnl)}
              </p>}
            </li>)}
          </ul>
        </div>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => navigate('/paper-trading/auto-trade')}>Open Paper Auto Trade</DropdownMenuItem>
        <DropdownMenuItem onClick={() => navigate('/sentinel')}>Open Sentinel alerts</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function Topbar({ sidebarCollapsed, chartWorkspace, onOpenMobileMenu, onOpenSearch, onOpenHelp }: TopbarProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const {
    theme,
    setTheme,
    density,
    setDensity,
    chartIndexTicker,
  } = useAppStore();
  const isLight = theme === 'light';

  const currentNavItem = NAV_ITEMS.find(
    (item) => item.path === location.pathname || (item.path !== '/' && location.pathname.startsWith(item.path + '/'))
  );

  const pageTitle = currentNavItem?.label ?? 'Page not found';

  const showTicker = !chartWorkspace || chartIndexTicker;
  const quotes = useLiveQuotes(showTicker ? Object.keys(MARKET_INDEX_LABELS) : []);
  const marketIndices = Object.entries(MARKET_INDEX_LABELS).flatMap(([symbol, name]) => {
    const quote = quotes.data?.[symbol];
    return quote ? [{ symbol, name, price: quote.price, change: quote.change, changePct: quote.changePercent }] : [];
  });

  return (
    <header
      className={cn(
        'sticky top-0 z-[var(--z-sticky)] h-14 bg-background/90 backdrop-blur-md border-b border-border',
        'flex items-center justify-between px-2.5 sm:px-3 md:px-6 gap-2 sm:gap-3 transition-[margin,padding] duration-base',
        sidebarCollapsed ? 'lg:ml-16' : 'lg:ml-64'
      )}
      role="banner"
    >
      {/* Left: Mobile hamburger + Page Title */}
      <div className="flex min-w-0 items-center gap-2 xl:shrink-0">
        <Button
          variant="ghost"
          size="icon"
          onClick={onOpenMobileMenu}
          aria-label="Open mobile navigation menu"
          className="lg:hidden flex-shrink-0 h-10 w-10"
        >
          <Menu className="h-5 w-5" />
        </Button>

        <div className="flex items-center gap-2 min-w-0">
          <h1 className="text-base md:text-lg font-semibold text-foreground truncate">
            {pageTitle}
          </h1>
          <MarketStatusBadge />
        </div>
      </div>

      {!showTicker ? null : marketIndices.length > 0 ? (
        <MarketIndexTicker indices={marketIndices} />
      ) : quotes.isPending ? (
        <MarketIndexTickerSkeleton />
      ) : (
        <div className="hidden xl:flex px-3 py-1 text-xs text-muted-foreground" role="status">
          Market quotes unavailable
        </div>
      )}

      {/* Right: Quick actions + Controls + Profile */}
      <div className="flex shrink-0 items-center gap-0.5 sm:gap-1 md:gap-2">
        {/* Global Quick Search Button */}
        <Button
          variant="ghost"
          size="icon"
          onClick={onOpenSearch}
          className="sm:hidden h-10 w-10 text-muted-foreground hover:text-foreground"
          aria-label="Search symbols, tools, and commands"
        >
          <Search className="h-4 w-4" />
        </Button>
        <Button
          variant="outline"
          size="sm"
          onClick={onOpenSearch}
          className="hidden sm:flex items-center gap-2 text-xs text-muted-foreground h-8 px-2.5 bg-muted/30 hover:bg-muted"
          aria-label="Search symbols, tools, and commands"
        >
          <Search className="h-3.5 w-3.5" />
          <span className="hidden whitespace-nowrap md:inline">Quick Search…</span>
          <kbd className="hidden md:inline-block pointer-events-none rounded border border-border bg-background px-1.5 py-0.5 text-[10px] font-mono text-muted-foreground">
            ⌘K
          </kbd>
        </Button>

        {/* Density Toggle Button */}
        <Tooltip content={`Density: ${density === 'compact' ? 'Compact (Current)' : 'Comfortable'}`} side="bottom">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setDensity(density === 'compact' ? 'comfortable' : 'compact')}
            aria-label="Toggle layout density"
            className="hidden sm:inline-flex h-8 w-8 text-muted-foreground hover:text-foreground"
          >
            <Sliders className="h-4 w-4" />
          </Button>
        </Tooltip>

        {/* Theme Toggle */}
        <Tooltip content={isLight ? 'Switch to Dark Theme' : 'Switch to Light Theme'} side="bottom">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => {
              const next = isLight ? 'dark' : 'light';
              setTheme(next);
              try {
                const raw = localStorage.getItem('stockpulse-react-chart-v1');
                if (raw) {
                  const saved = JSON.parse(raw);
                  if (saved && saved.theme !== 'inherit') {
                    localStorage.setItem('stockpulse-react-chart-v1', JSON.stringify({ ...saved, theme: 'inherit' }));
                  }
                }
              } catch {
                // ignore storage errors
              }
            }}
            aria-label={isLight ? 'Switch to dark theme' : 'Switch to light theme'}
            className="hidden sm:inline-flex h-8 w-8 text-muted-foreground hover:text-foreground"
          >
            {isLight ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
          </Button>
        </Tooltip>

        {/* Help & Shortcuts Button */}
        <Tooltip content="Keyboard Shortcuts (?)" side="bottom">
          <Button
            variant="ghost"
            size="icon"
            onClick={onOpenHelp}
            aria-label="View keyboard shortcuts"
            className="h-8 w-8 text-muted-foreground hover:text-foreground hidden sm:flex"
          >
            <HelpCircle className="h-4 w-4" />
          </Button>
        </Tooltip>

        <GlobalApiKeyButton />

        <PaperTradeNotifications />

        {/* User Profile Menu */}
        <DropdownMenu>
          <DropdownMenuTrigger
            aria-label="User account menu"
            className="inline-flex items-center justify-center h-10 w-10 sm:h-8 sm:w-8 rounded-full bg-primary/20 text-primary border border-primary/30 hover:bg-primary/30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            <User className="h-4 w-4" />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuLabel>
              <div className="flex flex-col space-y-1">
                <p className="text-sm font-semibold leading-none">Workspace</p>
              </div>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              className="gap-2 sm:hidden"
              onClick={() => {
                const next = isLight ? 'dark' : 'light';
                setTheme(next);
                try {
                  const raw = localStorage.getItem('stockpulse-react-chart-v1');
                  if (raw) {
                    const saved = JSON.parse(raw);
                    if (saved && saved.theme !== 'inherit') {
                      localStorage.setItem('stockpulse-react-chart-v1', JSON.stringify({ ...saved, theme: 'inherit' }));
                    }
                  }
                } catch {
                  // ignore storage errors
                }
              }}
            >
              {isLight ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
              <span>{isLight ? 'Dark theme' : 'Light theme'}</span>
            </DropdownMenuItem>
            <DropdownMenuItem
              className="gap-2 sm:hidden"
              onClick={() => setDensity(density === 'compact' ? 'comfortable' : 'compact')}
            >
              <Sliders className="h-4 w-4" />
              <span>Density: {density === 'compact' ? 'Compact' : 'Comfortable'}</span>
            </DropdownMenuItem>
            <DropdownMenuSeparator className="sm:hidden" />
            <DropdownMenuItem className="gap-2" onClick={() => navigate('/sentinel')}>
              <Shield className="h-4 w-4" />
              <span>Sentinel alerts</span>
            </DropdownMenuItem>
            <DropdownMenuItem className="gap-2" onClick={onOpenHelp}>
              <Keyboard className="h-4 w-4" />
              <span>Shortcuts Reference</span>
            </DropdownMenuItem>
            <DropdownMenuItem className="gap-2" onClick={() => navigate('/tools')}>
              <ExternalLink className="h-4 w-4" />
              <span>Trading utilities</span>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem className="gap-2" onClick={() => navigate('/upstox')}>
              <span>Open Upstox</span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}