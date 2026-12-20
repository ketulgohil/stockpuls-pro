# Strategy Lab roadmap review

**Decision:** Proceed with the [Phase 0 feasibility plan](plans/00-feasibility.md). Keep the remaining phases provisional. Record runtime evidence in the [tracker](IMPLEMENTATION_TRACKER.md).

The initial review found all nine phases, eight sample inputs and all twelve referenced Python files. The estimates sum to 31–47 development days; the arithmetic does not establish feasibility. The original tracker describes outcomes but lacks per-task interfaces, test commands and expected failures. Phase 0 now has a separate execution plan.

| Open question | Evidence needed before proceeding | Owner |
|---|---|---|
| Can we process a reel locally on both hosts? | Same permitted fixture, CPU measurements, verified numbers and uncertainties on both systems | Phase 0 |
| Can we monitor this creator daily at no subscription cost? | Authorized discovery, media access and cost checked separately; repeat unattended before enabling | Phases 0, 3 |
| Can we reproduce AGP123R? | Confirm formula rights, remaining settings, asset, timeframe, data coverage and signal parity | Phases 0, 4–5 |
| Can we ingest safely? | Test redirect and upload restrictions, cleanup deadlines and redacted logs | Phase 1 |
| Which state owns cash and positions? | Trace current writes, choose one authority, reconcile and roll back on a copy | Before Phase 6 |
| Can we trust paper results? | Test sizing with fees and lot rounding, exact loss-limit boundary, delayed pivots, stale feeds and duplicate executions | Phases 5–6 |
| Can Linux recover unattended? | Demonstrate restart, storage cleanup and a reconciled report after interrupted work | Phases 7–8 |

## Account isolation evidence

`api/paper_trading.py` uses both the shared `paper_desk` from `api/upstox_trading.py` and `PaperTradingRepo`. `core/intraday/paper_trading.py` persists file-backed state; `core/paper_trading_migration.py` imports existing positions. `PaperPortfolio` in `db/models.py` keys positions by symbol. Test two accounts holding the same instrument, a cash-only account and a previously migrated account. Preserve manual balances and history. Phase 0 must never open or modify these stores.

## Handoff

Before expanding Phases 1–8, use the measured results to select dependencies and supported workflows, revise estimates and write the next independently testable plan. Keep blocked findings visible. Automated CPU extraction now has macOS evidence in the [tracker](IMPLEMENTATION_TRACKER.md), including matching OCR settings and explicit review uncertainty, but Linux parity, human audio review, daily access and trading remain unverified.
