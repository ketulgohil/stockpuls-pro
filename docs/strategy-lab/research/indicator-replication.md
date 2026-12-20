# AGP123R replication decision

**2026-12-20 · Blocked.** Keep paper execution disabled. The current formula is publicly inspectable. The July version, creator’s trade rules and exact market data remain unverified.

## Source and permissions

The [reel](https://www.instagram.com/reel/DbN2nBrKd9H/) search result (~00:12), settings title (~00:22) and panel match AGProLabs’ [1-2-3 Reversal Map, publication W9OHw6fk](https://www.tradingview.com/script/W9OHw6fk-1-2-3-Reversal-Map-AGPro-Series/). Its public **Source code** tab identifies `AGP123R`, v2.1 (lines 1–22). Line references below use that August 10 revision. The [July 25 reel](../INDICATOR_RESEARCH.md#ag-pro-1-2-3-reversal-map-agp123r) shows Break Proof, consistent with June’s v2.0. August’s release notes explicitly change close confirmation. Obtain the July revision or author confirmation before claiming equivalence.

No alternate license was apparent in v2.1. [TradingView’s publishing documentation](https://www.tradingview.com/pine-script-docs/writing/publishing/) specifies [MPL 2.0](https://www.mozilla.org/en-US/MPL/2.0/) by default. Check the pinned revision’s notices and distribution obligations before porting. [TradingView republication rules](https://www.tradingview.com/support/solutions/43000590599/) additionally require credit, substantial improvements and generally open publication. No separate author permission or market-data rights established.

## What the evidence supports

| Check | Evidence | Decision |
|---|---|---|
| Market and timeframe | Private macOS frames `overview/0012–0013` (~00:22–25) show `BTCUSD`, Bitcoin / U.S. Dollar, Bitstamp alongside “Gold indicator”. `0006` shows interval shortcuts; the active interval is unclear. | **Blocked.** `BITSTAMP:BTCUSD` is the displayed candidate. Confirm intended instrument, venue, session and interval. No gold contract identified. |
| Inputs | [Eight reviewed edits/values](../INDICATOR_RESEARCH.md#settings-observed-on-screen); `edit2/010` also shows break buffer 0.05 ATR and pocket width 0.30 ATR. Projection is partly clipped. | **Partial.** v2.1 lines 57–65 default to those two values, projection 55 bars, retest window 40 bars, invalidation buffer 0.15 ATR, volume scoring on, volume average 20, Break Edge target 1 ATR and window 40 bars. Remaining reel settings and saved state unconfirmed. |
| Entry and exit | `overview/0016–0017` (~00:30–33): bearish armed, break waiting, retest inactive. Private CPU `small-run` transcript is garbled through the demonstration. Caption defers the target to comments. | **Blocked.** Human-check audio for break vs held-retest entry, timing, permitted sides, stop, target and trade expiry. No confirmed fill or exit rule. |

### Current formula checks for replay

- **Pivots** (89, 261–268): ATR and confirmed high/low pivots. With two right bars, record the pivot at `t` and first act on its confirmation at `t+2` close or later. Verify ties, ATR warm-up, swing replacement and score against reference bars.
- **Break** (406–428): age beyond the limit from P3 or a wick through buffered P1 disqualifies the setup first. A bullish close must exceed P2 plus the ATR buffer; bearish closes must fall below P2 minus it.
- **Retest** (440–473): through the inclusive window, a close through buffered P3 invalidates first. Bullish: low reaches or crosses the pocket top and close finishes above P2; bearish: high reaches or crosses the bottom and close finishes below P2. The break bar itself can qualify. Projection length does not govern eligibility.
- **Break Edge** (527–550): tracks directional travel from the break close using frozen ATR and invalidation. A target touch takes precedence over loss or timeout on the same bar. This statistic supplies neither the creator’s target nor a trade win rate.

## Market coverage — static repository review

**Historical and current: blocked for both candidates.** `core/upstox/client.py:49–100,118–135,231–268` routes dated and intraday candles through the instrument resolver. Unknown bare symbols fall back to NSE equity keys; quotes skip malformed equity identifiers. No Bitstamp BTC/USD mapping or feed was found. `api/gold.py:8–20` delegates to `core/gold_silver.py:3–15,28–30`, which reports spot gold unavailable despite the `GC=F` label and returns no ETFs. Neither path demonstrates matching gold candles.

No production or database queries; no dated bars verified. Once the market and interval are confirmed, obtain authorized historical and recent closed OHLCV bars with venue, timezone, timestamps and cost. Compare signal times against the pinned chart revision, resolve discrepancies, then require [version-specific review and approval](../ARCHITECTURE.md#processing-boundaries). Label any independent approximation separately.
