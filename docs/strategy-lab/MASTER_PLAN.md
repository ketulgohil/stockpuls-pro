# StockPulse Pro — Strategy Lab v1

**Status: proposed, Phase 0 in progress.** Start with the [implementation tracker](IMPLEMENTATION_TRACKER.md). See also [architecture](ARCHITECTURE.md) and [indicator research](INDICATOR_RESEARCH.md).

## Goal

Follow one or two Instagram creators daily, turn their stock calls and indicator tutorials into reviewable trading rules, and measure performance after costs in isolated paper portfolios. Start with [@tradingtalkss](https://www.instagram.com/tradingtalkss/) and [reel DbN2nBrKd9H](https://www.instagram.com/reel/DbN2nBrKd9H/).

Support macOS and headless Linux with CPU-only processing as the baseline. Target ₹0 in additional monthly software subscriptions. Hardware, electricity, storage, hosting and market data may cost extra. Real-money execution is out of scope.

## User workflow

1. **Creators and inbox:** Add a profile, market preferences, language and check schedule. Show the last successful check, failures and new reels. Offer a permitted URL import or local upload when automated access is unavailable.
2. **Reel analyzer:** Review the caption, timestamped Hindi, Hinglish or English transcript and selected frames. Show before/after indicator values, uncertain fields and conflicting evidence. Classify commentary, education and promotions separately from actionable calls.
3. **Stock calls:** Review instrument, direction, entry trigger, stop, targets and expiry. Link later changes or cancellations to the original call without rewriting its history. Record calls that expire without an entry.
4. **Indicator library and strategy builder:** Verify the formula, chart settings and signal timing. Support combinations of conditions, timeframes, session restrictions, position sizing and fixed, trailing, volatility-based or timed exits. Save each change as a new version.
5. **Backtesting:** Compare chart signals with reference examples. Test historical and out-of-sample periods with costs before approving a version. Keep exact replications, approximations and user modifications separately labelled.
6. **Paper portfolios:** After approval, monitor market data, simulate entries and exits, and record each decision. A recurring indicator can continue generating signals without a new reel. A direct call applies only within its stated validity.
7. **Overview, performance and logs:** Trace every trade to a source and rule version. Compare creators and strategies over matching periods. Keep historical simulations and forward paper results separate.

## Proposed simulation defaults

| Setting | Default |
|---|---|
| Capital | ₹1,00,000 per independent portfolio |
| Risk budget | 1% of equity per trade; cap exposure at 20% per position |
| Portfolio limits | Five open positions, no leverage; pause new entries at 3% daily loss |
| Execution | Disabled until reviewed and explicitly enabled; include fees and slippage |
| Evaluation | At least 90 trading days; show sample size and flag sparse results |

Confirm the instrument, currency, lot size, trading session and available data before applying these defaults. Never substitute an ETF, futures contract or crypto pair for another market without a separate test definition.

## Daily report

Start with an in-app report after the configured market close. Include profile checks and failures, reels processed, pending reviews, signals, skipped orders and reasons, fills, open risk, realized and unrealized P&L, costs and cumulative return. Distinguish a missed check from a day with no new posts.

Compare direct calls, reproduced indicators and modified strategies separately. Include trade count, win rate, average win/loss, expectancy, profit factor, drawdown, losing streaks, Sharpe ratio where meaningful and an appropriate benchmark. Add CSV export, Telegram or email after ledger reconciliation is reliable.

## Delivery sequence

| Release | Phases | Outcome |
|---|---|---|
| Feasibility | 0 | Repeatable sample processing on both operating systems and a documented access decision |
| Reviewable imports | 1–2 | Submit a reel, inspect evidence and save a candidate |
| Paper trading | 3–6 | Connect eligible profiles, validate indicators, backtest and run isolated simulations |
| Unattended operation | 7–8 | Daily reporting, monitoring, recovery and deployment checks |

The initial estimate is **31–47 development days**, excluding external approval delays. Revisit after Phase 0. If profile discovery is unavailable, continue with manual imports and report the limitation. No automatic trading from incomplete evidence.
