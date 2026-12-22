import type { LucideIcon } from 'lucide-react';
import {
  LayoutDashboard,
  Briefcase,
  Activity,
  Search,
  Zap,
  Layers,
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
  Calculator,
  BookOpen,
  Bookmark,
  BarChart2,
  Wrench,
  Coins,
  Building2,
  FileSpreadsheet,
  Wallet,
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
  // Core
  {
    id: 'dashboard',
    label: 'Dashboard',
    path: '/',
    icon: LayoutDashboard,
    category: 'core',
  },
  {
    id: 'portfolio',
    label: 'Portfolio',
    path: '/portfolio',
    icon: Briefcase,
    category: 'core',
  },
  {
    id: 'market',
    label: 'Market Pulse',
    path: '/market',
    icon: Activity,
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

  // Intelligence & Signals
  {
    id: 'strategy-lab',
    label: 'Strategy Lab',
    path: '/strategy-lab',
    icon: FlaskConical,
    category: 'intelligence',
  },
  {
    id: 'signals',
    label: 'AI Signals',
    path: '/signals',
    icon: Zap,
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

  // Specialized Trading Desks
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
    id: 'paper-trading',
    label: 'Paper Trading',
    path: '/paper-trading',
    icon: BookOpen,
    category: 'desks',
    badge: 'SIM',
    badgeVariant: 'info',
  },
  {
    id: 'backtest',
    label: 'Strategy Backtest',
    path: '/backtest',
    icon: RotateCcw,
    category: 'desks',
  },

  // Analysis & Tools
  {
    id: 'sectors',
    label: 'Sector Performance',
    path: '/sectors',
    icon: Layers,
    category: 'tools',
  },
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
    id: 'analysis',
    label: 'Deep Analytics',
    path: '/analysis',
    icon: BarChart2,
    category: 'tools',
  },
  {
    id: 'calculators',
    label: 'Trading Calculators',
    path: '/calculators',
    icon: Calculator,
    category: 'tools',
  },
  {
    id: 'tools',
    label: 'Trading Utilities',
    path: '/tools',
    icon: Wrench,
    category: 'tools',
  },

  // Asset Classes & Investments
  {
    id: 'ipo',
    label: 'IPO Tracker',
    path: '/ipo',
    icon: Rocket,
    category: 'assets',
  },
  {
    id: 'gold',
    label: 'Commodities & Gold',
    path: '/gold',
    icon: Coins,
    category: 'assets',
  },
  {
    id: 'mutual-funds',
    label: 'Mutual Funds',
    path: '/mutual-funds',
    icon: Building2,
    category: 'assets',
  },
  {
    id: 'results',
    label: 'Quarterly Results',
    path: '/results',
    icon: FileSpreadsheet,
    category: 'assets',
  },
  {
    id: 'invest',
    label: 'Wealth & Invest',
    path: '/invest',
    icon: Wallet,
    category: 'assets',
  },
];

export const NAV_CATEGORIES: NavCategory[] = [
  {
    key: 'core',
    label: 'Market Intelligence',
    items: NAV_ITEMS.filter((i) => i.category === 'core'),
  },
  {
    key: 'intelligence',
    label: 'AI & Signals',
    items: NAV_ITEMS.filter((i) => i.category === 'intelligence'),
  },
  {
    key: 'desks',
    label: 'Execution Desks',
    items: NAV_ITEMS.filter((i) => i.category === 'desks'),
  },
  {
    key: 'tools',
    label: 'Analytics & Tools',
    items: NAV_ITEMS.filter((i) => i.category === 'tools'),
  },
  {
    key: 'assets',
    label: 'Asset Classes',
    items: NAV_ITEMS.filter((i) => i.category === 'assets'),
  },
];
