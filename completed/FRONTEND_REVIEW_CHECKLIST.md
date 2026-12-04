# Frontend Platform Review Checklist

Generated: 2026-12-03  
Updated: 2026-12-04  
Scope: `frontend/` (React 19, Vite 5, Tailwind CSS v4, Zustand, TanStack Query v5, TypeScript)

Baseline after fixes:
- `npm run typecheck` — passing
- `npm run lint` (`--max-warnings 0`) — passing
- `vitest` — 24/24 files, 157/157 tests passing

---

## 1. Critical — Broken Navigation & Core Flows

### Sidebar & Sub-Tab Routing
- [x] **Fix desktop click navigation on items with sub-tabs** in `frontend/src/components/layout/Sidebar.tsx` (`SUB_TAB_MAP`: `upstox`, `traderdesk`, `paper-trading`): sub-tab anchors now route via `navigate()`.
- [x] **Add nested/wildcard routes for sub-tabs and a 404 fallback** in `frontend/src/App.tsx`: `/parent/:subTab` routes and `NoMatch` are registered.
- [x] **Sync sub-tabs with URL params** across `frontend/src/pages/PaperTrading.tsx`, `frontend/src/pages/UpstoxIntraday.tsx`, and `frontend/src/pages/TraderDesk.tsx`: the Upstox strip now calls `navigate()` in addition to `setActiveSubTab()`; Paper Trading and Trader Desk already read `useParams()`.

### Paper Trading Store & Order Flow
- [x] **Attach the submit button to the `<form>`** in `frontend/src/components/paper-trading/OrderTerminal.tsx`: submit button lives inside the form.
- [x] **Implement simulated order execution** when placing paper orders: market orders fill, positions open/update and cash/equity update in `useOrdersStore.addOrder`.
- [x] **Fix `closePosition` accounting** in `frontend/src/stores/paper-trading/usePositionsStore.ts`: cash is read/updated from `useCapitalStore`, the closed position is excluded from equity, and drawdown is derived from peak/initial equity.
- [x] **Wire `handleSaveConfig` to `setCapitalConfig`** in `frontend/src/components/paper-trading/CapitalManagement.tsx` and `frontend/src/stores/usePaperTradingStore.ts`.
- [x] **Fix `freeMargin` calculation** in `frontend/src/components/paper-trading/CapitalManagement.tsx`: `freeMargin` is now available cash without double-subtracting deployed capital.
- [x] **Make `resetAccount()` clear all paper-trading stores** in `frontend/src/stores/paper-trading/useCapitalStore.ts`.

### Invalid CSS Color Expressions
- [x] **Replace `hsl(var(--...))` with valid theme variables or Tailwind classes**: no remaining `hsl(var(...))` usages in `frontend/src`.
  - [x] `frontend/src/pages/Watchlist.tsx`
  - [x] `frontend/src/pages/UpstoxIntraday.tsx`
  - [x] `frontend/src/pages/TraderDesk.tsx`
  - [x] `frontend/src/pages/Invest.tsx` (also migrated off Chart.js — see Section 3)

### Dead Shell Controls & Misleading Live Status
- [x] **Implement Quick Search (`⌘K`)** in `frontend/src/components/layout/AppShell.tsx`.
- [x] **Wire Topbar & Sidebar actions** in `frontend/src/components/layout/Topbar.tsx`, `frontend/src/components/layout/Sidebar.tsx`, and **"Open Sentinel Desk →"** in `frontend/src/pages/Dashboard.tsx`.
- [x] **Sync real WebSocket status/latency to `useAppStore`**: defaults are `disconnected` / `0`, and `websocket.ts` pushes status and latency into the store.

---

## 2. High — API Integration, Client & WebSocket Reliability

### Connect Pages to Live Backend APIs
- [x] **Audit and align endpoint paths** in `frontend/src/api/endpoints.ts` with the FastAPI routers in `main.py` / `api/`:
  - [x] Screener: `/screen`
  - [x] Sectors: `/sector`
  - [x] Paper Trading: `/paper/*`
  - [x] Gold: `/gold`
  - [x] Heatmap: `/advanced/heatmap`
  - [x] Market movers: `/market/top-movers`
- [x] **Fix `queries.calculator`** in `frontend/src/api/endpoints.ts`: now uses `api.post('/calculators', input)` instead of a GET query option with a POST body.
- [ ] **Replace inline `MOCK_*` data with React Query / WebSocket hooks** across the pages still using static mocks.
  - [x] `News.tsx`, `Gold.tsx`, `Heatmap.tsx` now call the backend and keep mocks only as explicit offline fallbacks.
  - [~] Remaining mock-heavy pages are deferred: `Invest`, `AIAnalysis`, `Tools`, `Sentinel`, `UpstoxIntraday`, `Watchlist`, `Portfolio`, `Screener`, `Signals`, `Compare`, `IPO`, `MutualFunds`, `Results`, `Analysis`. Several of these are calculator/simulator UIs or already import mocks as fallbacks; each needs a backend contract decision before removal.

### API Client & WebSocket Manager Bugs
- [x] **Create a fresh `AbortController` and timeout per retry attempt** inside the `for` loop in `frontend/src/api/client.ts`.
- [x] **Allow auth headers in development** in `frontend/src/api/client.ts` when a token is present.
- [x] **Fix WebSocket subscription key mismatch** in `frontend/src/api/websocket.ts`: subscribe/handle keys both include the trailing channel segment.
- [x] **Deduplicate `useMarketWS` subscriptions** in `frontend/src/api/websocket.ts` and remove cancelled subscriptions from `pendingSubscriptions` when `unsubscribe()` is called before the socket opens.
- [x] **Remove deprecated WebSocket hook** `frontend/src/hooks/useWebSocket.ts`: file no longer exists and has no imports.

---

## 3. Medium — UI, Theme Tokens, Charts & Performance

### Theme & UI Primitives
- [x] **Fix `--color-primary` vs `--color-card` contrast** in `frontend/src/styles/globals.css`: primary is `#2563EB` against `#0E1223` cards.
- [x] **Refine `--color-accent` usage** in `frontend/src/components/ui/button.tsx` and `frontend/src/components/ui/tooltip.tsx`: ghost/outline hovers use `muted`, tooltip uses the card surface instead of neon green.
- [x] **Fix event handler merging in `Tooltip`** (`frontend/src/components/ui/tooltip.tsx`): caller and tooltip handlers both run, and refs are merged.
- [x] **Replace `window.confirm(...)`** with an accessible `ConfirmDialog` in `PositionsTable.tsx`, `CapitalManagement.tsx`, and `TradeJournal.tsx`.
- [x] **Add `color-scheme: dark`** on `html` in `frontend/src/styles/globals.css`.
- [x] **Replace `transition-all` with explicit transition properties** across `AppShell.tsx`, `Topbar.tsx`, `Sidebar.tsx`, `tabs.tsx`, and pages (only a Storybook story still uses it).

### Live Chart (`frontend/src/pages/Chart.tsx`)
- [x] **Add `ResizeObserver` or `autoSize: true`** to `createChart` options: both are in place.
- [x] **Wire Refresh, Fullscreen, and Watchlist Close buttons**.
- [x] **Connect indicator toggles and bottom status bar** to real chart series/crosshair data: ORB/VWAP/RSI/EMA/MACD are computed from candles, and the status bar follows the crosshair.
- [x] **Lazy-load `Chart` (and `UpstoxIntraday`, `TraderDesk`)** in `frontend/src/App.tsx`.

### Bundle & Code Consolidation
- [x] **Consolidate charting libraries**: `Invest.tsx` migrated from `chart.js` / `react-chartjs-2` to `recharts`; both packages removed from `package.json`/lockfile.
- [x] **Remove duplicated `formatCurrency` / `formatPercent` helpers** in `Portfolio.tsx`, `Invest.tsx`, `Tools.tsx`, `TraderDesk.tsx`, `UpstoxIntraday.tsx`, `AIAnalysis.tsx`, and `Results.tsx`; they now use shared helpers from `frontend/src/components/ui/cn.ts`.

---

## 4. Low — Cleanup & Test Coverage

- [x] **Remove unused Vite/Storybook boilerplate** from `frontend/src/stories/` and `frontend/src/assets/` (`hero.png`, `vite.svg`, `typescript.svg`).
- [x] **Add unit/integration tests** for `usePositionsStore`, `useCapitalStore`, `useOrdersStore`, `api/client.ts`, and `api/websocket.ts`.
  - `src/stores/paper-trading/paperTradingStores.test.ts` — market fills, limit queuing, close accounting, reset, config merge.
  - `src/api/client.test.ts` — headers, query params, 204, 4xx no-retry.
  - `src/api/websocket.test.ts` — pending unsubscribe, immediate subscribe, pending flush.
- [x] **Expand Playwright E2E coverage** in `frontend/e2e/dashboard.spec.ts`: sidebar sub-tab deep links, Paper Trading order/position flow, and the offline news fallback.
