# Expand stock selection for the ₹50,000 paper trial

The paper trial uses an opening-range breakout and a five-factor technical confluence score. The audit found five additional daily setup tags in `indian-day-trader`, all of which already have a StockPulse scanner implementation. The missing connection is from daily discovery to intraday confirmation, risk checks, and simulated fills.

This audit compares `indian-day-trader` commit `4f00344` with the StockPulse working tree based on `d8edb59`. It covers source code and documented workflows. It does not measure strategy performance.

## Strategy coverage

| Source capability | Current trial and proposed integration |
| --- | --- |
| Opening-range breakout (ORB) | Already runs in the trial. Compare the source scanner’s range-size, liquidity, and bar-quality checks on the same sessions. Rebuild the opening range from verified completed bars after startup or reconnect. |
| 20-session closing-price breakout | The daily scanner flags a close above the previous 20 closes. Add the stock to the dated watchlist and test a subsequent five-minute close above a recorded level. |
| Bull flag | The scanner flags a prior run above 10% followed by a five-close range under 5%. Record the consolidation high and test a confirmed break above it. |
| 20-day moving-average reclaim | The scanner flags a close that crosses back above its 20-day average. Record the reclaim level and test a fresh intraday confirmation. |
| RSI oversold and oversold bounce | The scanner flags RSI below 30 and separately flags an up close after a previously oversold session. Keep oversold as watch-only. Test the bounce with its own intraday confirmation level. |
| Technical and fundamental dashboard confluence | The source dashboard combines technical and fundamental scores at 55% and 45%. The current trial uses a different technical-only score. Compare the dashboard score in shadow mode and record missing or stale inputs. |
| Other chart indicators and candle patterns | The source contains indicator and pattern implementations and tests. Evaluate these as optional signal inputs until they have defined entry, exit, and replay rules. |

See the [source daily setup predicates](../../indian-day-trader/trader-scanner/scan.py#L364), [ORB evaluation](../../indian-day-trader/trader-scanner/scan.py#L572), [dashboard confluence](../../indian-day-trader/trader_core/dashboard/confluence.py#L149), [indicator tests](../../indian-day-trader/tests/test_indicators_math.py), [StockPulse scanner](../api/scanner.py#L103), and [running trial selection](../core/intraday/paper_trial.py#L171).

## Reuse the existing backend

- Use Entry Timer to evaluate opening-range or explicit-level entries on completed bars. Record the bar that triggered the decision. [Entry evaluator](../api/entry.py#L108)
- Attach news, disclosures, institutional activity, and analyst facts as context with their own timestamps and freshness checks. Evaluate their value separately from the technical setup. [News](../api/news.py) · [Institutional data](../api/institutional.py) · [Analyst data](../api/analyst.py)
- Reuse exit, budget, and risk calculations against the isolated trial ledger. Audit side effects before invoking functions that write shared records. [Exit](../api/exit.py) · [Budget](../api/budget.py) · [Risk](../api/risk.py)
- Extend Time Machine’s strategy replay beyond its ORB rule resolver before comparing new setups. Reuse the existing cost model and chronological walk-forward evaluation. [Source replay resolver](../../indian-day-trader/trader-timemachine/timemachine.py#L943) · [StockPulse Time Machine](../api/timemachine.py)

## Implementation sequence

1. **Connect daily discovery in shadow mode.** Run the existing daily evaluator once per NSE session on completed daily candles. Store the source candle date, symbol, setup tags, reference levels, and liquidity data. Make reruns idempotent. Use completed-session liquidity before market open and give missing or stale data an explicit reason.
2. **Confirm candidates intraday.** Add adapters for the 20-session breakout and moving-average reclaim first, then bull flag and oversold bounce. Each adapter should emit the strategy version, signal-bar time, entry level, proposed stop and target, and supporting evidence. Evaluate each completed bar once. Keep oversold-only candidates on the watchlist.
3. **Replay against the baseline.** Compare new rules with the current ORB and technical confluence on the same instruments, sessions, and ₹50,000 starting balance. Prevent future-bar leakage. Model fills at the next eligible quote and document how replay handles a bar that touches both stop and target. Report fills, skips, gross and estimated net P&L, and drawdown.
4. **Enable supervised paper trials by strategy.** Keep the current ₹7,500 position cap and five-entry daily limit. Deduplicate overlapping signals by symbol and session before filling. Record the proposed and approved quantity and why any candidate was rejected. Leave new rules in shadow mode until their replay and review are complete.
5. **Persist a review history.** Store candidate decisions, skipped reasons, entry and exit times, exit reasons, and costs by session. Add strategy and session filters to Auto Trade. Preserve the baseline and the existing pause behavior.

## Acceptance checks

- Fixtures cover all five daily tags, confirmed and rejected entries, overlapping signals, missing data, and replay without future candles.
- Restart and reconnect recover eligible candidates and the opening range without duplicate orders. Pausing stops new entries and preserves paper exit monitoring.
- Each candidate can be traced to a paper fill or a recorded skip. The review displays gross and after-cost results by strategy.
- Integration tests confirm authorization, the ₹50,000 starting balance, sizing limits, and the absence of broker submissions.

## Paper execution and replay conventions

The trial uses discovery records from the preceding NSE session. On restart or reconnect it fetches completed candles for gaps in the session tape, including the opening range. If a position misses the closing window, the trial reconciles it at its last observed mark with the exit reason `SESSION_EXIT_LAST_MARK`. That exit price is an estimate from the paper ledger.

Time Machine requests historical intraday candles in explicit date ranges and reports the available sessions per symbol. Full-period results and the chronological holdout each use a fresh starting balance. Replay shares the ORB and confluence rule evaluators with the trial. It estimates VWAP from completed bars, fills at the next available bar open, and resolves bars touching both stop and target as stop first. A stop gapped through at the open fills at that opening price before slippage.

## Telegram notifications

Open **Paper Trading → Auto Trade → Notifications**. Save the bot token and chat ID, start the bot in Telegram or add it to the destination chat, and send a test. Enable paper alerts once the test arrives. The destination is shared with Sentinel. Saving a different destination pauses paper alerts until they are enabled again.

Delivery runs independently of the scanner. It sends recorded paper fills and exits after the time alerts are enabled, including new exits for already-open positions. Successful deliveries are recorded on disk so ordinary retries and restarts skip confirmed messages. An interrupted request may be retried if Telegram's confirmation was lost.
