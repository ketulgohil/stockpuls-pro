'use client';

import { useLocation } from 'react-router-dom';
import {
  Menu,
  Search,
  Bell,
  Sliders,
  HelpCircle,
  TrendingUp,
  TrendingDown,
  Wifi,
  WifiOff,
  User,
  Shield,
  Keyboard,
  ExternalLink,
} from 'lucide-react';
import { cn } from '@/components/ui/cn';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Tooltip } from '@/components/ui/tooltip';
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

interface TopbarProps {
  onOpenMobileMenu?: () => void;
  onOpenSearch?: () => void;
  onOpenHelp?: () => void;
}

interface MarketIndex {
  symbol: string;
  name: string;
  price: string;
  change: string;
  isPositive: boolean;
}

const MARKET_INDICES: MarketIndex[] = [
  { symbol: 'NIFTY50', name: 'NIFTY 50', price: '24,180.80', change: '+0.54%', isPositive: true },
  { symbol: 'BANKNIFTY', name: 'BANK NIFTY', price: '52,140.25', change: '+0.78%', isPositive: true },
  { symbol: 'SENSEX', name: 'SENSEX', price: '79,720.15', change: '+0.48%', isPositive: true },
  { symbol: 'INDIAVIX', name: 'INDIA VIX', price: '13.45', change: '-2.18%', isPositive: false },
];

export function Topbar({ onOpenMobileMenu, onOpenSearch, onOpenHelp }: TopbarProps) {
  const location = useLocation();
  const {
    sidebarCollapsed,
    density,
    setDensity,
    wsStatus,
    wsLatency,
  } = useAppStore();

  const currentNavItem = NAV_ITEMS.find(
    (item) => item.path === location.pathname || (item.path !== '/' && location.pathname.startsWith(item.path))
  );

  const pageTitle = currentNavItem ? currentNavItem.label : 'StockPulse Pro';

  return (
    <header
      className={cn(
        'sticky top-0 z-[var(--z-sticky)] h-14 bg-background/90 backdrop-blur-md border-b border-border',
        'flex items-center justify-between px-3 md:px-6 gap-3 transition-all duration-base',
        sidebarCollapsed ? 'lg:pl-20' : 'lg:pl-68'
      )}
      role="banner"
    >
      {/* Left: Mobile hamburger + Page Title */}
      <div className="flex items-center gap-3 min-w-0">
        <Button
          variant="ghost"
          size="icon"
          onClick={onOpenMobileMenu}
          aria-label="Open mobile navigation menu"
          className="lg:hidden flex-shrink-0"
        >
          <Menu className="h-5 w-5" />
        </Button>

        <div className="flex items-center gap-2 min-w-0">
          <h1 className="text-base md:text-lg font-semibold text-foreground truncate">
            {pageTitle}
          </h1>
          {currentNavItem?.featured && (
            <Badge variant="success" size="sm" className="hidden sm:inline-flex">
              LIVE
            </Badge>
          )}
        </div>
      </div>

      {/* Middle: Live Market Indices Ticker Strip (hidden on small screens) */}
      <div className="hidden xl:flex items-center gap-3 overflow-x-auto py-1 scrollbar-none" role="region" aria-label="Market Ticker">
        {MARKET_INDICES.map((idx) => (
          <div
            key={idx.symbol}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-muted/40 border border-border/50 text-xs font-mono shrink-0 hover:bg-muted/70 transition-colors cursor-pointer"
            title={`${idx.name}: ${idx.price} (${idx.change})`}
          >
            <span className="font-sans font-medium text-muted-foreground">{idx.name}</span>
            <span className="font-semibold text-foreground">{idx.price}</span>
            <span
              className={cn(
                'flex items-center gap-0.5 text-[11px] font-semibold',
                idx.isPositive ? 'text-bullish' : 'text-bearish'
              )}
            >
              {idx.isPositive ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
              {idx.change}
            </span>
          </div>
        ))}
      </div>

      {/* Right: Quick actions + Controls + Profile */}
      <div className="flex items-center gap-1.5 md:gap-2">
        {/* Global Quick Search Button */}
        <Button
          variant="outline"
          size="sm"
          onClick={onOpenSearch}
          className="hidden sm:flex items-center gap-2 text-xs text-muted-foreground h-8 px-2.5 bg-muted/30 hover:bg-muted"
          aria-label="Search symbols, tools, and commands"
        >
          <Search className="h-3.5 w-3.5" />
          <span className="hidden md:inline">Quick Search...</span>
          <kbd className="hidden md:inline-block pointer-events-none rounded border border-border bg-background px-1.5 py-0.5 text-[10px] font-mono text-muted-foreground">
            ⌘K
          </kbd>
        </Button>

        {/* WS Status Pill */}
        <Tooltip content={`WebSocket Status: ${wsStatus} (${wsLatency}ms round-trip)`} side="bottom">
          <div
            className={cn(
              'hidden sm:flex items-center gap-1.5 px-2 py-1 rounded-full text-xs font-mono border',
              wsStatus === 'connected'
                ? 'border-bullish/30 bg-bullish/10 text-bullish'
                : 'border-destructive/30 bg-destructive/10 text-destructive'
            )}
            role="status"
            aria-live="polite"
          >
            {wsStatus === 'connected' ? (
              <Wifi className="h-3 w-3" />
            ) : (
              <WifiOff className="h-3 w-3" />
            )}
            <span className="text-[11px] font-medium hidden md:inline">
              {wsStatus === 'connected' ? `${wsLatency}ms` : 'Offline'}
            </span>
          </div>
        </Tooltip>

        {/* Density Toggle Button */}
        <Tooltip content={`Density: ${density === 'compact' ? 'Compact (Current)' : 'Comfortable'}`} side="bottom">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setDensity(density === 'compact' ? 'comfortable' : 'compact')}
            aria-label="Toggle layout density"
            className="h-8 w-8 text-muted-foreground hover:text-foreground"
          >
            <Sliders className="h-4 w-4" />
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

        {/* Notifications Dropdown */}
        <DropdownMenu>
          <Tooltip content="Notifications & Alerts" side="bottom">
            <DropdownMenuTrigger>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Notifications"
                className="relative h-8 w-8 text-muted-foreground hover:text-foreground"
              >
                <Bell className="h-4 w-4" />
                <span className="absolute top-1 right-1 h-2 w-2 rounded-full bg-bullish animate-pulse" />
              </Button>
            </DropdownMenuTrigger>
          </Tooltip>
          <DropdownMenuContent align="end" className="w-80">
            <DropdownMenuLabel>Live Market Alerts</DropdownMenuLabel>
            <DropdownMenuSeparator />
            <div className="p-2 space-y-2 text-xs">
              <div className="p-2 rounded bg-muted/50 border border-border/40">
                <p className="font-semibold text-bullish">RELIANCE — Breakout Signal</p>
                <p className="text-muted-foreground text-[11px]">RSI 68.4 with 2.8x volume surge (15m)</p>
                <span className="text-[10px] text-muted-foreground">2 min ago</span>
              </div>
              <div className="p-2 rounded bg-muted/50 border border-border/40">
                <p className="font-semibold text-warning">HDFCBANK — ORB Range Tested</p>
                <p className="text-muted-foreground text-[11px]">Approaching 15m high resistance ₹1,745.00</p>
                <span className="text-[10px] text-muted-foreground">8 min ago</span>
              </div>
            </div>
            <DropdownMenuSeparator />
            <DropdownMenuItem className="text-center justify-center text-xs text-primary">
              View All Sentinel Alerts
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        {/* User Profile Menu */}
        <DropdownMenu>
          <DropdownMenuTrigger>
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8 rounded-full bg-primary/20 text-primary border border-primary/30"
              aria-label="User account menu"
            >
              <User className="h-4 w-4" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuLabel>
              <div className="flex flex-col space-y-1">
                <p className="text-sm font-semibold leading-none">Trader Pro</p>
                <p className="text-xs leading-none text-muted-foreground">upstox@connected.local</p>
              </div>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem className="gap-2">
              <Shield className="h-4 w-4" />
              <span>Sentinel Settings</span>
            </DropdownMenuItem>
            <DropdownMenuItem className="gap-2">
              <Keyboard className="h-4 w-4" />
              <span>Shortcuts Reference</span>
            </DropdownMenuItem>
            <DropdownMenuItem className="gap-2">
              <ExternalLink className="h-4 w-4" />
              <span>API Credentials</span>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem className="gap-2 text-destructive">
              <span>Disconnect Upstox</span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}
