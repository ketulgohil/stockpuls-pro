# Mobile UI/UX Audit — StockPulse Pro

**Date:** 2026-12-29  
**Viewports Tested:** `390×844` (iPhone 14/15 portrait) and `375×812` (core shell checks)  
**App URL:** `http://127.0.0.1:5173/` (live Vite frontend + FastAPI backend on `127.0.0.1:8000`)  
**Authentication:** Tested unauthenticated first, then authenticated via the topbar StockPulse API key modal (`Manage StockPulse API key (connected)`)  
**Scope:** App Shell, mobile drawer, topbar popovers/modals, and all 18 routes in [`frontend/src/config/navigation.ts`](../frontend/src/config/navigation.ts)

---

## Executive Summary

Page-level horizontal overflow is well controlled across most routes (`body` stays within `375–390px`), **but mobile usability is severely impacted by five systemic issues**:

1. **Topbar title crushed to 1–2 characters on every route** once the `Open` market status badge loads (`13.6–21.6px` wide).
2. **Global API Key modal trapped inside the 56px topbar** because `<header>` uses `backdrop-blur-md`, creating a CSS containing block for `position: fixed`.
3. **Wide multi-column data tables inside narrow `276–332px` wrappers** across `/screener`, `/portfolio`, `/watchlist`, `/market`, `/paper-trading`, `/traderdesk`, `/backtest`, `/compare`, and `/tools` — clipping prices mid-digit and hiding key columns/actions offscreen.
4. **Horizontal overflows in interactive bars** on `/chart` (toolbar reaches `x=706px`) and `/paper-trading/capital` (`Reset account` overflows past `390px` to `x=445.5px`).
5. **Widespread undersized touch targets** (`16–32px` height vs the `44×44px` minimum) across header buttons, tab bars (`25.3px` on `/paper-trading`), table sort headers (`16–20px`), quick-pick chips (`20px`), filter pills (`24px`), and action buttons (`32px`).

### Severity Breakdown

| Severity | Count | Examples |
|---|---:|---|
| **Critical** | 6 | Crushed topbar `h1`, `/chart` toolbar overflow, `/screener` `1300px` table, `/portfolio` `1130px` table, `/watchlist` `1186px` table in `276px` box, `/paper-trading/capital` button overflow |
| **High** | 18 | Trapped API key modal, undersized topbar/drawer targets, no mobile search, inline `/chart` drawers, `/paper-trading` & `/upstox` overflowing tabs, `/traderdesk` `276px` tables, `/backtest` unreadable tooltip, `/sentinel` `27,454px` feed, `/news` clipped button, `/heatmap` no-op tiles & bad aria names, `/compare` overlapping chart labels |
| **Medium** | 20+ | `32–40px` buttons/inputs/tabs, uneven wrapping, tall `<select>` alignment, prolonged tab loading states, TanStack Query devtools overlay |
| **Low** | 7 | Copy/entity glitches, center-aligned card headers, transient aborted polls on fast route changes |

---

## 1. Global / App Shell

### Critical
- **Topbar page title crushed to 1–2 characters once the `Open` status pill renders**
  - **Code:** [`Topbar.tsx`](../frontend/src/components/layout/Topbar.tsx#L208-L214)
  - **Detail:** `header h1` shares the narrow left flex area with `<MarketStatusBadge />` (`Open`) while 5 right-side icons stay visible on `<640px`.
  - **Measured (`390×844`):**
    - Before `Open` pill loads: `Dashboard` → `Dashboa...` (`82px` wide), `Paper Tra...`, `Upstox Int...`, `Strategy B...`.
    - With `Open` pill loaded: `header h1` collapses to `13.6–21.6px`: `"L."` (`/chart`), `"M"` (`/market`, `/news`, `/heatmap`), `"S."` (`/screener`, `/strategy-lab`, `/sentinel`, `/compare`), `"W.."` (`/watchlist`), `"P..."` (`/portfolio`), `"P.."` (`/paper-trading`), `"U."` (`/upstox`), `"T.."` (`/traderdesk`), `"A..."` (`/ai-analysis`), `"T..."` (`/tools`), `"I..."` (`/ipo`).
    - At `375×812`: `/portfolio` and `/watchlist` `h1` width is `26.9px`.
  - **Suggested fix:** On `<640px`, hide or compact secondary topbar controls (e.g., move Density toggle into User menu or Settings, keep `MarketStatusBadge` as a compact dot or move it into a sub-row/drawer) so `header h1` has readable width.

### High
- **API Key modal renders trapped flush at `(0, 0)` inside the 56px topbar**
  - **Code:** [`GlobalApiKeyButton.tsx`](../frontend/src/components/layout/GlobalApiKeyButton.tsx#L130-L138) inside [`Topbar.tsx`](../frontend/src/components/layout/Topbar.tsx#L190)
  - **Detail:** `<header>` uses `backdrop-blur-md`, which creates a CSS containing block for `position: fixed` descendants. As a result, the modal overlay measures `382×55px` at `x=0, y=0`, covering the hamburger menu and header with no visible viewport backdrop or margin.
  - **Additional modal issue:** `Cancel` and `Save & verify` buttons are `32px` tall (`<44px`).
  - **Suggested fix:** Render the dialog with `createPortal(..., document.body)` and bump footer buttons to `min-h-[44px]` on mobile.
- **Topbar `Notifications` & `User account menu` buttons are undersized (`32×32px`)**
  - **Code:** [`Topbar.tsx`](../frontend/src/components/layout/Topbar.tsx#L298-L307)
  - **Measured (`390×844`):** `32×32px` at `x=302, y=12` and `x=338, y=12` with only a `4px` gap.
  - **Note:** `Notifications` popover (`320×180px`) and `User account menu` (`224×206px`) fit inside `390px`.
- **Mobile navigation drawer items fall below `44px` height**
  - **Measured (`390×844`):** Drawer is `288×844px`; close button is `44×44px`. Most nav links are `40px` tall (`Live Chart` is `42px`); bottom `Settings` link is `32px` tall (`263×32px`). Lower items (`Trading Utilities`, `IPO Tracker`) require scrolling and sit visually near the bottom `Settings` footer.
- **No mobile entry point for Quick Search (`⌘K`)**
  - **Code:** [`Topbar.tsx`](../frontend/src/components/layout/Topbar.tsx#L233) uses `hidden sm:flex` with no mobile search icon in the header or drawer.

### Medium
- **Floating TanStack Query devtools button overlaps bottom-right content**
  - **Detail:** `40×40px` button at `x=326, y=788` overlaps bottom-right metrics on `/`, `"Time (IST)"` on `/chart`, the last `Chart` button (`TANLA`) on `/upstox`, and card corners across `/sentinel`, `/news`, `/heatmap`, `/tools`, and `/ipo`.
  - **Suggested fix:** Dev-only, but consider hiding on narrow mobile viewports or increasing bottom scroll padding in dev mode.

---

## 2. Daily Flow (Core) Pages

### `/` — Dashboard
- **High — Tiny quick-shortcut pills & card links**
  - Top shortcuts (`Open chart`, `Watchlist`, `Analytics`): `32px` tall at `390×844`, shrinking to `28px` tall at `375×812`.
  - `Open Auto Trade`: `158×32px`.
  - Card action links (`Market Pulse`, `Portfolio`, `Open simulator`, `Sentinel Desk`): `19px` tall.
- **Medium — Cramped 3-column grid in `Paper trading simulator` card**
  - Metric label `"Realized gross P&L"` wraps onto 3 lines at `390px`, and the bottom-right metric collides with the devtools button.

### `/chart` — Live Chart
- **Critical — Top chart toolbar overflows horizontally to `x=706px`**
  - `"Events"` (`x=352..426`) is clipped at the viewport edge.
  - `"Watchlist"` (`x=428..515`), `"Fullscreen"` (`x=524..568`), `"Workspace tools"` (`x=570..614`), `"Layouts"` (`x=616..660`), and `"Bar Replay"` (`x=662..706`) are completely offscreen with no scroll indicator.
- **High — Select dropdown wrapping/alignment & undersized symbol picker**
  - `Chart symbol`: `144×40px`.
  - `"15 min"` `<select>` wraps onto 2 lines; `"Candles"` and `"All bars"` render text top-aligned instead of vertically centered.
- **High — Duplicate `"Watchlist"` buttons**
  - One wraps onto its own row inside the quote header (`NSE ₹1,222.80 -0.62%`); a second sits offscreen at `x=428` in the scrollable toolbar.
- **High — Inline `Indicators` and `Chart alerts` panels push the chart canvas below the fold**
  - Expanding either panel pushes page height to `1463px` (`375px`) / `1537px` (`390px`). Use a bottom sheet or overlay drawer on mobile.
- **Medium — Drawing strip & tall session footer**
  - Drawing bar consumes a `56px` strip; session navigator footer is `382×266px` with 2 rows of session buttons and `"Time (IST)"` wrapping beneath `"Refresh"`.
- **Low — Console noise**
  - `[App] Global Error: null`
  - `ResizeObserver loop completed with undelivered notifications.`

### `/market` — Market Pulse
- **High — `All Indices` table (`838.9px` wide) inside a `332px` scroll box**
  - `"Change %"` clips mid-header on the right edge; `"High / Low"`, `"Volume"`, and `"Signal"` are hidden offscreen.
- **High — Table sort buttons are `20px` tall** (`Index`, `Last price`, `Change`, `Change %`, `Volume`).
- **Medium — `Refresh` & 4 tabs (`Indices`, `Breadth`, `Sectors`, `FII/DII`) are `32px` tall and wrap onto 2 rows** (`FII/DII` wraps alone to row 2).
- **Medium — Prolonged loading states** on `Sectors` (`"Loading sectors..."`) and `FII/DII` (`"Loading institutional flows..."`).

### `/screener` — Stock Screener
- **Critical — `Results (87 stocks)` table is `1300px` wide inside a `308px` container**
  - `Symbol` column alone is `240px` wide, leaving only `68px` for `Last price` (`170px` wide). Header clips to `"Last pri"` and prices clip right at `"₹"`.
  - Columns `Change %`, `Volume`, `Signal`, `Sector`, `Setups`, and `Chart` are offscreen up to `x=1337`.
- **High — First row clips under sticky table header on scroll** (`AXISBANK` cut in half vertically).
- **High — Tiny row symbol buttons (`24px` tall) & unlabeled Chart icon buttons (`40×32px`)**
  - Row chart icon button at `x=1280` has no `aria-label` or accessible text.
- **Medium — All 8 preset pills & `Export CSV` are `32px` tall.** (Good: `Search symbol...` input is `308×44px`.)

### `/watchlist` — Watchlist (Authenticated, 63 Saved Stocks)
- **Critical — 7-column `Saved watchlist` table (`1185.7px` wide) squeezed into a `276px` scroll box**
  - Double-nested horizontal padding (`53px` each side) leaves only `276px` for the table.
  - Only `Symbol` and a clipped `Price` (`₹3,467.1` cut off) fit; `Change`, `Setups`, `Last trade`, `Signals`, and `Actions` are hidden offscreen.
- **High — `"From Strategy Lab Videos"` rows shrink-wrap to uneven widths**
  - `DIVISLAB` ends at `x=273`, `BANKBARODA` at `x=266`, `HDFCBANK` at `x=252`.
- **Medium — Search submit button wraps below input** (`Search` `77×40px` drops to row 2).
- **Medium — Undersized buttons (`32px` tall):** Quick-add pills, `Sync NIFTY 50`, `Refresh`, row `Chart` / `Notes and alerts` / `Remove` buttons.
- **Medium — Unauthenticated state note:** `GET /api/watchlist?include_quotes=false` returns `401`; the inline link `"Paper Trading → Auto Trade"` wraps awkwardly across 2 lines.

### `/portfolio` — Portfolio (Authenticated, 5 Holdings)
- **Critical — 11-column `Holdings (5)` table (`1130.5px` wide) overflows `~316px` card**
  - Only `Symbol`, `Qty`, `Avg Price`, and clipped `LTP` (`₹316.` instead of `₹316.75`) are visible.
  - `Invested`, `Current`, `P&L`, `Day Chg`, `Weight`, `Sector`, and `Actions` (`Sell`, `Remove`) are offscreen.
- **High — Column sort buttons are `16px` tall** (`Symbol` `44.3×16px`, `P&L` `24.5×16px`).
- **High — `Add holding` appends inline form at the bottom of the page with no scroll or focus**
  - Opens offscreen below the fold without indicating anything happened.
- **Medium — Undersized buttons (`32px` tall):** `Add holding`, `Refresh`, `Retry portfolio`, `Connect portfolio`, row `Sell` (`49.6×32px`), `Save holding`, `Cancel`. (Good: row `Remove` icon is `44×44px`.)
- **Low — Uneven wrapping:** `Refresh` drops alone onto row 2; `Buy Price (₹)` wraps alone onto row 2 inside the `Add Holding` form.

---

## 3. Trading Desk Pages

### `/paper-trading` — Paper Trading (all 9 tabs audited)
- **Critical — `Capital Mgmt` header buttons overflow off the right edge of `390px`**
  - `Deposit` (`x=166`), `Withdraw` (`x=277`), and `Reset account` (`x=401.5..445.5`) push `55.5px` past the `390px` viewport without wrapping.
- **High — 9-tab bar overflows horizontally (`x=29..950`) with tiny `25.3px`-tall tabs**
  - `Analytics` clips at the right edge on initial view; 5 tabs sit completely offscreen.
- **High — Wide tables overflow narrow wrappers**
  - `Eligible Stocks`: 7-column table (`769.6px`) hides 4+ columns and `Chart` buttons (`x=693`).
  - `Auto Trade`: 11-column table (`1237.2px`, 39 rows) hides almost every column offscreen.
- **High — Undersized filter pills & sub-nav controls (`24–32px` tall)**
  - `Eligible Stocks` indicator filter pills: `24px` tall.
  - `Analytics`: `Auto Trial` / `Manual Desk` toggles (`24px`), `Refresh` / `Auto Trade` / `Manual` (`32px`).
  - `Auto Trade`: `Kill Switch` (`32px`), 6 sub-tabs (`32px`), `Pause entries` (`40px`).
  - `Journal`, `Capital Mgmt`, `Experiment`: action buttons are `32–38px`.

### `/upstox` — Upstox Intraday (all 5 tabs audited)
- **High — 5-tab bar overflows horizontally (`x=29..844`) at `36px` height**
  - `Confluence Signals` clips mid-icon; `Intraday Paper Desk` and `ORB Backtest` are completely offscreen.
- **Medium — Undersized buttons (`32–40px` tall):** `Refresh`, `View all Eligible Stocks (incl. AGP123R)`, all 13 row `Chart` buttons (`63.5×32px`), `Open paper order ticket` (`32px`), `Run ORB replay` (`40px`).
- **Low — Devtools overlay** covers bottom-right `Chart` button on `TANLA`.

### `/traderdesk` — Trader Desk (10-Step)
- **Critical — Tables squeezed into `276px`-wide scroll wrappers (`53px` side padding)**
  - `1. Scanner` (`711.5px` wide): hides `Session close`, `Session volume`, and `Analyze <SYMBOL>` buttons (`x=580`).
  - `10. Alert rules` (`699.2px` wide): hides `Condition`, `State`, and `Triggered at`.
- **High — `Quick pick` symbol chips are `20px` tall** (`M&M` is `41.6×20px`).
- **Medium — 10-step navigation wraps across 5 rows (`32px` buttons)**
  - Combined with the `Market Regime` card, active step content starts around `y≈980px` (entirely below the fold on initial load).
- **Medium — Undersized buttons (`32–40px`):** `Strategy Lab`, `Paper Trading`, `Check`, `Refresh`, `Open ORB replay` (`32px`); form submits (`40px`).
- **Low — Center-aligned heading/Refresh button** on Step 10 (`Alert rules`) above a left-aligned table.

### `/backtest` — Strategy Backtest
- **High — Dark-theme equity chart tooltip is unreadable**
  - Bright white tooltip box with pale gray date text (`2026-08-14`) makes the date nearly invisible and covers the middle of the small mobile chart.
- **High — Equity chart X-axis rightmost date label clipped** (`2026-12-28` → `2026-12-2`).
- **High — `Simulated trades` table (`460.2px`) overflows `276px` container**
  - Clips `Price` mid-value (`₹1,4...`) and hides `P&L before costs`.
- **High — `Quick pick` chips are `20px` tall.**
- **Medium — Undersized buttons:** `View RELIANCE chart` (`32px`), `Run backtest` (`40px`). (Good: form inputs stack cleanly at `≥44px`.)

---

## 4. Research & Lab Pages

### `/strategy-lab` — Strategy Lab
- **High — `Details` button on Import history items appears to do nothing on click**
  - Clicking `Details for file_3.mp4` opened no modal/dialog and showed no inline expansion.
- **Medium — Undersized touch targets**
  - `Refresh` and 8× `Details` buttons (`32px`), consent checkboxes (`16×16px`), inputs (`40px`), `Save reference` / `Upload video` (`40px`).

### `/sentinel` — Sentinel AI Desk
- **High — Unpaginated 100-alert list creates a `27,454px`-tall scroll**
  - Both `Alert feed` and `Desk findings` tabs render all 100 cards at once without pagination or "Load more" (and `Desk findings` shows the same list as `Alert feed` until tapping individual cards).
- **Medium — `Routine digests` tab remained on `"Loading routine digests…"`**
- **Medium — Wrapping tabs & 79 controls `<44px`**
  - 3 tabs (`36px` tall) wrap onto 2 rows.
  - Filter chips (`All (100)`, `HIGH (100)`, `With Setups (37)`): `24px` tall.
  - `Refresh`, `View findings`, and `View chart` buttons: `32px` tall.

### `/ai-analysis` — AI Analysis
- **Medium — Undersized touch targets**
  - `Quick analyze` chips: `20px` tall; `Analyze stock` button: `40px` tall; `View chart` link `<44px`.
- **Medium — AI summary fallback & missing EPS** (`"AI summary unavailable. Desk findings are shown above."`, `"EPS: ₹N/A"` for `RELIANCE`).

### `/news` — Market News (`Financial News & Sentiment`)
- **High — `Check for updates` button text wraps and clips vertically inside `32px` height** (`"Check for"` / `"updates"` touches top/bottom borders).
- **Medium — `<select>` styling & placeholder truncation**
  - Sort combobox (`Latest First`) shows excess empty vertical space with stacked chevron styling.
  - Search placeholder truncates (`"Search headlines, symbols, c"`).
- **Medium — 30 controls `<44px`:** `Check for updates`, `Show updated headlines`, 8 category filter chips (across 3 rows), and 20 `Read at source` links are all `32px` tall.
- **Low — Unescaped HTML entity (`&amp;`)** appears in NSE F&O headline/summary text.

---

## 5. Tools Pages

### `/heatmap` — Market Heatmap
- **High — Corrupted accessible names & no-op stock tile clicks**
  - Tile buttons exposed truncated/empty accessible names (`"₹1"`, `"TCS, ₹2"`, `""` for `HDFCBANK`).
  - Clicking a tile (`RELIANCE`) neither opened a detail sheet/tooltip nor navigated.
- **Medium — Failed network call (`HTTP 404`)**
  - `GET /api/portfolio/nifty50` returned `404` twice on load (falls back to 28 NIFTY 50 / 10 BANK NIFTY stocks).
- **Medium — Tall `<select>` vertical alignment & jagged toolbar**
  - `Filter by sector` and `Sort heatmap stocks` (`44px` tall) align text to the top leaving ~20px empty space below.
  - `ALL STOCKS` (`32px`) sits vertically misaligned beside `All sectors` (`44px`).
  - Search placeholder truncates (`"Search symbols, names, sec"`).
- **Medium — Undersized buttons (`32px`):** `Refresh`, `NIFTY 50`, `BANK NIFTY`, `ALL STOCKS`.
- **Low — Subtitle mismatch on mobile:** Says `"Larger tiles represent higher estimated market cap."` while mobile uses a uniform 2-column grid (`140×96px` tiles).

### `/compare` — Stock Comparison
- **High — `Daily close index` chart X-axis labels collide and clip**
  - Labels run together into `"11-1811-2512-01 12-08 12-1512-2112-29"`, and `"12-29"` clips to `"12-2"`.
- **High — `Comparison metrics` table (`988.5px`) overflows `308px` container**
  - 7 of 9 columns (`Change`, `P/E Ratio`, `Market Cap`, `52W High`, `52W Low`, `Div Yield`, `Sector`) are pushed offscreen.
- **Medium — Undersized controls:** `Quick add` & stock chips (`20px`), table sort buttons (`20px`), `Refresh` (`32px`).

### `/tools` — Trading Utilities
- **High — Overflowing / clipped tables inside `276px` wrappers**
  - `Expiry Calendar` (`358px` inside `276px`): `"View contracts for 2026-12-29"` clips to `"View contracts for 202..."`.
  - `Contract Details` (`601px` inside `276px`, 377 rows): hides `Option`, `Lot size`, `Tick size`, `Weekly` and clips `Strike (₹)`.
  - `Holiday Calendar` (`344px` inside `276px`): also remained on `"Loading…"` past 5s.
- **Medium — 8 utility tabs wrap across 5 rows at `32px` height**; `Refresh` (`32px`), `Open Trading Calculators` (`40px`), and 8 external footer links (`20px`).
- **Low — Center-aligned card headers** above left-aligned form fields and tables.

### `/ipo` — IPO Tracker
- **Medium — `<select>` styling & search input height**
  - `Market segment` and `Sort issues` (`44px`) align text to the top with empty bottom space.
  - Search input is `40px` tall.
- **Medium — 11 controls `<44px`:** `Refresh` (`32px`), 2-line company expand buttons (`39.4px`), review links (`Chittorgarh`, `InvestorGain`, `Broker reviews` at `26px`), footer links (`19.2px`).
- **Low — Slow initial load:** Initial `/api/more/ipo` logged `net::ERR_ABORTED` and took ~6s before rendering 4 open IPOs.

---

## Informational Note: `Downstox` Provider Label
Multiple pages ([`Tools.tsx`](../frontend/src/pages/Tools.tsx#L199), [`IPO.tsx`](../frontend/src/pages/IPO.tsx#L382), [`Market.tsx`](../frontend/src/pages/Market.tsx#L503), [`TraderDesk.tsx`](../frontend/src/pages/TraderDesk.tsx#L223)) display `"Downstox"` as the feed provider name (matching [`IPO.test.tsx`](../frontend/src/pages/IPO.test.tsx#L16)). Confirm whether `"Downstox"` is intentional or should be renamed to `"Upstox"`.

---

## Recommended Fix Order

1. **Shell & Modals (highest impact across all 18 routes)**
   - Move `GlobalApiKeyButton` dialog to `createPortal(..., document.body)` ([`GlobalApiKeyButton.tsx`](../frontend/src/components/layout/GlobalApiKeyButton.tsx#L130)).
   - Fix `Topbar` mobile layout so `header h1` isn't crushed by `MarketStatusBadge` + 5 right icons ([`Topbar.tsx`](../frontend/src/components/layout/Topbar.tsx#L208)).
   - Add a mobile Quick Search icon button; bump `Notifications` / `User` buttons and drawer links to `≥44px`.
2. **Overflowing Toolbars & Headers**
   - `/paper-trading/capital`: allow header action buttons to wrap (`flex-wrap`) so `Reset account` stays inside `390px`.
   - `/chart`: deduplicate `Watchlist` button, collapse secondary toolbar tools into a mobile overflow menu, and move `Indicators` / `Alert` panels into bottom sheets/drawers.
   - `/news`: remove fixed `32px` height / `whitespace-nowrap` clip on `Check for updates`.
3. **Mobile Table Strategy (`<640px`)**
   - Remove unnecessary double-nested card padding (`53px` each side → `12–16px` on mobile) across `/watchlist`, `/traderdesk`, `/backtest`, `/tools`.
   - Convert high-column tables (`/screener`, `/portfolio`, `/watchlist`, `/paper-trading` Auto Trade, `/compare`, `/market` All Indices) to stacked mobile cards or pinned `Symbol` + key metrics with clear scroll cue.
   - Fix sticky header row overlap and add `aria-label` to `/screener` Chart icon button.
4. **Charts, Tooltips & Pagination**
   - `/backtest`: theme Recharts tooltip for dark mode and add right margin to prevent X-axis label clipping.
   - `/compare`: reduce X-axis tick count / add right margin so dates don't overlap or clip.
   - `/sentinel`: paginate or add "Load more" (e.g., 20 alerts per page) instead of rendering 100 cards at once.
5. **Touch Targets, `<select>` Alignment & Functional Fixes**
   - Raise `16–32px` buttons, tabs, sort headers, filter chips, and `20px` quick-pick chips to `≥40–44px` tap targets on mobile.
   - Vertically center `<select>` text styling globally on mobile.
   - Fix `/strategy-lab` `Details` button no-op, `/heatmap` tile click + accessible names + `404` on `/api/portfolio/nifty50`, and `/news` unescaped `&amp;`.
