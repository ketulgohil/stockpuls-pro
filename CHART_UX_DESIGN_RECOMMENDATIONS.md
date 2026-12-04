# Chart User Experience Design Recommendations

## Purpose

This document captures design ideas inspired by TradingView's chart workflow and recommendations specific to StockPulse Pro.

The goal is to create a chart that feels familiar to experienced traders while remaining simpler, faster, and more useful for Indian market analysis.

The design should support four common actions:

1. Find a symbol quickly.
2. Read the current market structure accurately.
3. Mark a trade idea with indicators, drawings, and levels.
4. Monitor the idea and act through alerts or paper trading.

## Design Principles

### 1. Chart first

The chart canvas should receive most of the available space. Controls should be compact, grouped by task, and hidden when they are not needed.

### 2. Progressive disclosure

Show the essential controls first. Put advanced options inside searchable menus, settings panels, and context menus so the interface does not become a wall of buttons.

### 3. Every visual action should have a state

Users should always know whether a tool is active, whether data is live, whether an alert is saved, and whether a drawing has been persisted.

### 4. Preserve trader context

Changing a symbol or interval should not unexpectedly remove drawings, reset the visible range, or lose the user's selected indicators.

### 5. Indian market clarity

The platform should make NSE/BSE exchange, IST time, market session, circuit limits, gaps, and delayed or live data status clear.

## Current Design Observations

This review applies to the React chart at `/chart` in `frontend/`. The older static chart has a separate implementation.

The React chart already has a grouped toolbar, symbol search, live candles, a crosshair legend with visible indicator values, two-point trend lines, saved drawings and layouts, chart-linked alerts, a sortable watchlist, comparison panes, and replay.

The remaining UX gaps include direct selection and editing of drawings on the canvas, a responsive drawing sheet, clearer price-scale controls, and end-to-end keyboard testing. Use the [chart implementation checklist](CHART_TRADINGVIEW_PLAN.md) to track open delivery work.

## Recommended Chart Shell

```text
┌───────────────────────────────────────────────────────────────────────────┐
│ Symbol search  Exchange  Live status  Interval  Chart type  Indicators    │
│                                                   Alert  Layout  Settings  │
├───────┬───────────────────────────────────────────────────────────┬───────┤
│       │ Symbol · interval · OHLCV crosshair legend                │       │
│ Draw  │                                                           │Watch  │
│ tools │                         Price chart                       │list   │
│       │                                                           │       │
│       │                                                           │Details│
│       │                                                           │News   │
├───────┴───────────────────────────────────────────────────────────┴───────┤
│ Volume                                                                  │
│ RSI / MACD / selected indicator panes                                    │
├───────────────────────────────────────────────────────────────────────────┤
│ Replay  Scroll  Zoom  Auto scale  Market session  Data timestamp        │
└───────────────────────────────────────────────────────────────────────────┘
```

### Desktop behavior

- Keep the watchlist and context panel collapsible.
- Keep drawing tools in a narrow vertical rail.
- Keep the top toolbar one row where possible.
- Put indicator panes below price, with draggable separators.
- Keep the bottom navigation/status bar visible but quiet.

### Mobile behavior

- Convert the watchlist to a slide-in drawer.
- Convert the drawing rail to a bottom sheet.
- Keep symbol, price, interval, and fullscreen controls pinned at the top.
- Make the crosshair available through long press.
- Use horizontal scrolling for intervals and indicator chips.
- Make bottom indicator panes vertically scrollable.

## TradingView-Inspired Design Points to Implement

### 1. Top toolbar with task groups

TradingView's chart workflow groups symbol search, resolutions, indicators, layouts, and chart tools in the top toolbar. StockPulse Pro should use the same mental model.

Recommended order:

1. Symbol search
2. Exchange and session label
3. Interval selector
4. Chart type
5. Indicators
6. Compare
7. Alert
8. Replay
9. Layouts
10. Settings
11. Fullscreen

Design details:

- Use icon plus text for the most important actions.
- Use icon-only buttons only for familiar actions such as fullscreen, settings, and undo.
- Keep the active interval visible even when the interval menu is closed.
- Show a small dot or badge for unsaved workspace changes.
- Use separators between symbol controls, analysis controls, and workspace controls.

### 2. Searchable symbol picker

The React symbol picker supports company-name results, exchange labels, recent symbols, and keyboard navigation. Use the following list to guide further improvements.

Include:

- Symbol and company name
- Exchange: NSE, BSE, NFO, MCX where supported
- Instrument type
- Recent symbols
- Watchlist membership
- Live or delayed status
- Keyboard navigation
- Clear empty state and no-match state

Useful shortcuts:

- `/` or `Ctrl/Cmd + K`: open search
- Enter: load selected symbol
- Escape: close search
- Arrow keys: move through results

Avoid loading a symbol until the user selects a valid search result or explicitly confirms a valid ticker.

### 3. Crosshair data legend

The chart should show a compact legend at the top left of the canvas:

```text
RELIANCE · 5m
O 1,320.00  H 1,326.00  L 1,318.00  C 1,325.50  +5.50 (+0.42%)
VOL 151K  EMA20 1,319.20  VWAP 1,321.45
```

When the crosshair moves:

- Show the selected candle's time in IST.
- Show OHLC, change, percentage, and volume.
- Show values for visible indicators.
- Keep the legend stable while values change to prevent layout jumps.
- Show `Live` values only when the crosshair is on the last candle.

This is one of the highest value improvements because it turns the chart from a picture into an analysis instrument.

### 4. Proper price scale controls

Add controls directly on or beside the price scale:

- Auto scale
- Reset scale
- Log scale
- Percent scale
- Indexed to 100 for comparison
- Move scale left/right if the layout supports it
- Lock scale

Default to auto scale. Make manual scale changes explicit and reversible.

### 5. Clear chart type menu

Start with a focused set:

- Candles
- Bars
- Line
- Area
- Heikin Ashi

Each chart type should have a short tooltip explaining when it is useful. More advanced price-based types can be added later if the data model supports them.

### 6. Indicator picker with search and templates

Use a searchable modal or popover instead of permanently exposing indicators in the header.

Categories:

- Trend: SMA, EMA, Supertrend, Ichimoku
- Momentum: RSI, MACD, Stochastic, MFI
- Volatility: Bollinger Bands, ATR, Keltner Channels
- Volume: Volume, VWAP, OBV, volume average
- StockPulse: ORB, Camarilla pivots, signal levels, risk levels

Each indicator should expose:

- Period and source inputs
- Color and line style
- Visibility toggle
- Pane or overlay placement
- Remove action
- Reset to defaults

Add templates:

- Minimal
- Trend follower
- Intraday ORB
- Swing trading
- Risk management

### 7. Strong indicator legend interactions

Every visible indicator should appear in a chart legend with:

- Name and current value
- Color swatch
- Visibility toggle
- Settings button
- Remove button

Clicking an indicator line should select it. Double-clicking the legend item should open settings. This gives users direct control without forcing them into a large settings page.

### 8. Real drawing toolbar

The current horizontal drawing strip should become a compact tool rail.

Recommended first set:

- Cursor
- Crosshair
- Horizontal line
- Trend line
- Ray
- Parallel channel
- Rectangle
- Fibonacci retracement
- Text note
- Measure
- Price alert
- Delete selected
- Lock all
- Hide all

Use grouped flyout menus for advanced tools. Do not display twenty separate buttons at once.

Every drawing should support:

- Selection handles
- Move
- Edit style
- Duplicate
- Lock
- Hide
- Delete
- Undo and redo

The current trend tool should be corrected before adding more tools. A two-point trend line needs both time and price coordinates; drawing a second horizontal price line is confusing.

### 9. Context menu on the chart

Right-click or long press should open a context menu with actions relevant to the selected point:

- Add price alert at this level
- Add horizontal line
- Add vertical line at this time
- Copy price
- Copy timestamp
- Add note
- Add to watchlist
- Open symbol details
- Reset chart view

The menu should be positioned so it does not cover the selected candle.

### 10. Better watchlist rows

The watchlist should behave like a compact market monitor, not just a list of links.

Each row should show:

- Symbol
- Short company name
- Last price
- Absolute change
- Percentage change
- Session state
- Optional volume or alert badge

Interactions:

- Single click selects the symbol.
- Double click opens the chart and focuses the price area.
- Right-click opens row actions.
- Dragging reorders the list.
- Header click sorts by a selected column.
- A small alert icon shows whether the symbol has active alerts.

Add watchlist groups such as `Portfolio`, `Intraday`, `Swing`, and custom groups.

### 11. Make live state honest

Show market session and quote freshness separately. The React chart labels the exchange as open, awaiting a session, closed, or schedule unavailable. Quote labels distinguish live streaming, polling, stale snapshots, old trades, and historical replay.

During an open session, a quote received more than 20 seconds ago is stale. A recently received quote whose last trade is more than two minutes old shows **No recent trade**. Outside an open session, a recently received quote shows **Last known price**. The status bar shows the last trade and quote receipt times separately in IST.

### 12. Visible session context

For Indian markets, show:

- `NSE · Regular session`
- `09:15–15:30 IST`
- Pre-open, open, closing, or closed state
- Gap from previous close
- Whether the current candle is partial
- Market holiday or weekend state

Add a session shading option for pre-open, regular, and post-market periods where data exists.

### 13. Chart-linked alerts

The alert action should be a complete workflow:

1. User clicks Alert or right-clicks the chart.
2. A modal opens with symbol, price, interval, condition, trigger frequency, expiry, and delivery options.
3. The user saves the alert.
4. The chart displays a confirmed alert marker and price line.
5. The watchlist shows an alert badge.
6. Triggered alerts show their status and timestamp.

Conditions to support:

- Crosses above
- Crosses below
- Enters range
- Exits range
- Indicator crosses threshold
- Moving-average crossover
- ORB breakout

Do not show a chart line as an active alert until the server confirms that the alert exists.

### 14. Layouts and autosave

TradingView treats a layout as a saved workspace containing symbol, interval, chart type, indicators, drawings, colors, and settings. StockPulse Pro should adopt this concept.

Start with browser-local layouts:

- `Intraday ORB`
- `Swing Analysis`
- `Portfolio Review`
- `Minimal Price`

Include:

- Save
- Save as
- Rename
- Duplicate
- Delete
- Reset to default
- Autosave toggle
- Unsaved-changes indicator

Add server-side persistence only after authentication and user ownership are in place.

### 15. Quick search and command palette

Add a searchable command palette for advanced users.

Commands may include:

- Open symbol
- Change interval
- Add indicator
- Remove indicator
- Add drawing
- Toggle volume
- Toggle grid
- Toggle strategy overlays
- Save layout
- Reset chart
- Toggle fullscreen
- Open alerts

Use `Ctrl/Cmd + K` or `/` and show keyboard shortcuts in the empty state.

### 16. Replay mode

Bar Replay is valuable for testing ORB and intraday strategies. It should be a separate mode with a clear status banner.

Controls:

- Select historical start point
- Play
- Pause
- Step one candle
- Speed control
- Jump to timestamp
- Return to live

During replay:

- Stop the live candle update for the active chart.
- Keep the user informed that current prices are historical.
- Prevent new real-time alerts from being mistaken for replay events.
- Allow drawings and indicators to remain active.

### 17. Trade and risk visualization

StockPulse Pro can differentiate itself by making risk visible.

Add optional chart overlays for:

- Entry price
- Stop loss
- Target
- Position size
- Risk amount
- Reward amount
- Risk/reward ratio
- Break-even level
- Trailing stop

A linked paper measurement uses the open position’s average entry, side, and quantity. Target and stop are chart inputs. The overlay shows simulated amounts before fees and slippage, updates when the position changes, and is hidden during replay or after the linked position closes. The saved measurement remains in the Drawings list.

### 18. News and fundamentals without leaving the chart

Add optional event markers along the time axis for:

- Earnings
- Dividends
- Splits
- Corporate announcements
- Block deals
- Major news
- FII/DII activity where date-aligned data exists

Click a marker to open its event details on the chart, or select the event from the keyboard-accessible Events list. The current markers use dated instrument news and corporate filings. Standalone block-deal and FII/DII feeds are outside this implementation.

### 19. Accessibility and keyboard quality

Trading tools are often used for long sessions, so keyboard and focus behavior matter.

- Every icon has a tooltip and accessible label.
- Active drawing tools use `aria-pressed="true"`.
- Focus is visible against the dark theme.
- Escape cancels the active drawing.
- Delete removes the selected drawing after a clear selection state.
- Tab order follows the visual workflow.
- Do not rely on color alone for positive, negative, live, or alert states.
- Provide a high-contrast mode.
- Use a minimum 44px touch target on mobile.

### 20. Performance and trust details

- Update the active candle instead of rebuilding all series on every tick.
- Keep only the visible or required history in memory.
- Debounce symbol search and interval changes.
- Cancel stale requests when the user changes symbols quickly.
- Avoid creating duplicate WebSocket subscriptions.
- Show a clear loading state without hiding the last valid chart unnecessarily.
- Show stale data instead of silently displaying old values as current.
- Preserve the visible range after a live update unless the user is at the right edge.
- Use a lightweight render path for watchlist updates.

## Visual Design Recommendations

### Color system

Keep the dark foundation, but reduce the number of competing accent colors.

Suggested semantic colors:

- Blue: interactive controls and selected state
- Green: positive change, target, confirmed live data
- Red: negative change, stop loss, error
- Amber: alerts, warnings, partial or stale state
- Purple: user drawings or custom annotations
- Gray: inactive controls and secondary labels

Use lower-opacity fills for overlays so candles remain readable.

### Typography

- Use a compact sans-serif for interface labels.
- Use a monospaced face only for prices, percentages, timestamps, and numeric values.
- Keep numeric columns right aligned.
- Use tabular numerals so values do not jump horizontally.
- Avoid using all caps for every chart control; reserve it for short status labels.

### Spacing

- Use 8px spacing inside controls.
- Use 12px between control groups.
- Use 16px between chart shell sections.
- Avoid large card padding around the chart canvas.
- Preserve at least 8px around the price scale and time scale.

### Motion

Use motion to communicate state, not decoration:

- Brief flash when price changes.
- Subtle slide when a panel opens.
- Short confirmation when an alert or drawing saves.
- No continuous animation except the live status indicator.
- Respect `prefers-reduced-motion`.

## StockPulse-Specific Ideas

These features would give the platform a distinct identity instead of becoming a TradingView clone.

### Intraday setup card

A collapsible card beside the chart can summarize:

- ORB high and low
- Current price versus ORB range
- Breakout status
- Stop loss
- Target
- Risk/reward ratio
- Signal confidence
- Data freshness

The card should be a compact decision aid and should never cover the candles by default.

### Indian session navigator

Add quick navigation buttons for:

- Pre-open
- First 15 minutes
- Morning session
- Lunch session
- Last hour
- Full day

This is especially useful for intraday users analyzing ORB, VWAP, and volume behavior.

### Strategy overlay presets

Allow users to turn on a complete setup with one click:

- ORB: candles, volume, VWAP, ORB high/low, target, stop
- Trend: EMA 20/50/200, volume, pivots
- Momentum: RSI, MACD, volume
- Risk: entry, stop, target, position sizing

### Replay journal

When replay ends, let the user save:

- Symbol and interval
- Replay date
- Screenshot or chart state
- Setup notes
- Trade direction
- Entry, stop, and target
- Result

This can become a practical learning and strategy review feature.

## Recommended Priority

### Immediate

- [ ] Verify rotation on a physical device.

### Next

- [ ] Adapt the drawing controls for touch with a bottom sheet and verify chart gestures on a physical device.
- [ ] Complete browser and authenticated Telegram alert delivery.

### Later

- [ ] Add authenticated server-side workspace persistence.

## Acceptance Checklist

- [ ] Verify keyboard access across the remaining chart workflows.
- [ ] Verify price direction, quote and alert states remain distinguishable without color.
- [ ] Verify that drawings, alerts, and layouts give clear save feedback, including when a save fails.
- [ ] Verify that ORB and risk tools are discoverable without crowding standard chart controls.

## Reference Material

- [TradingView Supercharts toolbar overview](https://www.tradingview.com/charting-library-docs/latest/ui_elements/Toolbars/)
- [Getting started with Supercharts](https://www.tradingview.com/support/solutions/43000746464-getting-started-with-supercharts/)
- [TradingView chart settings](https://www.tradingview.com/support/solutions/43000547759-how-to-use-chart-settings/)
- [TradingView autoscale](https://www.tradingview.com/support/solutions/43000762826-how-to-enable-autoscale/)
- [TradingView alert configuration](https://www.tradingview.com/support/solutions/43000763312-learn-how-to-configure-alerts/)
- [TradingView layouts](https://www.tradingview.com/support/solutions/43000746975-tradingview-layouts-a-quick-guide/)
- [TradingView quick search](https://www.tradingview.com/support/solutions/43000659671-quick-search-on-tradingview-find-anything-super-fast/)

## Final Recommendation

Finish the keyboard and touch workflows, then verify quote reconnection and alert delivery before expanding the tool catalog. Keep exchange session and quote freshness visible throughout those workflows.
