import type { LucideIcon } from 'lucide-react';
import {
  LayoutDashboard,
  Briefcase,
  Activity,
  Search,
  ArrowLeftRight,
  RotateCcw,
  Newspaper,
  LineChart,
  Sparkles,
  ShieldAlert,
  Flame,
  FlaskConical,
  Compass,
  Grid,
  Rocket,
  BookOpen,
  Bookmark,
  Wrench,
} from 'lucide-react';

export interface NavItem {
  id: string;
  label: string;
  path: string;
  icon: LucideIcon;
  category: 'core' | 'intelligence' | 'desks' | 'tools' | 'assets';
  badge?: string;
  badgeVariant?: 'default' | 'success' | 'warning' | 'destructive' | 'info';
  featured?: boolean;
}

export interface NavCategory {
  key: string;
  label: string;
  items: NavItem[];
}

export const NAV_ITEMS: NavItem[] = [
  // Daily Flow
  {
    id: 'dashboard',
    label: 'Dashboard',
    path: '/',
    icon: LayoutDashboard,
    category: 'core',
  },
  {
    id: 'chart',
    label: 'Live Chart',
    path: '/chart',
    icon: LineChart,
    category: 'core',
    featured: true,
    badge: 'LIVE',
    badgeVariant: 'success',
  },
  {
    id: 'market',
    label: 'Market Pulse',
    path: '/market',
    icon: Activity,
    category: 'core',
  },
  {
    id: 'screener',
    label: 'Stock Screener',
    path: '/screener',
    icon: Search,
    category: 'core',
  },
  {
    id: 'watchlist',
    label: 'Watchlist',
    path: '/watchlist',
    icon: Bookmark,
    category: 'core',
  },
  {
    id: 'portfolio',
    label: 'Portfolio',
    path: '/portfolio',
    icon: Briefcase,
    category: 'core',
  },

  // Trading Desks
  {
    id: 'paper-trading',
    label: 'Paper Trading',
    path: '/paper-trading',
    icon: BookOpen,
    category: 'desks',
    badge: 'SIM',
    badgeVariant: 'info',
  },
  {
    id: 'upstox',
    label: 'Upstox Intraday',
    path: '/upstox',
    icon: Flame,
    category: 'desks',
  },
  {
    id: 'traderdesk',
    label: 'Trader Desk (10-Step)',
    path: '/traderdesk',
    icon: Compass,
    category: 'desks',
  },
  {
    id: 'backtest',
    label: 'Strategy Backtest',
    path: '/backtest',
    icon: RotateCcw,
    category: 'desks',
  },

  // Research & Lab
  {
    id: 'strategy-lab',
    label: 'Strategy Lab',
    path: '/strategy-lab',
    icon: FlaskConical,
    category: 'intelligence',
  },
  {
    id: 'sentinel',
    label: 'Sentinel AI Desk',
    path: '/sentinel',
    icon: ShieldAlert,
    category: 'intelligence',
  },
  {
    id: 'ai-analysis',
    label: 'AI Analysis',
    path: '/ai-analysis',
    icon: Sparkles,
    category: 'intelligence',
  },
  {
    id: 'news',
    label: 'Market News',
    path: '/news',
    icon: Newspaper,
    category: 'intelligence',
  },

  // Tools
  {
    id: 'heatmap',
    label: 'Market Heatmap',
    path: '/heatmap',
    icon: Grid,
    category: 'tools',
  },
  {
    id: 'compare',
    label: 'Stock Comparison',
    path: '/compare',
    icon: ArrowLeftRight,
    category: 'tools',
  },
  {
    id: 'tools',
    label: 'Trading Utilities',
    path: '/tools',
    icon: Wrench,
    category: 'tools',
  },
  {
    id: 'ipo',
    label: 'IPO Tracker',
    path: '/ipo',
    icon: Rocket,
    category: 'tools',
  },
  {
    id: 'system-health',
    label: 'System Health',
    path: '/system-health',
    icon: Activity,
    category: 'tools',
  },
];

export const NAV_CATEGORIES: NavCategory[] = [
  {
    key: 'core',
    label: 'Daily Flow',
    items: NAV_ITEMS.filter((i) => i.category === 'core'),
  },
  {
    key: 'desks',
    label: 'Trading Desks',
    items: NAV_ITEMS.filter((i) => i.category === 'desks'),
  },
  {
    key: 'intelligence',
    label: 'Research & Lab',
    items: NAV_ITEMS.filter((i) => i.category === 'intelligence'),
  },
  {
    key: 'tools',
    label: 'Tools',
    items: NAV_ITEMS.filter((i) => i.category === 'tools'),
  },
];
