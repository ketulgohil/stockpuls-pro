# StockPulse Pro — Project Status & Handoff

**Last Updated:** 2026-11-30  
**Branch:** `main` (24 commits ahead of `origin/main`)  
**Working Directory:** `/var/www/html/stockpuls-pro`

---

## 🎯 Project Overview

Complete migration of StockPulse Pro trading terminal from vanilla JS monolith → **Vite + React 19 + TypeScript + Tailwind v4** across 6 structured phases. All code builds, lints, and type-checks cleanly.

---

## ✅ Phase Completion Status

| Phase | Description | Status | Key Deliverables |
|-------|-------------|--------|------------------|
| **0** | Foundation | ✅ **Complete** | Design tokens (Fira Code/Fira Sans, Dark OLED #020617, Density 8, Variance 6, Motion 6), 20 UI primitives, 145 tests, style-dictionary |
| **1** | App Shell | ✅ **Complete** | AppShell, collapsible Sidebar (256px), Topbar with WS status/ticker, React Router v7 lazy routes |
| **2** | Core Tabs | ✅ **Complete** | Dashboard KPI grid, Market 4 sub-tabs, Chart with lightweight-charts (live WS candlesticks) |
| **3** | Paper Trading | ✅ **Complete** | 7 sub-tabs: Orders, Positions, Analytics (Recharts), Journal, Equity Curve, Capital Mgmt, Auto Trade — Zustand store |
| **4** | Advanced Tabs | ✅ **Complete** | 25+ pages: Screener, Signals, Sentinel AI, TraderDesk (10-step), UpstoxIntraday (5 tabs), Backtest, Heatmap, Compare, News, AIAnalysis, Watchlist, Sectors, IPO, Calculators, Tools, Gold, MutualFunds, Results, Invest, Analysis |
| **5** | Polish & Harden | ✅ **Complete** | axe-core a11y audit, ErrorBoundary, PWA (manifest.json + sw.js), rollup-plugin-visualizer |
| **6** | Cutover/Deploy | ✅ **Code Ready** | nginx-staging.conf, deploy-staging.sh (auto-rollback), verify-staging.sh |

---

## 🔧 Critical Fixes Applied

| Issue | Fix Location | Resolution |
|-------|--------------|------------|
| CSS sidebar overlap | `frontend/src/styles/globals.css` | Removed blanket `margin:0;padding:0` reset |
| Chart infinite loop | `frontend/src/hooks/useWebSocket.ts`, `frontend/src/pages/Chart.tsx` | `useRef` for symbol/timeframe, `isLoadingRef` guard, stable `handleMessage` deps |
| CORS on `/market/indices` | `frontend/vite.config.ts`, `frontend/src/api/endpoints.ts` | Relative paths + `/api/market` proxy |
| HMR WebSocket failure | `frontend/vite.config.ts` | Root cause: dev server not running (or IPv4-only bind + custom `hmr.clientPort` disabling Vite's direct-connection fallback). Fix: `host: true` (dual-stack), no custom `hmr` object. If the error reappears, check `ss -tln \| grep 5173` first — it usually means Vite is down; restart with `cd frontend && npm run dev` (no `--host` CLI flags, they override the config). |
| Sentry DSN validation | `frontend/src/api/client.ts` | Accept empty string → `undefined` |
| Radix Slot nesting error | `frontend/src/components/layout/Topbar.tsx` | `DropdownMenuTrigger asChild` → `Tooltip` → `Button` |
| API error cascade | `frontend/src/components/layout/Topbar.tsx` | `placeholderData: MOCK_MARKET_INDICES`, `retry: false` |

---

## 📦 Tech Stack

- **Frontend:** React 19, TypeScript 5, Vite 5, Tailwind CSS v4 (@tailwindcss/vite)
- **State:** Zustand (global), TanStack Query (server)
- **Charts:** lightweight-charts (candlesticks), Recharts (analytics)
- **UI:** Radix UI primitives (DropdownMenu, Tooltip, etc.), Lucide icons
- **Testing:** Vitest + React Testing Library (145 tests)
- **A11y:** axe-core
- **PWA:** Service Worker (cache-first shell, stale-while-revalidate API)
- **Deploy:** nginx (SPA + legacy at `/legacy/` + `/api` + `/ws` proxy), auto-rollback deploy script

---

## 🚀 Deploy Instructions

### 1. Fix Git Push (SSH Key Issue)
```bash
# Option A: Add SSH key to ketulgohil GitHub account
# Option B: Switch to HTTPS with PAT
git remote set-url origin https://<PAT>@github.com/ketulgohil/stockpuls-pro.git

# Then push
git push origin main
```

### 2. Staging Deployment
```bash
# On staging server
cd /var/www/html/stockpuls-pro
./deploy-staging.sh          # Builds, deploys nginx, health checks, smoke tests
./verify-staging.sh          # Comprehensive verification (25 pages, API, WS, SW, manifest)
```

### 3. Rollback (if needed)
```bash
./deploy-staging.sh --rollback
```

---

## 📁 Key Files for Future Sessions

| Category | Files |
|----------|-------|
| **Entry** | `frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/components/layout/AppShell.tsx` |
| **Shell** | `Sidebar.tsx`, `Topbar.tsx` (WS ticker, notifications, user menu) |
| **Pages** | `frontend/src/pages/*.tsx` (25+ pages, all lazy-loaded) |
| **Hooks** | `useWebSocket.ts` (base + `useMarketWebSocket` + `useChartData`) |
| **API** | `client.ts`, `endpoints.ts`, `websocket.ts` |
| **Stores** | `useAppStore.ts`, `usePaperTradingStore.ts`, `paper-trading/*.ts` |
| **Config** | `vite.config.ts`, `nginx-staging.conf`, `deploy-staging.sh`, `verify-staging.sh` |
| **Design** | `style-dictionary.config.*`, `src/design-tokens/`, `src/styles/tokens/` |

---

## ⚠️ Known Risks / Blockers

1. **Git Push Blocked** — SSH key `ketul-vovance` lacks permission to `ketulgohil/stockpuls-pro.git`. Must fix auth before CI/CD or staging deploy.
2. **No Live Backend** — Frontend uses mock data fallbacks (`placeholderData`). Real WS endpoint `ws://localhost:8000/ws/market-data` and REST `/api/*` need backend running.
3. **Large Chunks** — `charts` (609 KB) and `index` (395 KB) exceed 500 KB warning. Consider manualChunks optimization later.
4. **Storybook Config** — Stories use `@storybook/react-vite`; ensure framework package installed if adding more stories.

---

## 🔄 Next Steps (if continuing)

1. **Fix SSH auth → push → deploy staging**
2. **Connect live backend** (WebSocket + REST) — remove `placeholderData` fallbacks
3. **E2E tests** with Playwright (login → chart → paper order)
4. **Performance** — code-split heavy pages, optimize chunk sizes
5. **Production deploy** — adapt nginx config for SSL, domain, CDN

---

## 🧠 For New Agents

- Read this file first: `PROJECT_STATUS.md`
- Check memory: `.remember/recent.md`, `.remember/today-*.md`
- Build/lint: `cd frontend && npm run build && npm run lint`
- All 25+ pages are deep-linkable via `NAV_ITEMS` in `frontend/src/config/navigation.ts`
- Design system: OLED dark (#020617), Fira Code mono, Density 8 spacing, semantic colors (`text-bullish`, `text-bearish`, `text-warning`, `text-muted-foreground`)
- Never use emoji — Lucide icons only
- Ponytail mode active — prefer minimal, correct changes over features