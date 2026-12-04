# StockPulse Pro browser and design review

The original observations below describe an earlier preview. The retest records what still applies to the current redesign. See the [code-level audit checklist](./completed/FRONTEND_REVIEW_CHECKLIST.md).

## Retest on December 4, 2026

Tested the local working tree based on `7e2d0de` in Chrome 155 at 1440 × 900 and 375 × 812. The smaller viewport was browser emulation. Portfolio figures and market stream scenarios used controlled API responses.

- The notifications menu identifies its cards as samples. The profile menu labels match their destinations, including Trading utilities and Open Upstox. These entries open their respective pages. Chart reports its stream or polling state in the instrument header. The shell no longer shows a status badge for the legacy WebSocket.
- The Breadth tab charts sample counts of 52-week highs and lows. The India VIX card displays the current quote and daily high and low when available.
- Chrome opened Sentinel, used keyboard Quick Search, switched Paper Trading tabs and opened a nested route, rendered Invest, and completed a sample backtest. The mobile paper tab strip scrolls horizontally and keeps the active tab in view. Portfolio totals keep their currency units together. The Screener input reserves space for its search icon.
- The chart fixture populated candles on first load and recovered from a disconnect across a candle boundary without moving a scrolled-back viewport. Opening and resizing the watchlist reused history, and leaving Chart closed the stream.
- Across ten tested routes, the topbar titles fit and the document stayed within the viewport at both widths. Holdings and similar wide tables use their own scroll regions.
- The original hot-module replacement error and intermittent body width still need reproducible steps on the current build. The older contrast and table reports need their own targeted checks. Physical-phone testing and release approval remain open in the [redesign checklist](./STOCKPULSE_PRO_REDESIGN.md).

## Original observations

The observations below are historical. Checked entries have a corresponding result in the dated retest.

## 1. Runtime, console, and network errors

- [x] **Fix `/sentinel` runtime crash (`Slot.Slot` error)**
  - **Observed**: Loading `/sentinel` briefly shows skeleton cards, then crashes into `ErrorBoundary` ("Component Error in Sentinel AI Desk"):
    `Error: Slot failed to slot onto its children. Expected a single React element child or Slottable.`
  - **Root Cause**: `frontend/src/pages/Sentinel.tsx` (lines 578, 584, 723) is the only page using `<Button asChild>`, and `frontend/src/components/ui/button.tsx` (lines 61–89) renders `{loading && (<>...</>)}{children}` inside `<Slot>`, passing multiple child slots (`false` + `<a>`) to Radix `Slot`.
- [ ] **Resolve Vite HMR `SUB_TAB_MAP` export error**
  - **Observed**: Console logged `SyntaxError: The requested module '/src/components/layout/Sidebar.tsx?t=...' does not provide an export named 'SUB_TAB_MAP'` and `[hmr] Failed to reload /src/App.tsx` during HMR after `SUB_TAB_MAP` was extracted to `frontend/src/config/sub-tabs.ts`. (Hard reload clears stale module graph.)
- [x] **Verify WebSocket / live data readiness on `/chart` and Topbar**
  - **Observed**: `0` failed HTTP requests (`status >= 400`) on `/`, `/chart`, `/invest`, etc. However, Topbar and Sidebar show a static `WS: 42ms` / `42ms` indicator, and `/chart` opens with `LIVE WS · Loading…` and a blank canvas until switching timeframe (`1D` → `5m`).

## 2. Broken and incomplete user flows

### Navigation and subtab routing
- [x] **Fix Paper Trading tab switching & deep links (`/paper-trading/:subTab`)**
  - **Observed**: Navigating to `/paper-trading/orders` or clicking any tab (`Orders`, `Analytics`, `Journal`, `Equity Curve`, `Capital Mgmt`, `Auto Trade`) updates the URL, but the content remains stuck on `Positions` (`No open positions`), making all 6 other Paper Trading tabs unreachable.
  - **Root Cause**: `frontend/src/App.tsx` (line 116) registers the route param as `:subId` (`path={`${item.path}/:subId`}`), while `frontend/src/pages/PaperTrading.tsx` (line 26) reads `useParams<{ subTab?: string }>()` (`subTab`), which is always `undefined`. Check `UpstoxIntraday.tsx` and `TraderDesk.tsx` for the same param mismatch.
- [ ] **Fix occluded Sidebar collapse button**
  - **Observed**: The top-left `StockPulse Pro` brand title and collapse button are covered by the sticky `<header>` (`Topbar`) and cannot be clicked normally (only `Ctrl+B` toggles sidebar collapse).
  - **Root Cause**: `Sidebar` (`fixed inset-y-0 left-0`) and `Topbar` (`sticky top-0`) in `frontend/src/components/layout/AppShell.tsx` share `z-[var(--z-sticky)]`, and `Topbar` renders later in DOM with `lg:pl-68` padding rather than `lg:ml-64`, painting its opaque/blur background over the top of the sidebar.
- [x] **Wire Sidebar `Settings` button**
  - **Observed**: Clicking `Settings` in the sidebar footer does nothing.

### Topbar controls and Quick Search (`⌘K`)
- [x] **Fix `DropdownMenuContent` portal positioning (Notifications & User Profile)**
  - **Observed**: Both menus render offscreen at the bottom of `<body>` (`x=0, y=930.14`, below the `900px` viewport) instead of anchored to their trigger buttons.
  - **Root Cause**: `DropdownMenuContent` in `frontend/src/components/ui/dropdown-menu.tsx` (lines 234–277) portals to `document.body` with `className="absolute ..."` and an empty `updatePosition()` stub (`// Position handled by portal`), with no `top`/`left` coordinates computed from `triggerRef`.
- [x] **Fix nested interactive triggers in Topbar dropdowns**
  - **Observed**: Outer trigger clicks fail (`no_own_hit_point`) because `Topbar.tsx` nests `<Button>` inside `<DropdownMenuTrigger>` (`<span role="button">`).
- [x] **Wire Notification & Profile menu items**
  - **Observed**: `View All Sentinel Alerts`, `Sentinel Settings`, `Shortcuts Reference`, `API Credentials`, and `Disconnect Upstox` close the menu without navigating or triggering actions.
- [x] **Implement Quick Search (`⌘K`) results & keyboard navigation**
  - **Observed**: Opening `⌘K` focuses the input and `Escape` closes it, but typing `RELIANCE` or `chart` shows no results and `ArrowDown` / `Enter` do nothing.

### Live chart (`/chart`)
- [x] **Fix initial blank canvas on `/chart`**
  - **Observed**: Initial visit shows `LIVE WS · Loading…` with a blank chart area until switching timeframes (e.g. `1D` → `5m`).
- [x] **Fix Watchlist dropdown positioning**
  - **Observed**: Clicking `Watchlist` turns the button solid green and renders the Watchlist panel offscreen at `y=914` (`Close` button at `y=873`).
  - **Root Cause**: `frontend/src/pages/Chart.tsx` (line 339) places `absolute top-full` inside the full-height page wrapper (line 259) instead of inside the chart header bar container.
- [ ] **Fix symbol/data desync & hardcoded overlays**
  - **Observed**: `RELIANCE` header shows `₹2,980.4` while candles plot around `₹1,349.10`; switching to `TCS` updates header quote (`₹4,120.1`) while candles show `₹2,522.30` and `ORB 15m` (`₹2,965 – ₹2,985`) / `VWAP` (`₹2,972.10`) remain hardcoded to RELIANCE.
- [ ] **Fix chart resize when collapsing sidebar**
  - **Observed**: Pressing `Ctrl+B` shifts the canvas `x` from `280` to `124`, but canvas width remains `1044px`, leaving empty space on the right (missing `ResizeObserver` or `autoSize: true`).
- [ ] **Unblock `Switch to mock data` button & wire `Fullscreen` / `Refresh` buttons**
  - **Observed**: `Switch to mock data` button is occluded behind the price-scale/canvas layer; `Fullscreen` does not enter fullscreen.

### Other pages
- [ ] **Strategy Backtest (`/backtest`)**: Clicking **Run Backtest** left status at `Idle` during the check; investigate why the action did not visibly advance/complete and fix the double chevron arrows on `<select>` controls.
- [ ] **Market (`/market`)**: Index prices disagree with the Topbar ticker (`NIFTY 50` shows `24,180` vs Topbar `25,648.5`), negative percentage changes omit `-`, and the `Breadth` tab renders text placeholders instead of charts.
- [ ] **Wealth & Invest (`/invest`)**: Fix SIP Tracker calculation/display mismatch (e.g., HDFC Mid-Cap Opportunities Fund shows `+12.20%` on `Invested: ₹58.50 L`, `Value: ₹12.98 L`).
- [ ] **Screener (`/screener`)**: Mock generator assigns random sectors (e.g., `RELIANCE` listed under `Utilities`).

## 3. Visual, contrast, and CSS issues

- [ ] **Fix near-black text on dark surfaces (missing/invalid CSS variables & primary token contrast)**
  - **Active sidebar links** (`Dashboard`, `Paper Trading`, `Upstox Intraday`, `Trader Desk`, `Live Chart`, `Portfolio`, `Orders`): render near-black text (`--color-primary: #0F172A`) on dark navy (`#020617` / `#0E1223`), making active route labels nearly illegible.
  - **Dark-on-dark icons & buttons**: `Hide indicators` on `/chart`, header icons on `/paper-trading` and `/portfolio` (`Portfolio & Holdings`, `Sector Exposure`), and active `Core Portfolio` tab on `/watchlist` have low-contrast dark text/icons.
  - **Invalid `hsl(var(--...))` colors**:
    - `/upstox`: `VOL RATIO` and `SCORE` columns render near-black text on dark rows.
    - `/watchlist`: `VWAP` column renders near-black text on dark rows.
    - `/invest`: `Portfolio Growth` area chart and `Fund Performance` bar chart render solid black fills/bars with dark axis labels because Chart.js configs reference `hsl(var(--primary))`, `hsl(var(--muted-foreground))`, and `hsl(var(--border))`.
- [ ] **Fix bright-green `Settings` active/hover states**
  - **Observed**: Active/hovered `outline` and `ghost` buttons (such as `Settings` in sidebar or `Watchlist` on `/chart`) switch to bright green (`bg-accent`) with dark text, visually overpowering primary actions.

## 4. Responsive and layout issues

### Desktop (`1440×900`)
- [ ] **Fix Topbar `<h1>` truncation & ticker overflow**
  - Topbar page titles truncate aggressively across routes (`Da...`, `Paper ...`, `Upstox ...`, `Trader D...`, `Li...`, `Por...`, `Marke...`, `Sentine...`, `Wealth ...`, `Strategy ...`).
  - Ticker strip clips `INFY` / `IN...` at the right edge, and `Quick Search...` wraps onto two lines.
- [ ] **Fix horizontal table overflow & cell wrapping**
  - `/portfolio`: Holdings table overflows right (`P&L`, `Day Chg`, `Weight`, `Sector` clipped) and wraps currency values (`₹6.13 / L`).
  - `/watchlist`: `Tags` and `Actions` columns overflow right; `High/Low` wraps across 4 lines.
  - `/upstox`: `ACTION` column (`Analyze` buttons) overflows off the right edge.
  - `/market`: `High/Low` wraps around the `BEARISH` badge.
- [ ] **Fix overlapping form icons/arrows**
  - `/screener`: Magnifying glass icon overlaps `Search symbol...` placeholder text.
  - `/backtest`: `<select>` dropdowns show double chevron arrows.
- [ ] **Investigate intermittent `1015px` layout width**
  - Between some client-side navigations at `1440×900`, `<body>` briefly measured `1015px` (`< lg`), hiding the desktop sidebar until viewport was re-applied.

### Mobile (`375×812`)
- [ ] **Fix mobile drawer showing icon-only nav items (no labels / empty accessible names)**
  - **Observed**: Opening the mobile hamburger drawer renders `252px` wide with `StockPulse Pro` and `Settings`, but all nav items render as icons only without text labels.
  - **Root Cause**: `frontend/src/components/layout/Sidebar.tsx` (lines 76, 116) gates item labels behind `{!sidebarCollapsed && !isMobile && (...)}`, which hides labels whenever `isMobile` is `true`—should be `(!sidebarCollapsed || isMobile)`.
- [x] **Fix Paper Trading mobile tablist clipping**
  - **Observed**: Tablist container is `287px` wide while tabs span `~515px`, clipping `Journal` at the card edge and pushing `Equity Curve`, `Capital Mgmt`, and `Auto Trade` offscreen without clean horizontal scroll containment. Positions header also wraps `MTM` and `Day` stats awkwardly.
- [ ] **Improve mobile table/KPI formatting on `/` and `/portfolio`**
  - `/portfolio`: 2-column KPI grid wraps compact currency values (`₹37.33 / L`, `₹50.30 / L`), and the `Holdings (10)` table is `948.5px` wide inside a `375px` viewport.
  - `/`: `Top Market Movers` `Signal` column clips inside the table scroll container.

## 5. What worked during the original review

- **Core routing & HTTP health**: `/`, `/chart`, `/upstox`, `/traderdesk`, `/paper-trading`, `/portfolio`, `/market`, `/screener`, `/watchlist`, `/invest`, and `/backtest` all serve `200 OK` with zero failed network requests.
- **Topbar Density Toggle & Help (`?`) Modal**: Density toggle cleanly switches `<main>` padding; `?` modal opens and closes cleanly (`Got it` / `Escape`).
- **Sidebar desktop primary navigation & `Ctrl+B`**: Clicking `Paper Trading`, `Upstox Intraday`, and `Trader Desk` in the desktop sidebar navigates and expands sub-tabs; `Ctrl+B` smoothly collapses/expands the sidebar (`256px` ↔ `64px`).
- **In-page filtering/tabs**: Portfolio search (`Search holdings...`), Market tab switching (`Indices`, `Breadth`, `Sectors`, `FII/DII`), Screener preset filters (`Intraday Gainers`, `Clear Filters`), Watchlist tab/symbol filtering, and Chart symbol search + indicator badge toggles all respond cleanly.
