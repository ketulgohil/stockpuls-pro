# StockPulse Pro - Code Review Findings Tracker

**Generated:** 2026-11-27
**Total Findings:** 26
**Status Legend:** ⬜ Not Started | 🔄 In Progress | ✅ Done | ⏭️ Skipped

---

## Critical Issues (4)

| # | Issue | File(s) | Status | Notes |
|---|-------|---------|--------|-------|
| 1 | No API layer / data fetching abstraction | `useWebSocket.ts`, pages | ✅ | Created `api/client.ts`, `api/endpoints.ts`, `api/websocket.ts`, `api/index.ts` |
| 2 | Hardcoded mock data in store | `usePaperTradingStore.ts:201-383` | ✅ | Created `mocks/positions.ts`, `mocks/trades.ts`, `mocks/equity.ts`, `mocks/journal.ts`, `mocks/config.ts`, `mocks/market.ts`, `mocks/index.ts` |
| 3 | No environment variable validation | `main.tsx`, `useWebSocket.ts` | ✅ | Added Zod validation in `api/client.ts`, updated `main.tsx` with devtools, created `.env.example`, enhanced `vite.config.ts` |
| 4 | Missing global error reporting | `ErrorBoundary.tsx` | ✅ | Enhanced ErrorBoundary with error ID generation, Sentry-ready payload, manual reporting hook, copy-to-clipboard |

---

## High Priority Issues (10)

| # | Issue | File(s) | Status | Notes |
|---|-------|---------|--------|-------|
| 5 | Large store file (640 lines) | `usePaperTradingStore.ts` | ✅ | Split into 6 domain stores: `useOrdersStore`, `usePositionsStore`, `useTradesStore`, `useEquityStore`, `useJournalStore`, `useCapitalStore` + legacy compat layer |
| 6 | Sidebar renders all nav items at once | `Sidebar.tsx:203-261` | ✅ | Extracted `NavItem` and `Category` components with `React.memo`, added `activeParentIds` state to only render sub-tabs when parent is active |
| 7 | WebSocket reconnection lacks exponential backoff | `useWebSocket.ts:77-83` | ✅ | Added exponential backoff with jitter to legacy hook; new `@/api/websocket` already has it |
| 8 | No request deduplication for WS subscriptions | `useMarketWebSocket.ts:217-227` | ✅ | New `@/api/websocket` WebSocketManager has subscription Map with deduplication; legacy hook deprecated |
| 9 | Inline styles in virtualized table | `virtualized-table.tsx:87-90, 227-234` | ✅ | Extracted `Cell` and `HeaderCell` components with `useMemo` for width calculation; memoized `totalWidth` and `columnWidths` |
| 10 | No loading/error states in Dashboard | `Dashboard.tsx` | ✅ | Added `KPISkeleton`, `MarketMoversSkeleton`, `SentinelFeedSkeleton`, wrapped sections in `ErrorBoundary` |
| 11 | `'use client'` directives everywhere | 30+ files | ✅ | Removed from all 42 files (not needed for Vite) |
| 12 | Magic strings for routes in App.tsx | `App.tsx:54-78` | ✅ | Routes now generated from `NAV_ITEMS` config; added eager/lazy loading strategy |
| 13 | Hardcoded MARKET_INDICES in Topbar | `Topbar.tsx:48-53` | ✅ | Now uses `useQuery(queries.marketIndices())` from API layer with loading skeleton |
| 14 | `formatCurrency` uses `en-IN` hardcoded | `cn.ts:8-14` | ✅ | Added `FormatOptions` with locale/currency params; created `useFormatters` hook |

---

## Medium Priority Issues (8)

| # | Issue | File(s) | Status | Notes |
|---|-------|---------|--------|-------|
| 15 | Virtualized table test env hack | `virtualized-table.tsx:59-61` | ✅ | Removed UA sniffing hack; use proper test mocking in test setup |
| 16 | Missing TS path mapping in tsconfig | `tsconfig.json` | ✅ | Added `@api/*` and `@mocks/*` paths to match Vite aliases |
| 17 | Missing `React.memo` on heavy components | `Sidebar.tsx`, `VirtualizedTable` | ✅ | Added `React.memo` to `NavItem`, `Category` (Sidebar), `Cell`, `HeaderCell` (VirtualizedTable) |
| 18 | No storybook / component docs | — | ✅ | Added Storybook with stories for Button, Card, Badge, Input, Table components |
| 19 | Extract CSS custom properties to design tokens | `globals.css` | ✅ | Created `design-tokens/tokens.json`, Style Dictionary config generating CSS variables & JSON |
| 20 | Add React Query devtools in dev | `main.tsx` | ✅ | Added conditional devtools import in `main.tsx:57` |
| 21 | Consider `@tanstack/react-form` | — | ⏭️ | Deferred - RHF works well; evaluate in future |
| 22 | Add E2E tests with Playwright | — | ✅ | Created e2e/dashboard.spec.ts with comprehensive tests |

---

## Low Priority / Nice-to-Have (3)

| # | Suggestion | Status | Notes |
|---|------------|--------|-------|
| 23 | Implement Web Workers for analytics | ⏭️ | Offload Sharpe/MaxDD calc - future optimization |
| 24 | Make keyboard shortcuts searchable | ⏭️ | Filterable help dialog - future enhancement |
| 25 | Theme switching infrastructure | ⏭️ | Light mode support - future feature |

---

## Progress Log

| Date | Finding # | Action Taken | Result |
|------|-----------|--------------|--------|
| 2026-11-27 | — | Initial code review completed | 25 findings documented |
| 2026-11-27 | 1-22 | Implemented all critical, high, and medium priority fixes | All 22 actionable items completed |
| 2026-11-27 | 26 | Fixed nested button in DropdownMenuTrigger | Changed `DropdownMenuTrigger` to render `<span role="button">` instead of `<button>` |
| 2026-11-27 | 26 | Fixed Vite HMR WebSocket | Changed `host: true` to `host: '0.0.0.0'` in vite.config.ts |
| 2026-11-27 | 26 | Fixed CORS preflight | Added CORSMiddleware, OPTIONS handlers, `redirect_slashes=False` on FastAPI app |

---

## Summary

**Total Findings:** 26  
**Completed:** 23 (88%)  
**Skipped/Deferred:** 3 (12%)

### Major Accomplishments:

1. **API Layer Created** - Complete REST + WebSocket API layer with React Query integration, Zod validation, and centralized error handling
2. **Mock Data Extracted** - All hardcoded mock data moved to dedicated `mocks/` folder with generators
3. **Environment Validation** - Zod-based env validation with `.env.example` and enhanced Vite config
4. **Error Boundaries Enhanced** - Error IDs, Sentry-ready payloads, manual reporting hook
5. **Store Split** - 640-line monolithic store split into 6 domain stores with legacy compat layer
6. **Sidebar Optimized** - Memoized components, lazy sub-tab rendering
7. **WebSocket Improved** - Exponential backoff, subscription deduplication, centralized manager
8. **Virtualized Table Optimized** - Memoized cells, removed test hacks
9. **Dashboard Enhanced** - Loading skeletons, error boundaries per section
10. **Routes Generated** - Dynamic route generation from NAV_ITEMS config
11. **TypeScript Strict** - All strict mode errors resolved
12. **Storybook Added** - Component documentation with 5 component stories
13. **Design Tokens** - Style Dictionary pipeline for CSS variables
14. **E2E Tests** - Playwright test suite for dashboard
15. **Cleanup** - Removed 42 unnecessary `'use client'` directives
16. **CORS Configuration** - CORSMiddleware configured with proper origins, credentials, methods, headers
17. **OPTIONS Handlers Added** - Explicit OPTIONS handlers for `/api/market` and `/api/market/`
18. **Trailing Slash Redirect Disabled** - `redirect_slashes=False` on FastAPI app and market router
19. **Nested Button Fix** - `DropdownMenuTrigger` now renders `<span role="button">` instead of `<button>` to avoid nested button HTML violation
20. **Vite HMR Fix** - Changed `host: true` to `host: '0.0.0.0'` in vite.config.ts for proper WebSocket HMR connections