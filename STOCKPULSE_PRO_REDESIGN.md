# StockPulse Pro redesign

**Design brief and implementation checklist for the React app.** Start with `/chart`, then roll the design system through the platform. The chart release establishes the visual language, interaction patterns, and test baseline for the other routes.

## Pilot preview

The local React preview is available at [Chart](http://127.0.0.1:5173/chart), [Dashboard](http://127.0.0.1:5173/), and [Watchlist](http://127.0.0.1:5173/watchlist). **Settings → Appearance** saves the pilot theme. In **Workspace tools → Chart theme**, choose **Follow terminal** or a chart-specific palette. Existing chart preferences carry forward as overrides. Instrument Sans and IBM Plex Mono are served with the frontend.

The preview includes a dedicated drawing rail, a mobile drawing sheet, a single OHLCV legend, keyboard candle inspection, and a persistent return from replay. Chart status labels distinguish the exchange session, quote freshness, and streaming or polling connection. The dashboard orders market movers, the portfolio snapshot, and common actions. The full-page watchlist identifies its sample content.

Chrome captured the chart at 1440, 1280, 1024, 768, and 390 px in both palettes. The automated axe scan reported no violations on the chart at 390 px in either palette. The browser exercised the keyboard price menu, watchlist and drawing controls, permission rejection, and authenticated alert confirmation against the real alert router with temporary storage. A controlled WebSocket disconnect verified polling fallback and a history refresh on reconnect. Range reconciliation has a regression test for retaining the visible candle when missing bars are inserted.

All five rollout waves are available in the local preview. Chrome also verified native zoom at 125%, 150%, and 200% in both palettes. The release checklist records the remaining device, accessibility, and data scenarios.

## 1. Visual direction and current problems

Use warm graphite surfaces, ivory text, and one restrained lilac accent. Let candles, prices, and tables carry the visual weight. Use flat panels, clear dividers, and consistent spacing. Reserve teal and red for price direction and position outcomes. Use explicit labels for data status, alerts, and order state.

The primary audience is active Indian-market traders who need to find an instrument, read price action, and set a level quickly. Occasional users get clear entry points through labeled controls and familiar tables. The visual reference is a compact market terminal with a dedicated work surface and tools grouped by task.

| Current issue | Design response |
| --- | --- |
| The 1440 px chart repeats symbol and quote information. Several market badges compete with the plot, and the drawing rail overlays the left side of the candles. | Use one instrument header and one candle legend. Give desktop drawing tools a dedicated rail outside the plot. |
| At 390 px the chart header wraps into several rows, and the open watchlist covers part of the plot and tool rail. | Use a compact instrument header and action row. Give the watchlist an intentional modal drawer and put drawing controls in a touch sheet. |
| The global ticker competes with the route title, and the full sidebar consumes chart width. The desktop captures showed truncated route titles. | Protect route-title space. Collapse global navigation on chart routes by default and make the index ticker optional in that workspace. |
| The active theme has competing blue, green, and cyan accents. The chart draws its own hex colors while the app has CSS theme values and generated token files. | Give surfaces, actions, price direction, and state separate roles. Feed canvas colors from the shared theme mapping. |

Chrome inspection covered the current chart at 1440 px and 390 px and a dashboard snapshot. A second agent independently reviewed the chart source. The full route rollout below is a design scope, with visual and functional verification required for each route. [App shell](frontend/src/components/layout/AppShell.tsx) · [Top bar](frontend/src/components/layout/Topbar.tsx) · [Current theme](frontend/src/styles/globals.css) · [Chart](frontend/src/pages/Chart.tsx)

## 2. Platform design system

Default to dark. Build the chart and shell against both palettes, and expose a platform theme switch after the pilot routes pass in both modes. Map existing chart-theme preferences to a chart override or inherit the platform setting when no override exists.

| Role | Dark | Light | Where to use it |
| --- | --- | --- | --- |
| Application background | `#141411` | `#F7F5EF` | Shell and page background |
| Surface / canvas | `#1B1A17` | `#FFFDFA` | Chart canvas and primary content |
| Raised surface | `#24231F` | `#F2EFE8` | Menus, secondary sections, table hover |
| Strong text | `#F4F2ED` | `#211E1B` | Headers, values, primary labels |
| Secondary text | `#B2AFA8` | `#5B574F` | Metadata, labels, axis ticks |
| Decorative divider | `#393730` | `#DCD7CB` | Panels and table dividers |
| Interactive outline | `#77746A` | `#837C70` | Control boundaries where needed |
| Primary and focus accent | `#BAADF4` | `#58429B` | Main action, selection, focus |
| Text on filled primary | `#161323` | `#FFFFFF` | Filled action labels |
| Positive / rising | `#69C5AC` | `#16735D` | Gain, rising candles, positive P&L |
| Negative / falling | `#F49A94` | `#A53939` | Loss, falling candles, negative P&L |
| Caution | `#F1C477` | `#805200` | Stale quote, alert pending, warning |
| Information | `#A9BDE7` | `#345B96` | Replay, provider context, notices |
| Decorative chart grid | `#302E29` | `#E9E5DA` | Low-emphasis chart grid |

Secondary text on raised surfaces measures **7.18:1 dark** and **6.26:1 light**. Filled primary labels measure **9.01:1** and **7.87:1**, respectively. The proposed interactive outline clears **3:1** on raised backgrounds in both modes. Recheck rendered colors for tinted badges, chart labels, and focus rings. Decorative grid and interactive borders have their own tokens.

| Element | Specification |
| --- | --- |
| Typography | **Instrument Sans** for headings, forms, navigation, and amounts. Use tabular figures and right-align numeric columns. Reserve **IBM Plex Mono** for ticker symbols and technical readouts. Self-host the selected font files with system fallbacks. |
| Type scale | 24/30 px page title, 18/24 section title, 14/20 standard UI, 13/18 dense data, 12/16 compact axis or timestamp labels. Use 16 px form text on small touch screens. |
| Spacing and shape | Use 4, 8, 12, 16, 24, and 32 px spacing. Use 6 px radii for controls and 8–10 px for panels. Keep the plot close to the workspace edges. Reserve shadows for overlays. |
| Interaction | One filled primary action per task area. Use outlines for secondary actions and quiet icon buttons for familiar controls. Hold mobile chart targets at 44×44 px. Give icon buttons accessible names and keyboard-triggered tooltips. |
| Motion | Keep hover and surface transitions near 120–180 ms and respect reduced motion. Market updates should not shift surrounding values or reorder a row holding keyboard focus. |

### Foundation checklist

- [x] **P0** Select one maintained token source. Generate CSS variables and a typed palette mapping for canvas, DOM, and Recharts. Inventory literal colors across page components and chart panes before migrating.
- [x] **P0** Standardize buttons, inputs, selects, tooltips, tabs, tables, status chips, and price-change cells. Document default, hover, focus, selected, disabled, pending, and error states.
- [x] **P0** Add roles and text labels for direction, market session, quote freshness, alert lifecycle, paper simulation, and destructive actions. Add a sign, shape, marker, or label wherever color communicates meaning.
- [x] **P0** Keep focus visible across both themes. Verify sticky controls, sheets, menus, and floating app widgets leave the focused element reachable and visible.
- [x] **P1** Reduce sidebar badge proliferation, fix truncation in the top bar, and standardize navigation labels. Protect the route title before displaying the market ticker.
- [x] **P1** Add one Storybook fixture for component comparisons. Include light/dark, loading, partial, empty, stale, closed, offline, permission error, and retry.

The [terminal palette](frontend/src/styles/terminalTheme.ts) supplies CSS and chart colors. The color inventory covered the React pages and chart panes. The remaining page and drawing-handle literals were migrated to semantic tokens. User-selected drawing and study colors are kept in saved layouts. The [Storybook comparison](frontend/src/features/chart/ChartPalette.stories.tsx) exercises both palettes and the loading, partial, empty, stale, closed, offline, permission, and retry states.

| State | Shared control treatment |
| --- | --- |
| Default and hover | Buttons and fields use the surface and boundary tokens. Hover adds a surface tint to enabled controls. |
| Focus | Keyboard focus uses the theme focus ring. Chart overlays follow the focus order of their associated controls. |
| Selected | Tabs use a selected indicator and accessible state. Toggle controls expose their pressed state. |
| Disabled | Disabled controls use muted text and native disabled behavior where available. |
| Pending | Keep the action label visible or replace it with a progress label. Prevent duplicate submissions. |
| Error | Present a message with the relevant field or action. Preserve entered values and offer retry when appropriate. |

## 3. Chart workspace design

### Desktop composition

~~~text
┌──────────────────────────────────────────────────────────────────────────────┐
│ StockPulse   Chart                            Search platform · Account      │
├────────┬─────────────────────────────────────────────────────────────────────┤
│ Nav    │ RELIANCE · NSE   ₹1,335.80  +0.01%    Market open · Live quote      │
│ rail   │ 5m  15m  1h  1D  ▾  Candles  Indicators  Alert  Watchlist  •••  ⛶   │
│        ├──────┬────────────────────────────────────────────┬────────────────┤
│        │ Draw │ 03 Dec, 11:30 IST  O · H · L · C · V      │ Watchlist      │
│        │ Line │                                            │ Symbol Last  % │
│        │ Snap │                Candlestick plot            │ RELIANCE   …  │
│        │ More │                                     Price  │ TCS        …  │
│        │      ├────────────────────────────────────────────┤                │
│        │      │ Volume / enabled indicator panes           │ Details · News │
│        │      ├────────────────────────────────────────────┴────────────────┤
│        │      │ Range · Scale · Fit           Last trade 11:30:06 IST       │
└────────┴──────┴─────────────────────────────────────────────────────────────┘
~~~

- **Instrument header.** Make the symbol field the instrument switcher. Group exchange, last price, and signed session change around it. Show separate labels for market session and freshness, with both IST timestamps in status details. Put day high/low and fundamentals in instrument details.
- **Command row.** Keep interval favorites, picker, chart type, Indicators, Alert, Watchlist, and fullscreen on the first level where space allows. Group comparison, layouts, replay entry, pane arrangement, scale modes, and theme under workspace controls. Active replay gets a dedicated control strip and a persistent **Return to live** action.
- **Plot.** Give drawing tools a 48–56 px desktop rail. Show a stable OHLCV legend at the top of the figure. Expand the indicator row when several studies are active. Add keyboard candle inspection and a compact data view for selected and nearby candles. Keep the axis and latest price readable.
- **Context.** Dock a 280–320 px watchlist where plot width supports it. Default columns are symbol, last price, and signed percentage. Expose absolute change, volume, and market state as optional columns. Preserve sort direction and selected symbol. Use labeled tabs for Details, Fundamentals, and News, and dedicated management views for alerts and drawings.
- **Scale and time.** Keep range, Fit, linear/logarithmic, and auto-scale reset together near the chart controls. For any future percentage or indexed axis, define the normalization rule before applying it to comparisons, indicators, and drawings.

### Tablet and mobile composition

~~~text
┌───────────────────────────────┐
│ Menu  Chart      Watchlist    │
│ RELIANCE · NSE  ₹1,335.80     │
│ 15m ▾  Candles ▾  Tools  •••  │
├───────────────────────────────┤
│ Market open · Live quote      │
│ O · H · L · C                 │
│                               │
│            Candles      Price │
│                               │
│ Volume              Time (IST)│
├───────────────────────────────┤
│ Draw     Indicators    Alert  │
└───────────────────────────────┘
~~~

- At **1280 px and above**, allow a docked watchlist plus plot. At **768–1279 px**, collapse the nav rail and dock the watchlist only when the workspace has room for a useful plot. Below **768 px**, use a modal watchlist drawer and a bottom sheet for drawing and indicator tools. Drive the switch by measured content width so browser zoom behaves like a smaller screen.
- Collapse secondary values into details before wrapping the action row. Keep symbol, interval, price, tool activation, and alert creation within easy reach. Provide focused candle inspection for touch through a discoverable inspect action.
- Choosing a drawing tool closes the sheet, announces the selection, and makes cancellation reachable. Use labeled numeric fields for exact prices. Keep pinch and pan in the plot and scroll in the drawer or sheet. Respect safe areas and preserve the current drawing draft when the viewport rotates.
- In short landscape and at high zoom, allow vertical workspace scrolling. Keep the canvas, axes, and exit controls reachable throughout fullscreen and sheet transitions.

### Chart implementation checklist

- [x] **P0** Recompose the route into instrument header, command row, plot, drawing rail, context panel, and footer. Keep the chart instance mounted during UI-only changes such as opening panels or changing breakpoints.
- [x] **P0** Preserve company-name search, keyboard result selection, symbol aliases, URL symbol/resolution, Back and Forward, cancellation of stale requests, and existing deduplication of quote and history requests.
- [x] **P0** Separate exchange session, quote freshness, and connection status in chart and watchlist. Show trade and receipt times in IST, use exchange-specific session windows, and retain history-driven weekly and monthly candles.
- [x] **P0** Keep replay isolated. Preserve step, play, pause, speed, scrub, and return to live. Stop candle and indicator values at the selected bar, suppress live overlays and companion panes as required, and guard alert creation from the canvas, watchlist, drawing list, and Alerts panel.
- [x] **P0** Apply canvas tokens to candle bodies and wicks, axes, chart grid, overlays, oscillators, comparisons, and crosshair. Give price, selected drawings, alerts, and draft levels distinct labels or line patterns. Evaluate filled versus hollow candle cues. Preserve custom drawing and study colors.
- [x] **P0** Show pending, saved, rejected, paused, expired, and triggered alert states. Keep the form data on failure and distinguish a draft line from a confirmed alert. Give contextual price actions a touch and keyboard entry point.
- [x] **P1** Implement keyboard candle inspection outside drawing mode. Read candle time, OHLCV, and active studies. Test Shift+F10, Escape, Tab, and Shift+Tab from the price menu, including predictable return or onward focus. Announce deliberate actions and errors without announcing every live tick.
- [x] **P1** Add canvas selection and handles for drawings. Provide keyboard alternatives for adjusting coordinates and using lock, hide, copy, delete, undo, and redo. Retain the drawing list for non-pointer access.
- [x] **P1** Show workspace and layout save outcomes, including local-storage failures. Keep unsaved edits in session for retry. Preserve existing named layouts, visible range, linear/logarithmic preference, indicators, pane heights, and drawings through migration.
- [x] **P1** Verify up to three companion panes, shared crosshair, aligned time and gaps, and visible range. Cover type, theme, fullscreen, watchlist changes, and orientation. Keep paper overlays identifiable as simulations.
- [ ] **P1** Deliver the touch watchlist drawer and drawing sheet. Verify pinch, pan, sheet scrolling, alert access, active drawing focus, and rotation on physical hardware.
- [x] **P2** Track event markers, paper-position-linked risk/reward, authenticated workspace persistence, and Telegram delivery as their own increments in the [remaining implementation plan](CHART_TRADINGVIEW_PLAN.md).

## 4. Platform rollout checklist

Apply the new system to representative routes before migrating each category. Keep route URLs, sub-tabs, and existing data behavior available throughout.

### 1 · Pilot

`/chart`, `/`, `/watchlist`

- [x] Ship the chart workspace and shared shell.
- [x] Reorder Dashboard around market summary, portfolio snapshot, and next actions.
- [x] Align full-page and chart watchlists.
- [x] Validate loading, stale, offline, and failed data.

### 2 · Market research

[Market](http://127.0.0.1:5173/market), [Screener](http://127.0.0.1:5173/screener), [Sectors](http://127.0.0.1:5173/sectors), [Heatmap](http://127.0.0.1:5173/heatmap), [Compare](http://127.0.0.1:5173/compare), [Analysis](http://127.0.0.1:5173/analysis)

- [x] Extend the saved terminal palette and standardize filter controls, sortable columns, scrollable tables, Indian number units, and signed changes.
- [x] Add a signed heatmap scale, an unchanged band, and keyboard-accessible stock details.
- [x] Use a single comparison view for sortable metrics and daily closes indexed to 100 on the first trading date shared by the plotted stocks. Preserve missing dates as gaps.

Market breadth, the Market sector snapshot, institutional flows, and Analysis trades use the existing sample datasets and are labeled in the interface. Chrome verified all six routes with fixtures, including 390 px layouts, sorting, filters, and retry after a quote failure. Market and Compare also rendered live API responses.

### 3 · Trading desks

[Portfolio](http://127.0.0.1:5173/portfolio), [Paper Trading](http://127.0.0.1:5173/paper-trading/orders), [Upstox](http://127.0.0.1:5173/upstox/paper), [Trader Desk](http://127.0.0.1:5173/traderdesk/step-6), [Backtest](http://127.0.0.1:5173/backtest)

- [x] Share order and position state labels across the desk views.
- [x] Identify market-marked holdings, the Upstox paper feed, the local paper simulator, and sample workflows at their entry points and actions.
- [x] Add paper order review and confirmation, history, cancellation, and quote recovery. Standardize price and quantity labels, gross P&L and fee disclosures, and holdings concentration.
- [x] Label Backtest results as generated samples. Validate the date range before running and disclose excluded costs.

Chrome verified all five routes at 390 px, theme persistence, simulated order and position flows, and recovery from quote and portfolio failures. The browser run used controlled API responses and made no API writes. The order and position tests operated on disposable browser storage.

### 4 · Signals and content

[Signals](http://127.0.0.1:5173/signals), [Sentinel](http://127.0.0.1:5173/sentinel), [AI Analysis](http://127.0.0.1:5173/ai-analysis), [News](http://127.0.0.1:5173/news), [Results](http://127.0.0.1:5173/results)

- [x] Give feeds a stable order for instrument, reason, timestamp, and status.
- [x] Label generated analysis and source freshness.
- [x] Preserve scroll and focus as updates arrive.

Chrome verified all five routes at 390 px with controlled responses. A background News refresh preserved both the focused article and its scroll position. The fixtures also covered News retry and fallback, Sentinel actions, and Results sorting.

### 5 · Investing and utilities

[IPO](http://127.0.0.1:5173/ipo), [Gold](http://127.0.0.1:5173/gold), [Mutual Funds](http://127.0.0.1:5173/mutual-funds), [Invest](http://127.0.0.1:5173/invest), [Calculators](http://127.0.0.1:5173/calculators), [Tools](http://127.0.0.1:5173/tools)

- [x] Consolidate form layouts, currency/percentage units, errors, and result tables.
- [x] Audit nested tabs, Settings, the fallback page, and navigation for both themes.

Chrome verified all six routes and the fallback at 390 px in both palettes, including Settings focus return, nested routing, calculator validation, and quote and data retries.

Use the rollout to clarify financial data, risk labels, and order outcomes. Treat changes to calculations, execution, or permissions as separate functional work. [Route inventory](frontend/src/App.tsx) · [Navigation configuration](frontend/src/config/navigation.ts)

## 5. Release checklist

- [ ] **Visual.** Capture light and dark at 1440, 1280, 1024, 768, and 390 px. Verify native browser zoom at 125%, 150%, and 200%, and rotation on a physical phone with a sheet open and a drawing in progress. Record emulated and real-device results separately.
- [x] **Core task timing.** Start with a loaded chart and closed panels. Change interval, add an indicator, and create a price alert. Stop at server confirmation. Record the existing under-10-second target and separate UI time from API wait. Repeat with keyboard and touch.
- [x] **Market-data trust.** Exercise streaming, polling, stale receipt, old trade, closed/holiday, special session, missing schedule, replay, and reconnect. Disconnect across a candle boundary. Reconcile the gap without duplicates or moving a scrolled-back viewport. Verify demo and cached values are labeled accurately.
- [x] **State and compatibility.** Open existing workspaces and saved layouts. Switch symbols rapidly under delayed responses. Cover chart type, scale, theme, fullscreen, and pane arrangement. Confirm that old candles never appear under a new symbol and that drawings and alert rules retain their intended state.
- [x] **Accessibility.** Run automated checks and manually exercise search, watchlist sorting, candle inspection, drawing, and alerts with keyboard and a screen reader. Check 4.5:1 text contrast and 3:1 for necessary graphical information and interactive boundaries, visible focus, reduced motion, and adequate touch targets.
- [x] **Performance.** Compare before and after using the same history length, indicators, and tick cadence. Verify incremental live bar updates, stable layout, and subscription cleanup. Check that resizing and opening panels do not trigger unnecessary history fetches.
- [ ] **Pilot approval.** Review five chart states together before platform rollout: open market, stale/reconnect, keyboard drawing, mobile watchlist, and replay. For every rollout wave, verify representative routes with working data and an error fixture.

### Verification results

| Automated input | Total to server confirmation | Local API round trip | Browser and automation |
| --- | ---: | ---: | ---: |
| Mouse | 847 ms | 4 ms | 843 ms |
| Keyboard | 880 ms | 5 ms | 875 ms |
| Emulated touch | 1,194 ms | 3 ms | 1,191 ms |

All three runs met the 10-second target against the authenticated alert router with disposable local data. The latest regression run took 0.91–1.26 seconds across the three input modes. The measurements include Playwright overhead. Production API latency and physical touch timing remain unmeasured.

Chrome verified native zoom at all three levels in both palettes, plus portrait and landscape emulation with an active drawing. It also exercised saved layouts, chart type, scale, theme inheritance and override, fullscreen, three companion panes, the keyboard price menu, and server-confirmed alerts. Opening the watchlist and resizing the chart reused the main history request. Chrome also verified company-name keyboard search, Back and Forward, cancellation of a delayed symbol request, replay scrub and playback, and storage recovery after a simulated quota failure. A browser disconnect across a five-minute candle boundary switched the chart to polling, exposed a stale quote during a failed refresh, and restored streaming. The refreshed history included a duplicate candle. Keyboard inspection confirmed a single recovered candle, and the scrolled-back logical range stayed within 0.05 bars of its original edges. Browser fixtures also confirmed the delayed-trade, closed, special-session, and unavailable-schedule labels. The chart and legend both reflected the incremental live close. Leaving Chart closed its WebSocket without opening a replacement. Watchlist example content is labeled separately from its market quotes.

Keyboard inspection now drives the companion crosshair. Chrome verified that the crosshair stayed clear for a missing companion candle, resumed at the adjacent candle, and cleared when inspection ended. The browser persisted a keyboard-drawn trend line through reload and symbol changes. The disposable authenticated API retained the original alert and instrument after those changes. Chrome emulation also exercised pinch zoom, horizontal panning, watchlist scrolling, and rotation with a drawing active. The plot received focus after opening a drawing tool. A physical phone was unavailable, so the hardware checks remain open.

In both themes, Chrome verified the keyboard focus indicator and focus return for Quick Search, Keyboard Shortcuts, mobile navigation, and chart drawers. The chart and open drawers passed the automated axe checks. The lowest measured chart text contrast was 5.29:1 and the lowest necessary control-boundary contrast was 3.72:1. The chart watchlist action met the 44 px touch-target check. The mobile layout was exercised with reduced motion enabled. Volume bars measure at least 3.80:1 against the chart surface. The Chrome and Orca keyboard walkthrough covered company search, watchlist sorting, candle inspection, drawing, and an alert saved through the authenticated local API. Orca announced the sort direction, candle OHLCV, drawing steps, and saved alert. The run used an isolated display and reviewed Orca’s speech transcript.

Chrome fed both versions 201 candles and 24 updates at 250 ms intervals. The redesign updates the latest bar incrementally.

| Build | Version | Main-thread time | Script time | Layouts |
| --- | --- | ---: | ---: | ---: |
| Development | Before | 376 ms | 239 ms | 0 |
| Development | Redesign | 1,115 ms | 944 ms | 23 |
| Production | Before | 261 ms | 102 ms | 0 |
| Production | Redesign | 310 ms | 141 ms | 25 |

These are individual local runs over about six seconds. The archived production build required temporary fixes to the unrelated News import and unused Invest chart dependencies. The redesigned production chart added 49 ms of main-thread work over six seconds in the final run and performed more layouts. An earlier production run measured 304 ms before and 290 ms after, illustrating run-to-run variance. Chrome observed stable candle and viewport positions while receiving ticks, opening the watchlist, and resizing.

The frontend build, Storybook build, and 177 frontend tests passed. The five pilot states were reviewed together in Chrome captures. The project owner requested a review before release approval.

### Physical-phone verification and pilot sign-off

On a phone that can reach the preview, open Chart in portrait and pinch to change the candle range, then pan away from the live edge. Open the watchlist, scroll to a lower row, and open its alert form. Open the drawing sheet and rotate with the sheet open. Then choose Trend line, place the first point, rotate again, and confirm the plot can accept the second point. Record the phone, browser, and outcome of each action beside the separate emulation results above.

Review the five captured states together: market open, reconnect, keyboard drawing, mobile watchlist, and replay. The local preview and capture sheet are ready for review. Physical-phone verification and owner approval are pending.

## 6. Design inputs

The [UI UX Pro Max skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/tree/b37ebc7/.claude/skills/ui-ux-pro-max) was run with the stock-trading dashboard design-system query and separate candlestick, keyboard focus, and React searches. Its compact app-shell structure and semantic data guidance informed this brief. The generated navy, green, and Fira defaults are close to the current product, so the warm palette and type pairing above are original proposals for StockPulse Pro.

The second agent independently reviewed chart lifecycle, feed semantics, replay guards, persistence, and keyboard paths. Its findings informed the regression and physical-device checks. The [existing UX recommendations](CHART_UX_DESIGN_RECOMMENDATIONS.md) retain the chart feature history.
