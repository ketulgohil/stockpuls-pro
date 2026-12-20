# Strategy Lab indicator research

[Master plan](MASTER_PLAN.md) · [Architecture](ARCHITECTURE.md) · [Tracker](IMPLEMENTATION_TRACKER.md)

## AG Pro 1-2-3 Reversal Map (`AGP123R`)

**Status: tutorial, incomplete evidence, paper trading disabled.**

- Source: [@tradingtalkss — reel DbN2nBrKd9H](https://www.instagram.com/reel/DbN2nBrKd9H/), Saniya Inamdar, July 25, 2026.
- Manual macOS observation: a public video was retrievable without signing in during the test. MP4, 13,493,539 bytes, 720 × 1280, 30 fps, 54.4 seconds. This does not establish ongoing access or permission for scheduled collection.
- The overlay says “Gold indicator”. The visible chart identifies Bitstamp BTC/USD around 00:22–25. The intended asset, venue and timeframe remain unresolved.
- The caption asks viewers to comment “Target” for the target level. The [local transcription](research/audio-transcription.md) needs human review; no target was verified.

### Settings observed on screen

Compare approximately 00:16–00:17 with 00:22–00:24. The last visible edit to maximum retracement occurs immediately before the settings panel closes. Values are visual observations, not verified script defaults or proof of the saved configuration.

| Input | Initially visible | Last visible |
|---|---:|---:|
| Pivot Left Bars | 2 | 2 |
| Pivot Right Bars | 2 | 2 |
| ATR Length | 14 | 14 |
| Minimum P1-P2 Leg ATR | 0.65 | 0.65 |
| Minimum Point 3 Hold ATR | 0.05 | 0.20 |
| Minimum P3 Retracement | 0.15 | 0.10 |
| Maximum P3 Retracement | 0.92 | 0.90 |
| Maximum Structure Age | 160 | 160 |

The panel around 00:25 shows a bearish structure, a waiting break, an inactive retest and a reversal score. The on-screen break statistic is not an independently measured trade win rate.

### Source review — 2026-12-20

The [AGProLabs publication](https://www.tradingview.com/script/W9OHw6fk-1-2-3-Reversal-Map-AGPro-Series/) is open source. Its August 10 v2.1 release changed pivot, break, retest and invalidation updates to confirmed bars. The July reel shows Break Proof, consistent with v2.0; the precise revision remains unverified. Check license notices and reuse obligations before any port. The existing `core/indicators.py:41–46` uses a rolling mean of true range; verify smoothing and initialization before reuse.

Around 00:23.9 the break buffer reads 0.05 ATR and retest pocket width 0.30 ATR. These additional visual observations are outside the original eight-field comparison. Projection and other settings remain unconfirmed. See [replication and coverage evidence](research/indicator-replication.md).

### Evidence needed before activation

1. Check the timestamped transcription by listening and confirm instrument, venue, timeframe and intended use.
2. Verify the script version and permitted formula source. Check remaining breakout/retest inputs, ATR calculation, pivot ties, pattern invalidation and scoring.
3. Establish entry timing, stop, target, expiry and allowed directions. Leave unknown fields unset.
4. Compare against reference bars and chart signals. With two right bars, a pivot on bar `t` cannot be confirmed before `t+2` closes. Record confirmation time separately from the plotted pivot.
5. Label an independent reconstruction as approximate unless formula and signal parity are verified. Keep experimental exits separate from the creator's results.

For future candidates, record the source ID, publication date, evidence timestamps, initial and edited inputs, unresolved questions, validation results and linked strategy version. Keep raw media and credentials out of the repository.
