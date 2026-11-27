# StockPulse Pro — Frontend Migration Plan
## Vite + React 19 + TypeScript + Tailwind CSS v4

---

## 1. Design System (Source of Truth)

### Design Dial Settings
| Dial | Value | Rationale |
|------|-------|-----------|
| **Variance** | 6/10 | Balanced modern — professional but not sterile |
| **Motion** | 6/10 | Standard — meaningful micro-interactions, respect `prefers-reduced-motion` |
| **Density** | 8/10 | Dense/dashboard — 8-32px spacing scale for data-heavy views |

### Pattern: **Enterprise Gateway** → Adapted to **Trading Terminal**
- Mega-menu sidebar (collapsible) for 25+ tabs
- Trust signals: live WebSocket badge, latency indicator, connection health
- Primary CTA per view: "Load Chart", "Run Scan", "Place Order"

### Style: **Dark Mode (OLED)** — Primary
- Light mode: not recommended (trading terminals are dark-native)
- Color tokens defined below

### Color Palette (CSS Variables)
```css
:root {
  /* Core — OLED Dark */
  --color-primary:       #0F172A;  /* slate-950 */
  --color-on-primary:    #FFFFFF;
  --color-secondary:     #1E293B;  /* slate-800 */
  --color-on-secondary:  #FFFFFF;
  --color-background:    #020617;  /* slate-950 deeper */
  --color-foreground:    #F8FAFC;  /* slate-50 */
  --color-card:          #0E1223;  /* slate-900/80 */
  --color-card-foreground: #F8FAFC;
  --color-muted:         #1A1E2F;
  --color-muted-foreground: #94A3B8; /* slate-400 */
  --color-border:        #334155;  /* slate-700 */

  /* Semantic — Trading */
  --color-accent:        #22C55E;  /* green-500 — bullish, positive P&L, buy */
  --color-on-accent:     #0F172A;
  --color-destructive:   #EF4444;  /* red-500 — bearish, negative P&L, sell */
  --color-on-destructive: #000000;
  --color-warning:       #F59E0B;  /* amber-500 — caution, pending */
  --color-info:          #3B82F6;  /* blue-500 — neutral info, links */

  /* Chart-specific */
  --color-bullish:       #26A69A;  /* teal-600 — filled candle */
  --color-bearish:       #EF5350;  /* red-400 — hollow candle */
  --color-volume:        rgba(59,130,246,0.4); /* blue-500/40 */

  /* Focus & Ring */
  --color-ring:          #FFFFFF;
  --color-focus-ring:    #22C55E;

  /* Spacing Scale (Density 8) — 4px base */
  --space-1: 4px;   --space-2: 8px;   --space-3: 12px;  --space-4: 16px;
  --space-5: 20px;  --space-6: 24px;  --space-7: 28px;  --space-8: 32px;
  --space-10: 40px; --space-12: 48px; --space-16: 64px; --space-20: 80px;

  /* Radius */
  --radius-sm: 4px;   --radius-md: 6px;   --radius-lg: 8px;   --radius-xl: 12px;
  --radius-full: 9999px;

  /* Shadows (Elevation Scale) */
  --shadow-1: 0 1px 2px rgba(0,0,0,0.3);
  --shadow-2: 0 4px 6px rgba(0,0,0,0.4);
  --shadow-3: 0 10px 15px rgba(0,0,0,0.4);
  --shadow-4: 0 20px 25px rgba(0,0,0,0.5);
  --shadow-glow: 0 0 10px currentColor;

  /* Transitions (Motion 6) */
  --duration-fast: 120ms;
  --duration-base: 200ms;
  --duration-slow: 300ms;
  --ease-out: cubic-bezier(0.33, 1, 0.68, 1);      /* decelerate on enter */
  --ease-in: cubic-bezier(0.68, 0, 0.32, 1);        /* accelerate on exit */
  --ease-spring: cubic-bezier(0.34, 1.56, 0.64, 1); /* back.out(1.4) for stagger */

  /* Z-Index Scale */
  --z-base: 0;
  --z-dropdown: 100;
  --z-sticky: 200;
  --z-modal-backdrop: 400;
  --z-modal: 500;
  --z-popover: 600;
  --z-toast: 1000;
}
```

### Typography
- **Mono (Data/Code):** `Fira Code` — prices, P&L, timestamps, order IDs
- **Sans (UI/Body):** `Fira Sans` — labels, buttons, navigation, descriptions
- **Scale:** 12 / 14 / 16 / 18 / 24 / 32 (rem-based, `font-display: swap`)

### Icon System
- **Primary:** `lucide-react` (stroke 1.5, consistent 24×24)
- **Fallback:** `@heroicons/react/24/outline` for gaps
- **Never:** emoji as structural icons

---

## 2. Information Architecture

### Top-Level Navigation (Sidebar — Collapsible)
```
┌─ StockPulse Pro ──────────────────┐
│ ◈  Market Intelligence            │
├───────────────────────────────────┤
│ ◉  Dashboard          ← Home      │
│ ▣  Portfolio                       │
│ ◎  Market                          │
│ ⌕  Screener                        │
│ ⚡  Signals                         │
│ ⬡  Sectors                         │
│ ⇔  Compare                         │
│ ↺  Backtest                        │
│ ◻  News                            │
│ 📊  Live Chart          ★ Featured │
│ ◈  AI Analysis                     │
│ 🧠  AI Intelligence Desk (Sentinel)│
│ ⚡  Upstox Intraday Desk            │
│ 🧭  Trader Desk                      │
│ ▦  Heatmap                          │
│ ★  IPO                              │
│ =#  Calculators                     │
│ ☰  More                             │
├───────────────────────────────────┤
│ 📋  Paper Trading                   │
│ ★  Watchlist                        │
│ ◈  Analysis                         │
│ ⚙  Tools                            │
│ ⬡  Gold                             │
│ ◈  Mutual Funds                     │
│ ◻  Results                          │
│ ◈  Invest                           │
├───────────────────────────────────┤
│  Live Mode ● WS: Connected         │
│  v5.1.0                            │
└───────────────────────────────────┘
```

### Sub-Navigation Patterns
| Parent Tab | Sub-Tabs | Pattern |
|------------|----------|---------|
| Upstox Intraday | Scanner, ORB, Signals, Paper, Backtest | Horizontal pill tabs |
| Trader Desk | 1-10 steps | Numbered stepper (vertical mobile, horizontal desktop) |
| Paper Trading | Orders, Positions, Analytics, Journal, Equity, Capital, Auto-Trade | Horizontal tabs |

### Deep Linking (All Tabs Addressable)
```
/dashboard
/portfolio
/market
/screener
/signals
/sectors
/compare
/backtest
/news
/chart?symbol=RELIANCE&tf=1d
/ai
/sentinel
/upstox?tab=scanner
/traderdesk?step=1
/paper-trading?tab=analytics
/watchlist
/heatmap
/ipo
/calculators
```

---

## 3. Component Architecture

### Shared UI Primitives (`src/components/ui/`)
```
Button, IconButton, Input, Select, Checkbox, Radio, Switch
Card, CardHeader, CardBody, CardFooter
Table, TableHeader, TableRow, TableCell, TableSkeleton
Tabs, TabList, TabTrigger, TabContent
Drawer, Modal, Popover, Tooltip, Toast
Badge, Avatar, Separator, Skeleton, Spinner
Tooltip, DropdownMenu, ContextMenu
VirtualizedList, VirtualizedTable (TanStack Virtual)
```

### Domain Components (`src/components/<domain>/`)
```
chart/
  ChartCanvas.tsx           // lightweight-charts wrapper
  ChartToolbar.tsx          // timeframe, indicators, drawing tools
  ChartWatchlist.tsx        // sidebar watchlist
  ChartTelemetry.tsx        // ORB levels, indicators, bar timer

paper-trading/
  OrderTerminal.tsx
  PositionsTable.tsx
  AnalyticsDashboard.tsx
  TradeJournal.tsx
  EquityCurve.tsx
  CapitalManagement.tsx
  AutoTradeConfig.tsx

sentinel/
  InvestigationPanel.tsx
  RoutineTriggers.tsx
  AlertFeed.tsx
  DigestCards.tsx

traderdesk/
  SessionStrip.tsx
  ScannerPanel.tsx
  EntryTimer.tsx
  ExitPlanner.tsx
  PositionSizer.tsx
  RiskCheck.tsx
  OrderDesk.tsx
  TimeMachine.tsx
```

### Layout Components
```
AppShell.tsx           // Sidebar + Main + Topbar
Sidebar.tsx            // Collapsible, keyboard navigable
Topbar.tsx             // Search, current stock, auth, refresh
TabRouter.tsx          // Deep-link aware tab switching
```

---

## 4. State Management

### Global Stores (Zustand)
```typescript
// stores/useAppStore.ts
interface AppState {
  // Auth
  apiKey: string | null;
  setApiKey: (key: string) => void;
  clearApiKey: () => void;

  // WebSocket
  wsStatus: 'connecting' | 'connected' | 'disconnected' | 'error';
  wsLatency: number;
  setWsStatus: (status: AppState['wsStatus']) => void;
  setWsLatency: (ms: number) => void;

  // UI
  sidebarCollapsed: boolean;
  toggleSidebar: () => void;
  activeTab: string;
  setActiveTab: (tab: string) => void;
  activeSubTab: Record<string, string>;
  setActiveSubTab: (parent: string, tab: string) => void;

  // User Preferences
  theme: 'dark'; // locked to dark
  density: 'compact' | 'comfortable';
  reducedMotion: boolean;
}

// stores/useMarketStore.ts
interface MarketStore {
  // Live indices
  indices: Record<string, IndexQuote>;
  updateIndex: (symbol: string, quote: IndexQuote) => void;

  // Watchlist
  watchlist: string[];
  addToWatchlist: (symbol: string) => void;
  removeFromWatchlist: (symbol: string) => void;

  // Current chart symbol
  chartSymbol: string;
  chartTimeframe: Timeframe;
  setChartSymbol: (symbol: string) => void;
  setChartTimeframe: (tf: Timeframe) => void;
}

// stores/usePaperTradingStore.ts
interface PaperTradingStore {
  cash: number;
  positions: Position[];
  orders: Order[];
  trades: Trade[];
  // ... actions
}
```

### Server State (TanStack Query)
- All REST endpoints → `useQuery` with `staleTime: 30_000`
- Mutations → `useMutation` with optimistic updates
- WebSocket data bypasses Query — direct store updates

---

## 5. Routing & Code Splitting

```typescript
// routes.tsx
const routes = [
  { path: '/', element: <Dashboard />, index: true },
  { path: 'portfolio', element: <LazyPortfolio /> },
  { path: 'market', element: <LazyMarket /> },
  { path: 'screener', element: <LazyScreener /> },
  { path: 'signals', element: <LazySignals /> },
  { path: 'sectors', element: <LazySectors /> },
  { path: 'compare', element: <LazyCompare /> },
  { path: 'backtest', element: <LazyBacktest /> },
  { path: 'news', element: <LazyNews /> },
  { path: 'chart', element: <LazyChart /> },
  { path: 'ai', element: <LazyAI /> },
  { path: 'sentinel', element: <LazySentinel /> },
  { path: 'upstox', element: <LazyUpstox /> },
  { path: 'traderdesk', element: <LazyTraderDesk /> },
  { path: 'paper-trading', element: <LazyPaperTrading /> },
  { path: 'watchlist', element: <LazyWatchlist /> },
  { path: 'heatmap', element: <LazyHeatmap /> },
  { path: 'ipo', element: <LazyIPO /> },
  { path: 'calculators', element: <LazyCalculators /> },
  // ... remaining tabs
];

// Lazy loading pattern
const LazyChart = lazy(() => import('./pages/Chart').then(m => ({ default: m.Chart })));
// Preload on hover
<NavLink onMouseEnter={() => import('./pages/Chart')}>Chart</NavLink>
```

---

## 6. Chart Strategy

### Primary: **TradingView Lightweight Charts** (`lightweight-charts`)
- Canvas-based, 60fps real-time, < 50KB gzipped
- Native: candlesticks, volume, drawings, crosshair, zoom/pan
- React wrapper: `useLightweightCharts` hook + `ChartCanvas` component

### Secondary: **Recharts** (for equity curves, analytics, non-real-time)
- SVG, declarative, great for static charts
- Used in: Paper Trading Analytics, Equity Curve, Backtest Results

### Chart Data Flow
```
WebSocket (Upstox) → MarketStore → ChartCanvas (via subscription)
     ↓
CandleStitcher (core) → 1s/5s/15s/1m/5m/15m/30m/1h aggregates
     ↓
ChartCanvas.setData(candles) // batch updates, 100ms throttle
```

### Accessibility (Charts)
- Every chart has: sortable data table fallback + text summary
- Keyboard: `←/→` navigate candles, `+/-` zoom, `R` reset
- `prefers-reduced-motion`: disable live animation, show latest snapshot
- Colorblind: filled vs hollow candles + text labels, not color-only

---

## 7. Real-Time Architecture

### WebSocket Manager (`lib/ws.ts`)
```typescript
class WSManager {
  private ws: WebSocket | null = null;
  private reconnectAttempts = 0;
  private readonly maxReconnects = 10;
  private readonly baseDelay = 1000;

  connect(token: string) {
    this.ws = new WebSocket(`${WS_URL}?token=${token}`);
    this.ws.onopen = () => { this.reconnectAttempts = 0; store.setWsStatus('connected'); };
    this.ws.onmessage = (e) => this.handleMessage(JSON.parse(e.data));
    this.ws.onclose = () => this.scheduleReconnect();
    this.ws.onerror = () => store.setWsStatus('error');
  }

  private handleMessage(msg: WSMessage) {
    switch (msg.type) {
      case 'quote': store.updateQuote(msg.data); break;
      case 'candle': store.updateCandle(msg.data); break;
      case 'order_fill': paperStore.addFill(msg.data); break;
      case 'sentinel_alert': sentinelStore.addAlert(msg.data); break;
      case 'heartbeat': store.setWsLatency(Date.now() - msg.ts); break;
    }
  }

  private scheduleReconnect() {
    const delay = Math.min(this.baseDelay * 2 ** this.reconnectAttempts, 30_000);
    this.reconnectAttempts++;
    setTimeout(() => this.connect(store.apiKey!), delay);
  }
}
```

---

## 8. Migration Phases

### Phase 0: Foundation (Week 1)
- [ ] `npm create vite@latest frontend -- --template react-ts`
- [ ] Configure Tailwind v4, TypeScript strict, ESLint, Prettier
- [ ] Set up path aliases (`@/*`, `@components/*`, `@stores/*`, `@lib/*`)
- [ ] Add dependencies:
  ```bash
  npm i zustand @tanstack/react-query @tanstack/react-virtual \
        lightweight-charts lucide-react clsx tailwind-merge \
        date-fns zod react-hook-form @hookform/resolvers
  npm i -D @types/react @types/react-dom
  ```
- [ ] Create design system tokens (`src/styles/tokens.css`, `tailwind.config.ts`)
- [ ] Build UI primitives library (Button, Card, Table, Tabs, Input, etc.)
- [ ] Configure Vitest + React Testing Library + Playwright

### Phase 1: Shell & Navigation (Week 1–2)
- [ ] `AppShell` with collapsible Sidebar, Topbar, TabRouter
- [ ] Deep-link aware routing (React Router v7)
- [ ] Keyboard navigation: `Tab`/`Shift+Tab`, `Enter`/`Space`, `Esc` to close
- [ ] Focus management on route change (focus main content)
- [ ] Responsive: sidebar → drawer on < 1024px
- [ ] Persist sidebar state + active tab in `localStorage`

### Phase 2: Core Tabs — Dashboard, Market, Chart (Week 2–3)
- [ ] Dashboard: live indices grid, quick stats, allocation donut, gainers/losers
- [ ] Market: index cards, pulse gauge, volume alerts
- [ ] **Chart** (priority):
  - `ChartCanvas` + `lightweight-charts` integration
  - Timeframe selector (1D/5D/1M/3M/6M/1Y/5M/15M/30M/1H)
  - Watchlist sidebar (search, add, reorder, persist)
  - Toolbar: indicators picker, drawing tools (H-line, Trend, Alert), fullscreen
  - Telemetry bar: ORB levels, RSI/MACD/SMAs, bar timer
  - WebSocket live candles + historical backfill

### Phase 3: Paper Trading (Week 3–4)
- [ ] Port 7 sub-tabs: Orders, Positions, Analytics, Journal, Equity, Capital, Auto-Trade
- [ ] Order Terminal: symbol search, qty, SL/TP, 1-click buy
- [ ] Positions Table: virtualized, live MTM via WS
- [ ] Analytics: Recharts equity curve, drawdown, win/loss, Sharpe
- [ ] Journal: CRUD trades, tags, notes, filter/sort
- [ ] Auto-Trade: config form, enable/disable, risk limits

### Phase 4: Advanced Tabs (Week 4–5)

## Task 1: Screener page
Build the Stock Screener page at src/pages/Screener.tsx. Presets + custom filters, virtualized results table (TanStack Virtual if >50 rows), deep-link via /screener route.
Interfaces/conventions:
- Import Card/CardHeader/CardTitle/CardBody from '@/components/ui/card', Badge from '@/components/ui/badge', Button from '@/components/ui/button', Table/TableHeader/TableRow/TableHeaderCell/TableCell from '@/components/ui/table', Search/Filter/Clock from lucide-react.
- Use the existing dashboard-grid (12-col) layout and card-dashboard class from globals.css.
- Preset filter chips: "Intraday Gainers", "Intraday Losers", "Volume Surge", "Breakout", "High RSI", "Oversold".
- Custom filter inputs: symbol search, min change %, min volume, sector select.
- Results table columns: Symbol, LTP, Change %, Volume, Signal, Sector. Use table-base styling with badge for Signal (bullish/bearish/neutral).
- Virtualize results if >50 rows using existing virtualized-table from '@/components/ui/virtualized-table'.
- Skeleton loading state → data → error states handled.
- Deep-link: /screener route already declared in App.tsx lazy import Screener.
Definition of Done (plan §13): renders without console errors, keyboard navigable, focus visible, contrast ≥4.5:1, prefers-reduced-motion, mobile responsive, dark mode, deep link refresh preserves state, loading→data→error states.

## Task 2: Signals page
Build the AI Signals page at src/pages/Signals.tsx. AI recommendations list with symbol, signal, confidence, rationale cards; deep-link via /signals route.
Interfaces/conventions:
- Card-based list of signals. Each card: symbol (font-mono), name, signal type (BUY/SELL/HOLD badge), confidence %, rationale text, timestamp.
- Use Zap icon, text-bullish/text-bearish/text-warning semantic colors.
- Filter pills: All, Buy, Sell, Hold. Sort by confidence.
- Empty state when no signals.
- Deep-link: /signals route already declared (lazy import Signals).
Definition of Done: same plan §13 criteria.

## Task 3: Sentinel page
Build the Sentinel AI Desk page at src/pages/Sentinel.tsx. Investigation panel, routine triggers, alert feed; deep-link via /sentinel route. Expand the existing stub into a real desk.
Interfaces/conventions:
- Existing stub at src/pages/Sentinel.tsx (~24 lines). Expand it.
- Three sections: Investigation Panel (active investigations w/ status), Routine Triggers (trigger list w/ last fired), Alert Feed (chronological alerts w/ dismiss).
- Use ShieldAlert icon, Badge variants for severity.
- Alerts have dismiss (×) action and "View Investigation" link.
- Deep-link: /sentinel route already declared (lazy import Sentinel).
Definition of Done: same plan §13 criteria.

## Task 4: Backtest page
Build the Strategy Backtest page at src/pages/Backtest.tsx. Strategy config form + results with Recharts equity curve; deep-link via /backtest route.
Interfaces/conventions:
- Strategy config form: strategy name select (RSI Mean Reversion, ORB Breakout, Supertrend Confluence), symbol input, timeframe select, capital input, date range.
- Run Backtest button (primary CTA).
- Results section: Recharts LineChart equity curve, drawdown, win rate, Sharpe, total return cards.
- Use RotateCcw icon, BarChart2 for equity.
- Loading skeleton during backtest run.
- Deep-link: /backtest route already declared (lazy import Backtest).
Definition of Done: same plan §13 criteria.

## Task 5: Sectors page
Build the Sector Performance page at src/pages/Sectors.tsx. Sector performance grid; deep-link via /sectors route.
Interfaces/conventions:
- Grid of sector cards: sector name, performance %, top stock, top stock change.
- Cards colored by performance (bullish/bearish).
- Use Layers icon. Sortable by performance.
- Deep-link: /sectors route already declared (lazy import Sectors).
Definition of Done: same plan §13 criteria.

## Task 6: Heatmap page
Build the Market Heatmap page at src/pages/Heatmap.tsx. Market heatmap grid; deep-link via /heatmap route.
Interfaces/conventions:
- Treemap-style heatmap: tiles sized by market cap, colored by change % (green→red scale).
- Legend for color scale. Tile shows symbol + change %.
- Filter: NIFTY 50 / BANKNIFTY / ALL.
- Use Grid icon.
- Deep-link: /heatmap route already declared (lazy import Heatmap).
Definition of Done: same plan §13 criteria.

## Task 7: Compare page
Build the Stock Comparison page at src/pages/Compare.tsx. Side-by-side stock comparison; deep-link via /compare route.
Interfaces/conventions:
- Two stock selectors (symbol + exchange). Add/remove comparison rows.
- Comparison table: symbol, price, change %, P/E, market cap, 52w high/low, dividend yield.
- Recharts mini sparkline per stock for price trend.
- Use ArrowLeftRight icon.
- Deep-link: /compare route already declared (lazy import Compare).
Definition of Done: same plan §13 criteria.

## Task 8: Analysis page
Build the Deep Analytics page at src/pages/Analysis.tsx. Recharts-based analytics dashboard; deep-link via /analysis route.
Interfaces/conventions:
- Analytics widgets: P&L over time (LineChart), win/loss distribution (BarChart), position exposure (PieChart), drawdown chart.
- Use BarChart2 icon. Date range selector.
- KPI cards at top: total trades, win rate, avg win, avg loss, profit factor.
- Deep-link: /analysis route already declared (lazy import Analysis).
Definition of Done: same plan §13 criteria.

## Task 9: Calculators page
Build the Trading Calculators page at src/pages/Calculators.tsx. Trading calculators (position size, risk, margin); deep-link via /calculators route.
Interfaces/conventions:
- Calculator cards: Position Size Calculator, Risk per Trade, Margin Required, P&L Calculator.
- Each: input form with number inputs, compute button, result display.
- Input validation (positive numbers, required fields). Error message near field.
- Use Calculator icon.
- Deep-link: /calculators route already declared (lazy import Calculators).
Definition of Done: same plan §13 criteria.

## Task 10: Tools page
Build the Trading Utilities page at src/pages/Tools.tsx. Trading utilities/tools; deep-link via /tools route.
Interfaces/conventions:
- Utility cards: Market Hours, Holiday Calendar, Symbol Search, Contract Details, Brokerage Calculator.
- Each card: title, description, action button/link.
- Use Wrench icon. Grid layout.
- Deep-link: /tools route already declared (lazy import Tools).
Definition of Done: same plan §13 criteria.

## Task 11: IPO page
Build the IPO Tracker page at src/pages/IPO.tsx. IPO tracker with upcoming/current listings; deep-link via /ipo route.
Interfaces/conventions:
- Table of IPOs: company, price band, open/close dates, lot size, issue size, status (Upcoming/Open/Closed/Listed).
- Badge per status. Filter by status.
- Use Rocket icon.
- Deep-link: /ipo route already declared (lazy import IPO).
Definition of Done: same plan §13 criteria.

## Task 12: Gold page
Build the Commodities & Gold page at src/pages/Gold.tsx. Gold/commodity prices; deep-link via /gold route.
Interfaces/conventions:
- Price cards for Gold, Silver, Crude, Natural Gas with live price, change %, intraday range.
- Mini sparkline per commodity.
- Use Coins icon.
- Deep-link: /gold route already declared (lazy import Gold).
Definition of Done: same plan §13 criteria.

## Task 13: Mutual Funds page
Build the Mutual Funds page at src/pages/MutualFunds.tsx. MF NAV/performance; deep-link via /mutual-funds route.
Interfaces/conventions:
- Table of MFs: fund name, category, NAV, 1Y return, 3Y return, 5Y return, AUM.
- Sortable columns. Filter by category (Equity/Debt/Hybrid).
- Use Building2 icon.
- Deep-link: /mutual-funds route already declared (lazy import MutualFunds).
Definition of Done: same plan §13 criteria.

## Task 14: Results page
Build the Quarterly Results page at src/pages/Results.tsx. Quarterly results calendar; deep-link via /results route.
Interfaces/conventions:
- Calendar/list of upcoming quarterly results: company, quarter, report date, time, consensus EPS vs actual.
- Filter by date range. Badge for beat/miss/inline.
- Use FileSpreadsheet icon.
- Deep-link: /results route already declared (lazy import Results).
Definition of Done: same plan §13 criteria.

## Task 15: Invest page
Build the Wealth & Invest page at src/pages/Invest.tsx. Wealth/investment dashboard; deep-link via /invest route.
Interfaces/conventions:
- Dashboard of wealth allocation: equity/debt/gold allocation donut (or cards), goal tracker, SIP tracker, recent investments.
- Use Wallet icon. KPI cards: total invested, current value, total gain, gain %.
- Deep-link: /invest route already declared (lazy import Invest).
Definition of Done: same plan §13 criteria.

- [ ] Screener: presets + custom filters, virtualized results table
- [ ] Signals: AI recommendations list
- [ ] Sentinel: investigation panel, routine triggers, alert feed
- [ ] Trader Desk: 10-step workflow (scanner → entry → exit → size → risk → orders → time machine → institutional → analyst → alerts)
- [ ] Upstox Intraday: scanner matrix, ORB tracker, confluence signals
- [ ] Backtest: strategy config, results with Recharts
- [ ] Remaining: News, Compare, Heatmap, IPO, Calculators, Watchlist, AI Analysis

### Phase 5: Polish & Harden (Week 5–6)
- [ ] **Accessibility Audit** (axe-core + manual):
  - Contrast 4.5:1 all text
  - Focus visible on every interactive element
  - ARIA labels on icon buttons, live regions for alerts
  - Keyboard operability for all flows
  - `prefers-reduced-motion` respected
- [ ] **Performance**:
  - Bundle analysis (`vite-bundle-analyzer`)
  - Code-split verified (each tab < 50KB initial)
  - Virtualized lists for >50 rows
  - Chart canvas disposal on unmount
  - WebSocket cleanup on tab switch
- [ ] **Error Boundaries** per tab + global
- [ ] **Offline/Degraded**: toast on WS disconnect, retry button
- [ ] **PWA**: manifest, service worker (cache shell + API GETs)
- [ ] **E2E Tests** (Playwright): critical paths (login → chart → place paper order)

### Phase 6: Cutover (Week 6)
- [ ] Deploy to `staging.stockpulse.local` behind feature flag
- [ ] Parallel run: old `index.html` + new React app
- [ ] Smoke test all 25 tabs with real WS data
- [ ] Switch nginx to serve React `dist/` (keep old as `/legacy`)
- [ ] Monitor: Web Vitals, WS reconnect rate, JS errors
- [ ] Rollback plan: nginx config swap < 30s

---

## 9. File Structure (Target)

```
frontend/
├── public/
│   ├── manifest.json
│   └── sw.js
├── src/
│   ├── app/
│   │   ├── App.tsx
│   │   ├── routes.tsx
│   │   └── providers.tsx          // QueryClient, WS, Theme
│   ├── components/
│   │   ├── ui/                    // 30+ primitives
│   │   ├── layout/
│   │   │   ├── AppShell.tsx
│   │   │   ├── Sidebar.tsx
│   │   │   ├── Topbar.tsx
│   │   │   └── TabRouter.tsx
│   │   ├── chart/
│   │   ├── paper-trading/
│   │   ├── sentinel/
│   │   ├── traderdesk/
│   │   └── upstox/
│   ├── pages/
│   │   ├── Dashboard.tsx
│   │   ├── Portfolio.tsx
│   │   ├── Market.tsx
│   │   ├── Screener.tsx
│   │   ├── Signals.tsx
│   │   ├── Chart.tsx
│   │   ├── PaperTrading.tsx
│   │   ├── Sentinel.tsx
│   │   ├── TraderDesk.tsx
│   │   ├── UpstoxIntraday.tsx
│   │   └── ... (one per tab)
│   ├── stores/
│   │   ├── useAppStore.ts
│   │   ├── useMarketStore.ts
│   │   ├── usePaperTradingStore.ts
│   │   └── useSentinelStore.ts
│   ├── lib/
│   │   ├── ws.ts
│   │   ├── api.ts                 // TanStack Query wrappers
│   │   ├── chart.ts               // lightweight-charts helpers
│   │   ├── format.ts              // numbers, dates, currency
│   │   └── validation.ts          // Zod schemas
│   ├── hooks/
│   │   ├── useWebSocket.ts
│   │   ├── useChart.ts
│   │   ├── useKeyboard.ts
│   │   └── useMediaQuery.ts
│   ├── styles/
│   │   ├── tokens.css             // CSS variables from design system
│   │   ├── globals.css            // Tailwind imports + base
│   │   └── animations.css         // keyframes, reduced-motion
│   ├── types/
│   │   ├── api.ts
│   │   ├── chart.ts
│   │   ├── paper-trading.ts
│   │   └── sentinel.ts
│   ├── utils/
│   │   ├── cn.ts                  // clsx + tailwind-merge
│   │   ├── storage.ts
│   │   └── time.ts
│   ├── main.tsx
│   └── vite-env.d.ts
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts
├── tailwind.config.ts
├── vitest.config.ts
└── playwright.config.ts
```

---

## 10. Tailwind v4 Config

```typescript
// tailwind.config.ts
import type { Config } from 'tailwindcss';

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Map design tokens to Tailwind
        primary: 'var(--color-primary)',
        'on-primary': 'var(--color-on-primary)',
        secondary: 'var(--color-secondary)',
        'on-secondary': 'var(--color-on-secondary)',
        background: 'var(--color-background)',
        foreground: 'var(--color-foreground)',
        card: 'var(--color-card)',
        'card-foreground': 'var(--color-card-foreground)',
        muted: 'var(--color-muted)',
        'muted-foreground': 'var(--color-muted-foreground)',
        border: 'var(--color-border)',
        accent: 'var(--color-accent)',
        'on-accent': 'var(--color-on-accent)',
        destructive: 'var(--color-destructive)',
        'on-destructive': 'var(--color-on-destructive)',
        warning: 'var(--color-warning)',
        info: 'var(--color-info)',
        bullish: 'var(--color-bullish)',
        bearish: 'var(--color-bearish)',
        ring: 'var(--color-ring)',
        'focus-ring': 'var(--color-focus-ring)',
      },
      fontFamily: {
        mono: ['Fira Code', 'monospace'],
        sans: ['Fira Sans', 'sans-serif'],
      },
      spacing: {
        // Density 8 scale
        '1': 'var(--space-1)',
        '2': 'var(--space-2)',
        '3': 'var(--space-3)',
        '4': 'var(--space-4)',
        '5': 'var(--space-5)',
        '6': 'var(--space-6)',
        '7': 'var(--space-7)',
        '8': 'var(--space-8)',
        '10': 'var(--space-10)',
        '12': 'var(--space-12)',
        '16': 'var(--space-16)',
        '20': 'var(--space-20)',
      },
      borderRadius: {
        sm: 'var(--radius-sm)',
        md: 'var(--radius-md)',
        lg: 'var(--radius-lg)',
        xl: 'var(--radius-xl)',
        full: 'var(--radius-full)',
      },
      boxShadow: {
        1: 'var(--shadow-1)',
        2: 'var(--shadow-2)',
        3: 'var(--shadow-3)',
        4: 'var(--shadow-4)',
        glow: 'var(--shadow-glow)',
      },
      transitionDuration: {
        fast: 'var(--duration-fast)',
        base: 'var(--duration-base)',
        slow: 'var(--duration-slow)',
      },
      transitionTimingFunction: {
        out: 'var(--ease-out)',
        in: 'var(--ease-in)',
        spring: 'var(--ease-spring)',
      },
      zIndex: {
        base: 'var(--z-base)',
        dropdown: 'var(--z-dropdown)',
        sticky: 'var(--z-sticky)',
        'modal-backdrop': 'var(--z-modal-backdrop)',
        modal: 'var(--z-modal)',
        popover: 'var(--z-popover)',
        toast: 'var(--z-toast)',
      },
      animation: {
        'stagger-enter': 'staggerEnter var(--duration-slow) var(--ease-spring) forwards',
        'fade-in': 'fadeIn var(--duration-base) var(--ease-out) forwards',
        'slide-up': 'slideUp var(--duration-base) var(--ease-out) forwards',
        'slide-down': 'slideDown var(--duration-fast) var(--ease-in) forwards',
        'scale-press': 'scalePress var(--duration-fast) var(--ease-out) forwards',
      },
      keyframes: {
        staggerEnter: {
          '0%': { opacity: '0', transform: 'scale(0.92) translateY(16px)' },
          '100%': { opacity: '1', transform: 'scale(1) translateY(0)' },
        },
        fadeIn: { '0%': { opacity: '0' }, '100%': { opacity: '1' } },
        slideUp: { '0%': { opacity: '0', transform: 'translateY(8px)' }, '100%': { opacity: '1', transform: 'translateY(0)' } },
        slideDown: { '0%': { opacity: '1', transform: 'translateY(0)' }, '100%': { opacity: '0', transform: 'translateY(-8px)' } },
        scalePress: { '0%': { transform: 'scale(1)' }, '50%': { transform: 'scale(0.97)' }, '100%': { transform: 'scale(1)' } },
      },
    },
  },
  plugins: [],
} satisfies Config;
```

---

## 11. Critical UX Rules (Non-Negotiable)

| Rule | Implementation |
|------|----------------|
| **No horizontal scroll** | `overflow-x: hidden` on mobile; tables scroll internally |
| **Touch targets ≥ 44×44** | `min-h-[44px] min-w-[44px]` on all interactive |
| **Focus visible** | `focus-visible:ring-2 focus-visible:ring-focus-ring` |
| **Color not sole meaning** | Bullish/Bearish = filled/hollow + text + color |
| **Reduced motion** | `@media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }` |
| **Loading states** | Skeleton for lists/tables; shimmer for charts; spinner for buttons |
| **Error recovery** | Toast with "Retry" action; never silent failures |
| **Deep link everything** | Every tab/sub-tab = URL |
| **State preservation** | Scroll, filters, inputs restored on back navigation |
| **Virtualize >50 rows** | TanStack Virtual for all data tables |

---

## 12. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Chart library integration bugs | Medium | High | Spike `lightweight-charts` + React in Week 0; fallback to `apexcharts` |
| WebSocket reconnection storms | Low | High | Exponential backoff + jitter; max 10 attempts; circuit breaker |
| Bundle size > 500KB | Medium | Medium | Code-split per tab; analyze weekly; lazy-load heavy libs (Recharts, PDF) |
| Migration regression | High | High | Parallel run 1 week; E2E tests on critical paths; feature flag rollout |
| TypeScript strict errors | Medium | Low | Enable `strict: true` from Day 1; fix incrementally |
| Tailwind v4 migration issues | Low | Low | Use official migration guide; test in isolation first |

---

## 13. Definition of Done (Per Tab)

- [ ] Component renders without console errors
- [ ] Keyboard navigable (Tab, Enter, Esc, arrows where applicable)
- [ ] Focus visible on all interactive elements
- [ ] Contrast ≥ 4.5:1 (axe-core pass)
- [ ] `prefers-reduced-motion` respected
- [ ] Mobile responsive (375px, 768px, 1024px)
- [ ] Dark mode only (no light mode bugs)
- [ ] Deep link works (refresh preserves state)
- [ ] Loading skeleton → data → error states handled
- [ ] WebSocket data updates UI in real-time (where applicable)
- [ ] Unit test coverage ≥ 80% for store logic
- [ ] E2E test for primary user flow

---

## 14. Dependencies Summary

### Runtime
```json
{
  "react": "^19.0.0",
  "react-dom": "^19.0.0",
  "react-router-dom": "^7.0.0",
  "zustand": "^5.0.0",
  "@tanstack/react-query": "^5.0.0",
  "@tanstack/react-virtual": "^3.0.0",
  "lightweight-charts": "^4.2.0",
  "recharts": "^2.12.0",
  "lucide-react": "^0.400.0",
  "clsx": "^2.1.0",
  "tailwind-merge": "^2.3.0",
  "date-fns": "^3.6.0",
  "zod": "^3.23.0",
  "react-hook-form": "^7.51.0",
  "@hookform/resolvers": "^3.3.0"
}
```

### Dev
```json
{
  "vite": "^5.2.0",
  "@vitejs/plugin-react": "^4.2.0",
  "tailwindcss": "^4.0.0",
  "typescript": "^5.4.0",
  "vitest": "^1.5.0",
  "@testing-library/react": "^14.2.0",
  "playwright": "^1.44.0",
  "eslint": "^8.57.0",
  "prettier": "^3.2.0",
  "vite-bundle-analyzer": "^0.10.0"
}
```

---

## 15. Next Steps

1. **Approve this plan** → I'll initialize the Vite project
2. **Phase 0** → Foundation + design tokens + UI primitives
3. **Weekly check-ins** → Demo working tabs, adjust scope if needed

---

*Generated using ui-ux-pro-max design intelligence — Design Dials: Variance 6, Motion 6, Density 8*