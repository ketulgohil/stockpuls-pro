# StockPulse Pro: continuously monitored paper trading

**Status: proposed experiment.** No orders or services are enabled by this document. The first question is whether a fixed intraday strategy produces positive returns after realistic costs while observing its risk limits. The second is whether the system can operate unattended and explain every decision.

## 1. Scope and daily operation

Proposed defaults based on the existing Upstox integration: ₹10,00,000 virtual capital in a new account, current NIFTY 50 constituents on NSE, cash equities, long only, no leverage, no planned overnight holdings. A BUY opens a position; a SELL reduces or closes shares already held. Keep manual paper trades and prior history separate. Take the constituent list and instrument identifiers from a dated, validated source each session.

Use the exchange calendar in Asia/Kolkata. Example for a normal session:

| IST | Action |
|---|---|
| 08:55 | Check credentials, calendar, instrument mapping, data permissions, clock, database, alerts and previous positions. Load at least 200 completed five-minute bars per symbol for warm-up. |
| 09:15–15:30 | Consume live market events throughout the session. Revalue holdings and check protective exits on every valid quote. Independently check feed health and time limits every second. |
| 09:30–14:55 inclusive | At each completed five-minute bar evaluate every eligible symbol once. Continue looking for afternoon opportunities even if the morning produced no trades. |
| 15:00 onward | No entries. Continue to monitor and exit positions. |
| 15:15 | Cancel pending entries and request closure of remaining positions. Verify fills until close. |
| After close | Reconcile cash, fills, costs and holdings; flag unresolved positions; send the daily report, including zero-trade days. |

Adjust for special sessions only with a validated schedule; otherwise disable entries. A closed browser must have no effect. If data is unavailable, show the gap and alert immediately for affected holdings. Never invent a closing price. An unresolved position blocks the next session's entries until reconciled.

## 2. What earns a BUY?

Use ten widely used indicators available in `core/indicators.py`. These are a practical selection, with no claim of a measured popularity ranking. Several describe similar price movements, so test them in groups and compare with a simpler strategy. All thresholds are hypotheses to freeze before evaluation.

| # | Indicator | Five-minute rule |
|---|---|---|
| 1 | EMA 9/21 | Fast average above slow average. |
| 2 | SMA 50 | Close above the 50-bar mean. |
| 3 | Session VWAP | Close above volume-weighted average price since today's open. |
| 4 | ADX 14 | Trend strength at least 20. |
| 5 | RSI 14 | Between 50 and 70 inclusive. |
| 6 | MACD 12/26/9 | Histogram positive and higher than the previous bar. |
| 7 | Stochastic 14/3 | %K above %D and below 80. |
| 8 | On-balance volume | OBV higher than five completed bars ago. |
| 9 | Bollinger Bands 20/2 | Close at or below the upper band to avoid chasing an extended move. |
| 10 | ATR 14 | Positive and finite; sets stop distance and share count. |

**Entry trigger:** the latest completed close exceeds the highest high of the previous three completed bars from this session. Require rows 1–4, at least two of 5–7, and all of 8–10. Reject missing inputs. Use history across sessions for rolling indicators; reset session VWAP at the open. Verify smoothing and warm-up against independent fixtures. No intrabar entry or fill at the signal bar's close.

Require a fresh two-sided quote, spread ≤0.10% of midpoint and sufficient funds. Cap quantity at 1% of the previous completed bar's traded shares. If several qualify together, rank by narrowest spread, then highest ADX, then instrument ID. Log every rejection, including those caused by portfolio limits. Never force a daily trade.

## 3. Sizing, SELL rules and simulated execution

- Risk budget per trade: 0.25% of start-of-day equity. Stop distance `D = 1.5 × ATR` at signal time, rounded up to a valid tick. Choose the largest integer quantity for which `quantity × D + estimated round-trip costs and slippage ≤ budget`, subject to cash, liquidity and 15% of equity per position. Recheck before filling; skip if fewer than one share fits.
- At most four open or reserved positions, two per sector, one entry per symbol per day and eight entries per day. Reserve cash atomically. Never average down.
- From the actual fill, set stop at `entry − D` and target at `entry + 2D`. On each fresh bid, trigger a sale if bid ≤ stop or ≥ target. On a completed bar, also exit if close falls below session VWAP or EMA 9 falls below EMA 21. Time exit at 15:15. Record all triggers and issue only one exit for the outstanding quantity.
- If realized plus marked unrealized daily P&L after costs reaches −1% of opening equity, cancel entries, flatten and lock entries for the day. Pause the experiment at 5% drawdown from peak equity pending review. These are triggers; gaps and outages can produce larger losses.
- Provide separate controls for **pause entries** (exits continue) and **flatten and lock**. Persist both through restarts. Record operator and reason.

**Fill model:** use the first eligible quote after decision time plus a recorded latency allowance (start at 500 ms). Buy at ask plus adverse slippage; sell at bid less adverse slippage. Start with 5 basis points per side beyond spread, round adversely to tick size and stress-test at double slippage. Limit fills to displayed available quantity per distinct update; cancel unfilled entry balance after 10 seconds, protect partial positions immediately and keep exit remainders pending with alerts. A gap through a stop fills at the next executable price. Treat missing depth as unavailable for this experiment. Verify data coverage before starting.

Version the applicable brokerage, STT, exchange charges, GST, SEBI fees and stamp duty by date and side. Validate against sample contract notes. Report gross and net results separately. For historical bars without quotes, document approximations, enter no earlier than the next bar, assume stop first if both levels are touched and report these results separately from forward testing.

**Illustration only:** with ATR ₹4, a simulated fill of 150 shares at ₹1,000 has a ₹994 stop and ₹1,012 target. A stop gap with a sell fill at ₹992 gives a ₹1,200 gross loss, plus fees. The journal must show the actual simulated fill and the original ₹994 trigger separately.

## 4. Architecture and reliability

### Findings in the current project

- `main.py` starts a market task conditionally. `core/upstox/stream.py` waits 1.5 seconds between polling cycles, stamps samples with local time, sums supplied volume, and retains up to 100 five-minute bars. Samples can miss price moves. Verify whether volume is cumulative before adding it.
- `api/paper_trading.py` exposes `scan-now`. Both it and `api/upstox_trading.py` call `update_mtm` from portfolio reads. The existing `core/intraday/paper_trading.py` saves cash and positions to JSON, omitting auto-trade settings. These paths need separation from the unattended experiment.
- Reuse the existing indicator, intraday replay, journal, analytics and React paper trading work after parity tests. Inspect `core/paper_trading_repo.py` and migration coverage before adding tables.

### Proposed deployment

```text
Live data → dedicated market/paper worker → PostgreSQL ledger and latest state
                ↓                                  ↓
         health and alerts                 API → dashboard / exports
Independent watchdog → alert if worker heartbeat disappears
```

1. **One continuously running worker** on a host that stays awake during trading hours, supervised with automatic restart. Use a database lease with fencing to prevent duplicate writers. Separate it from web process restarts and browser connections. Make it the single owner of subscriptions for this universe; distribute quotes to the API. No separate message broker needed initially.
2. **Market data:** prefer a broker streaming feed after confirming permissions, subscription capacity, depth, timestamps and renewal requirements. Use polling for reconciliation. On stream failure pause new entries, use only validated fresh backup observations for exits and label degraded periods. A sampled feed cannot guarantee detection of every crossing.
3. **Correct bars:** preserve exchange event time, last trade time and local receipt time separately. Deduplicate and order events, convert cumulative volume to increments when applicable, reset daily, bound memory and reconcile completed bars against provider history. Detect gaps, backfill indicators and never submit retrospective entries. Record corrections without rewriting original decisions.
4. **Fail safely:** initially block a symbol if its quote is over five seconds old; alert on feed silence, expired access, database errors, queue backlog or missing heartbeat. Distinguish an unchanged price from a dead connection. If state cannot be committed, halt simulated execution, alert and reconcile on recovery. Keep a record of exposure during interruptions.
5. **Durable ledger:** store account, strategy version, parameters, dated universe, signals, indicator snapshots, risk checks, orders, fills, fees, equity snapshots, control changes and health incidents. Commit fills, cash and positions together. Enforce unique decisions by account, version, instrument, bar and action; deduplicate fill events separately. Recover pending orders before resuming. Keep manual account resets away from the experiment.
6. **Read-only portfolio views:** remove execution side effects from experiment reads. Restrict controls to authorized users. Exclude real order submission from the worker and restrict broker access to market data wherever supported.

## 5. What the user sees

Extend `frontend/src/pages/PaperTrading.tsx` with a clearly labeled **PAPER** account and strategy version:

| View | Required information |
|---|---|
| Live status | Running, paused, degraded or closed; last heartbeat, quote age, symbols covered/expected, last completed scan, next scan and reason for any block. |
| Bought / sold today | IST time, symbol, BUY/SELL, quantity, fill price, value, fees, trigger, linked position and realized net P&L. Separate pending orders from fills. |
| Holdings | Entry, last fresh bid with age, stop, target, quantity, current risk, unrealized net P&L and time held. |
| Why this trade? | Trigger candle, ten indicator values and pass/fail results, sizing calculation, signal-to-fill delay, entry and exit reasons. Show near misses and skipped trades too. |
| Performance | Equity curve, drawdown, net P&L, win rate, average win/loss, expectancy per trade, profit factor, turnover, exposure, costs and benchmark returns. Filter by day, symbol, sector, time of day and strategy version. |

Send immediate notifications for fills, rejected exits, outages, risk locks and unresolved positions. Send an end-of-day summary with buys, sells, remaining holdings, costs, daily result, skipped signals and data gaps. Support CSV export with linked decision and fill IDs.

## 6. Build order and acceptance tests

| Stage | Deliverable | Pass condition |
|---|---|---|
| 1. Data and worker | Calendar, streaming ingestion, history, watchdog and durable state | Run five market sessions with browser closed. Verify morning, midday and afternoon coverage, compare bars and volume with source history, and test credential failure and recovery. |
| 2. Strategy and replay | Shared rules, sizing, cost model and simulated fills | Same input produces identical decisions. Test no look-ahead, simultaneous signals, gap stops, partial fills, fees, daily lock and holiday handling. |
| 3. Ledger and dashboard | Paper-only account, controls, journal, notifications and exports | Restart during an order, replay duplicate events, disconnect feed and start a second worker. No duplicate fills; cash and positions reconcile; alerts arrive; viewing the portfolio never changes it. |
| 4. Forward trial | Freeze rules and collect live paper evidence | Review weekly for operational issues. Keep losing days and outages. Any strategy change starts a separate version and fresh evaluation. |

## 7. When to consider real money

1. Replay at least 12 months across trending, ranging and volatile periods, using point-in-time constituents and corporate-action handling. Reserve the final 25% chronologically for untouched validation. Compare with an EMA/VWAP-only strategy under identical risk and cost rules, plus an exposure-aware NIFTY 50 reference. If the added filters do not improve outcomes, prefer the simpler candidate for a new trial.
2. Forward-test for **at least 60 trading sessions and 100 closed trades, whichever takes longer**. Extend for sparse signals or narrow market conditions. Review results by month, sector and market regime. Estimate a 95% confidence interval for average daily net P&L by resampling blocks of trading days; if it includes zero, collect more evidence.
3. Proposed review gates: positive net expectancy on untouched history and forward data, forward profit factor ≥1.2, drawdown below 5%, positive net result at double slippage and after removing the best day, ≥99.5% scheduled scan coverage, and no unresolved reconciliation or risk-control failures. Benchmark comparisons must justify the complexity. Passing these checks does not guarantee future profits.
4. **No automatic switch to live trading.** Require a separate decision, current broker and regulatory review, independent order and position reconciliation, tested emergency controls and a separate live execution component. If approved later, start with manual confirmation and small exposure while running the paper account alongside it to measure fill differences.
