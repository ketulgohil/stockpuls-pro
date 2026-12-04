# Frontend Platform Review Checklist

Generated: 2026-12-03  
Scope: `frontend/` (React 19, Vite 5, Tailwind CSS v4, Zustand, TanStack Query v5, TypeScript)

Baseline at review time:
- `npm run typecheck` — passing
- `npm run lint` (`--max-warnings 0`) — passing
- `vitest` — 21/21 files, 145/145 tests passing (UI primitives only)

---

## 1. Critical — Broken Navigation & Core Flows

### Sidebar & Sub-Tab Routing
- [ ] **Fix desktop click navigation on items with sub-tabs** in `frontend/src/components/layout/Sidebar.tsx` (`SUB_TAB_MAP`: `upstox`, `traderdesk`, `paper-trading`): currently rendered as `<div role="button">` whose `handleClick` only closes the mobile drawer and never navigates.
- [ ] **Add nested/wildcard routes for sub-tabs and a 404 fallback** in `frontend/src/App.tsx`: `generateRoutes()` only registers exact `item.path` routes, so sub-tab links like `/paper-trading/orders`, `/upstox/scanner`, or `/traderdesk/step-1` render a blank outlet.
- [ ] **Sync sub-tabs with URL params** across `frontend/src/pages/PaperTrading.tsx`, `frontend/src/pages/UpstoxIntraday.tsx`, and `frontend/src/pages/TraderDesk.tsx` instead of relying solely on `useAppStore().activeSubTab`.

### Paper Trading Store & Order Flow
- [ ] **Attach the submit button to the `<form>`** in `frontend/src/components/paper-trading/OrderTerminal.tsx` (lines 136–366): `<Button type="submit">` is outside `</form>` in `<CardFooter>` without a `form="..."` attribute, so clicking it does not submit.
- [ ] **Implement simulated order execution** when placing paper orders: `useOrdersStore.addOrder` (`frontend/src/stores/paper-trading/useOrdersStore.ts`) currently only pushes a `PENDING` order without filling market orders, creating/updating positions, or deducting cash.
- [ ] **Fix `closePosition` accounting** in `frontend/src/stores/paper-trading/usePositionsStore.ts` (lines 64–78):
  - Read and update cash in `useCapitalStore` instead of computing `newCash` from only the closed position's proceeds.
  - Exclude the closed position when computing total equity (currently double-counted).
  - Compute `drawdown` and `drawdownPct` from peak equity / `initialCapital` instead of hardcoded `1000000` and `0`.
- [ ] **Wire `handleSaveConfig` to `setCapitalConfig`** in `frontend/src/components/paper-trading/CapitalManagement.tsx` (lines 58–61) and expose `setCapitalConfig` from `frontend/src/stores/usePaperTradingStore.ts`.
- [ ] **Fix `freeMargin` calculation** in `frontend/src/components/paper-trading/CapitalManagement.tsx` (lines 54–55): `cash - usedMargin` double-subtracts `deployedCapital`.
- [ ] **Make `resetAccount()` clear all paper-trading stores** in `frontend/src/stores/paper-trading/useCapitalStore.ts` (lines 66–72) to match the confirmation prompt (positions, orders, trades, journal entries, and equity curve).

### Invalid CSS Color Expressions
- [ ] **Replace `hsl(var(--...))` with valid theme variables or Tailwind classes** (the theme in `frontend/src/styles/globals.css` and `frontend/src/styles/tokens/variables.css` defines hex variables `--color-bullish`, `--color-bearish`, `--color-primary`, etc., not HSL triplets):
  - [ ] `frontend/src/pages/Watchlist.tsx` (lines 267, 270, 278)
  - [ ] `frontend/src/pages/UpstoxIntraday.tsx` (lines 255, 258, 325–340, 487–488)
  - [ ] `frontend/src/pages/TraderDesk.tsx` (lines 168, 463–464)
  - [ ] `frontend/src/pages/Invest.tsx` (Chart.js options/datasets on lines 399–527)

### Dead Shell Controls & Misleading Live Status
- [ ] **Implement Quick Search (`⌘K`)** in `frontend/src/components/layout/AppShell.tsx` (lines 176–203): wire controlled input state, symbol/page filtering, `↑`/`↓`/`Enter` keyboard navigation, and route navigation.
- [ ] **Wire Topbar & Sidebar actions** in `frontend/src/components/layout/Topbar.tsx` (alerts dropdown, "View All Sentinel Alerts", profile menu items) and `frontend/src/components/layout/Sidebar.tsx` ("Settings" buttons), plus **"Open Sentinel Desk →"** in `frontend/src/pages/Dashboard.tsx` (line 169).
- [ ] **Sync real WebSocket status/latency to `useAppStore`**: change `useAppStore.ts` defaults (`wsStatus: 'disconnected'`, `wsLatency: 0`) and update them from `frontend/src/api/websocket.ts` (currently hardcoded to `'connected'` / `42ms`).

---

## 2. High — API Integration, Client & WebSocket Reliability

### Connect Pages to Live Backend APIs
- [ ] **Audit and align endpoint paths** in `frontend/src/api/endpoints.ts` with the FastAPI routers in `main.py` / `api/`:
  - [ ] Screener: `/screener` → `/api/screen`
  - [ ] Sectors: `/sectors` → `/api/sector`
  - [ ] Paper Trading: `/paper-trading/*` → `/api/paper/*`
  - [ ] Gold: `/commodities/gold` → `/api/gold`
  - [ ] Heatmap: `/heatmap/${index}` → `/api/advanced/heatmap`
  - [ ] Market movers: `/market/movers` → `/api/market/top-movers`
- [ ] **Fix `queries.calculator`** in `frontend/src/api/endpoints.ts` (line 468): uses `createQueryOptions` (`api.get`), which overwrites `method: 'POST'` in `client.ts`.
- [ ] **Replace inline `MOCK_*` data with React Query / WebSocket hooks** across the 23+ pages still using static mocks (`Dashboard`, `Portfolio`, `Market`, `Screener`, `Sentinel`, `Signals`, `Watchlist`, `Sectors`, `Heatmap`, `Compare`, `Backtest`, `News`, `AIAnalysis`, `IPO`, `Calculators`, `Tools`, `Gold`, `MutualFunds`, `Results`, `Invest`, `Analysis`, `UpstoxIntraday`, `TraderDesk`).

### API Client & WebSocket Manager Bugs
- [ ] **Create a fresh `AbortController` and timeout per retry attempt** inside the `for` loop in `frontend/src/api/client.ts` (lines 185–242).
- [ ] **Allow auth headers in development** in `frontend/src/api/client.ts` (lines 114–120) when a token is present instead of skipping `Authorization` whenever `VITE_APP_ENV === 'development'`.
- [ ] **Fix WebSocket subscription key mismatch** in `frontend/src/api/websocket.ts`: `subscribe()` uses `subscribe:${symbol}:${timeframe}:${channel}` (line 178), whereas `handleMessage()` looks up `subscribe:${symbol}:${timeframe}` (line 245, missing trailing `:`).
- [ ] **Deduplicate `useMarketWS` subscriptions** in `frontend/src/api/websocket.ts` (lines 443 and 459) and remove cancelled subscriptions from `pendingSubscriptions` when `unsubscribe()` is called before the socket opens.
- [ ] **Remove deprecated WebSocket hook** `frontend/src/hooks/useWebSocket.ts` once confirmed unused.

---

## 3. Medium — UI, Theme Tokens, Charts & Performance

### Theme & UI Primitives
- [ ] **Fix `--color-primary` vs `--color-card` contrast** in `frontend/src/styles/globals.css` (`--color-primary: #0F172A` vs `--color-card: #0E1223` makes primary buttons and active tabs nearly invisible against cards).
- [ ] **Refine `--color-accent` usage** in `frontend/src/components/ui/button.tsx` (`ghost`/`outline` hover states) and `frontend/src/components/ui/tooltip.tsx` (tooltip background) so they don't all render neon green (`#22C55E`).
- [ ] **Fix event handler merging in `Tooltip`** (`frontend/src/components/ui/tooltip.tsx`, lines 165–169): compose `onMouseEnter`/`onMouseLeave`/`onFocus`/`onBlur` instead of letting `...(children.props)` overwrite `...triggerProps`.
- [ ] **Replace `window.confirm(...)`** in `frontend/src/components/paper-trading/PositionsTable.tsx` and `frontend/src/components/paper-trading/CapitalManagement.tsx` with an accessible in-app confirmation dialog.
- [ ] **Add `color-scheme: dark`** on `html` in `frontend/src/styles/globals.css` / `frontend/index.html`.
- [ ] **Replace `transition-all` with explicit transition properties** (e.g., `transition-colors`, `transition-[padding,width]`) in `AppShell.tsx`, `Topbar.tsx`, `Sidebar.tsx`, `tabs.tsx`, and pages.

### Live Chart (`frontend/src/pages/Chart.tsx`)
- [ ] **Add `ResizeObserver` or `autoSize: true`** to `createChart` options so the chart resizes when toggling the sidebar or resizing the window.
- [ ] **Wire Refresh, Fullscreen, and Watchlist Close buttons** (lines 328, 331, 344).
- [ ] **Connect indicator toggles and bottom status bar** to real chart series/crosshair data instead of static badges and hardcoded `Volume: 4.8M` / `Time: 15:29`.
- [ ] **Lazy-load `Chart` (and `UpstoxIntraday`, `TraderDesk`)** in `frontend/src/App.tsx` so `lightweight-charts` isn't pulled into the initial bundle.

### Bundle & Code Consolidation
- [ ] **Consolidate charting libraries**: migrate `frontend/src/pages/Invest.tsx` from `chart.js` / `react-chartjs-2` to `recharts` (already used in `Analysis`, `Backtest`, `AnalyticsDashboard`, `EquityCurve`) and remove `chart.js` + `react-chartjs-2` from `package.json`.
- [ ] **Remove duplicated `formatCurrency` / `formatPercent` helpers** in `Portfolio.tsx`, `Invest.tsx`, `Tools.tsx`, `TraderDesk.tsx`, `UpstoxIntraday.tsx`, `AIAnalysis.tsx`, and `Results.tsx`; use `frontend/src/hooks/useFormatters.ts` or `frontend/src/components/ui/cn.ts`.

---

## 4. Low — Cleanup & Test Coverage

- [ ] **Remove unused Vite/Storybook boilerplate** from `frontend/src/stories/` and `frontend/src/assets/` (`hero.png`, `vite.svg`, etc.).
- [ ] **Add unit/integration tests** for `usePositionsStore`, `useCapitalStore`, `useOrdersStore`, `OrderTerminal`, `api/client.ts`, and `api/websocket.ts`.
- [ ] **Expand Playwright E2E coverage** in `frontend/e2e/dashboard.spec.ts` to test sidebar sub-tab navigation, Paper Trading order/position flows, and API error fallbacks.
