# StockPulse Pro — Implementation Roadmap
**Prepared:** 25 December 2026 (IST)
**Repository:** ketulgohil/stockpuls-pro
**Verified baseline:** [4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df](https://github.com/ketulgohil/stockpuls-pro/commit/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df) (main; identical to the last reviewed commit at the time of this report)
**Purpose:** One implementation ticket at a time, with dependencies, reuse, acceptance criteria and concrete tests.

## 1. Executive direction
StockPulse Pro already has substantial foundations: live data, indicators, strategy selection, portfolio management, paper trading, replay, human approval, automated worker coordination, Sentinel and Strategy Lab. The next stage is to finish the remaining integration gaps and improve quantitative research and operational evidence. Do not rebuild the platform or add a parallel engine, duplicate account store, new AI provider, CI/CD, microservices, or real-money execution.

This report is a technical implementation specification, not a fresh complete audit or a claim of strategy profitability. It is based on the prior four rounds of source review, a fresh baseline comparison, targeted verification of existing engine entry points, and the supplied Project Brief and Architecture documents. No tests were run as part of creating this report. Locations labeled **existing** were identified in the source or project architecture; proposed paths are suggestions to confirm against the current tree when implementing.

### Non-negotiable invariants
- All fills and orders are simulated paper transactions. Broker access is read-only market data.
- Every automated strategy version must be explicitly approved by the human operator after verified validation. Approval is bound to immutable config hash and evidence. Imported content is untrusted data, never executable code.
- Shadow observations cannot create orders. Revocation or data failure blocks new entries but must not obstruct an otherwise valid risk-reducing paper exit.
- Every automated fill requires fresh, valid market data, shared risk checks and a valid ledger transaction. No silent fallback synthetic quote, no look-ahead, no assumption of future profitability.
- Maintain separate existing account IDs and intentional account boundaries; do not combine manual, trial, experiment or Strategy Lab balances. Use one authoritative ledger per account.
- Preserve credentials/environment precedence, existing data, rollback discipline and local workflow; destructive migrations require the operator's explicit permission. Tests use temporary stores/mocks/disposable databases only.
- Backend FastAPI/Pydantic v2/async SQLAlchemy, React/TS/TanStack Query/Zustand; use existing shared UI, tokens, auth and routers; new routers explicitly registered in main.py; dotenv stays before app imports.

## 2. Sequenced work queue
Estimates are indicative focused developer days, not deadlines. Implement in order; dependencies are gating conditions, not invitations to build everything in a single commit. Recheck the latest main before starting each ticket; skip or narrow already satisfied criteria.

| Order | ID | Deliverable | Priority | Dependencies | Effort |
|---|---|---|---|---|---|
| 1 | R01 | Atomic paper ledger and recovery | P0 | None | 1–3 days |
| 2 | R02 | Complete human approval workflow | P0 | R03 for verified activation | 1–2 days |
| 3 | R03 | Trusted historical-data validation | P0 | Existing provider/calendar | 1–2 days |
| 4 | R04 | Shared market-data/risk enforcement | P0 | R01–R03 | 1–3 days |
| 5 | R05 | Backtest accounting, timing and indicator parity | P1 | R03–R04 | 2–3 days |
| 6 | R06 | Worker recovery and manual operational verification | P1 | R01–R04 | 1–2 days |
| 7 | R07 | Market Regime Engine integration (extend existing) | P1 | R03–R06 | 3–5 days |
| 8 | R08 | Quant Lab / walk-forward research | P1 | R05, R07 | 5–8 days |
| 9 | R09 | Intelligent paper trading journal | P1 | R01, R04, R05 | 3–5 days |
| 10 | R10 | Strategy health monitor | P1 | R08–R09 | 3–5 days |
| 11 | R11 | Portfolio risk intelligence | P2 | R01, R04, R09 | 4–6 days |
| 12 | R12 | NSE breadth and sector rotation | P2 | R03, R07 | 3–5 days |
| 13 | R13 | Sentinel and Strategy Lab evidence UX | P2 | R02–R03, R07–R12 | 3–5 days |

**Dependency note:** R02 can implement draft/revocation/approval API plumbing first, but R03 must be complete before a new strategy can qualify for production-like paper activation. The schedule includes additional validation work beyond the earlier rough estimates. Do not rush through P0 to reach features.

## 3. Baseline evidence and existing code inventory

- Paper ledger: [api/paper_trading.py:51–157](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/api/paper_trading.py#L51-L157) and [core/paper_trading_repo.py:102–156](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/paper_trading_repo.py#L102-L156) already implement pre-commit persistence callback, rollback and idempotency mismatch checks; cross-store crash and concurrent balance semantics remain.
- Eligibility: [core/strategy_lab/eligibility.py:330–393](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/strategy_lab/eligibility.py#L330-L393) requires explicit verified approval and hash for every trial entry, distinguishes risk-reducing exits; [core/intraday/paper_trial.py:477–512](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/intraday/paper_trial.py#L477-L512) has approval method but operator workflow/evidence integration is incomplete.
- Validation: [api/strategy_lab_strategies.py:211–303](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/api/strategy_lab_strategies.py#L211-L303) adds trusted route. [core/upstox/client.py:231–289](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/upstox/client.py#L231-L289) returns timestamp and selects intraday when dates omitted, whereas [core/strategy_lab/indicators.py:138–170](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/strategy_lab/indicators.py#L138-L170) requires time. Coverage groups observed dates rather than all expected sessions, and no holidays are passed to the artifact builder.
- Risk: [core/intraday/paper_trial.py:601–635](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/intraday/paper_trial.py#L601-L635) raw quote consumer; [845–899](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/intraday/paper_trial.py#L845-L899) legacy sizing branch bypasses shared risk checks.
- Existing market regime classifier: [core/intraday/indicator_rules.py:443–539](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/intraday/indicator_rules.py#L443-L539) and [960–976](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/intraday/indicator_rules.py#L960-L976) already classify regimes and select strategies. R07 extends their scope rather than reimplements them.
- Quant Lab foundation: [core/intraday/replay.py:528–594](https://github.com/ketulgohil/stockpuls-pro/blob/4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df/core/intraday/replay.py#L528-L594) rolling evaluation with embargo, not full parameter-selection/tuning pipeline.
- Journal: api/paper_trading.py /journal, /analytics, /export, /compare/backtest and /auto-trial/decisions, /auto-trial/analytics/strategies; api/experiment.py already has decisions, performance, export and controls. Reuse these rather than build a new order store.
- Existing UI: frontend/src/pages/{Backtest,PaperTrading,TraderDesk,StrategyLab,Sentinel}.tsx; add feature components under frontend/src/features/{trading,research,dashboard,chart} as appropriate.

## 4. Foundation tickets (complete first)

### R01 — Atomic paper ledger and restart reconciliation [P0]
**Goal:** All cash/order/position updates reconcile atomically per account, including under an interrupted write, concurrent requests and retries.

**Existing files:** api/paper_trading.py, api/upstox_trading.py, core/paper_trading_repo.py, core/intraday/paper_trading.py, core/paper_trading_migration.py, core/experiment/ledger.py, db/models.py, existing Alembic revisions, tests/test_paper_trading_accounting.py and tests/test_paper_trading_migration.py.

**Implementation steps:**
1. Document authority and identifiers for manual, trial, Strategy Lab and experiment accounts. Do not merge virtual balances or history; leave the proven independent experiment ledger intact where appropriate.
2. For the manual desk, use its existing PostgreSQL repository to commit cashflow event, fill, balance and position delta as one transaction (or explicitly choose the existing transactional ledger adapter instead; do not run two authorities). Lock account state or use atomic conditional update with sufficient-funds check and account version. Do not use a process-local lock as sole durability control.
3. Enforce idempotency on account + action key; exact repeated payload returns previous outcome, conflicting payload returns HTTP 409, no duplicate side effects. Store event/position linkage and reset generation. Include decimal/rounding policy, fees and source/time metadata.
4. Make JSON a derived cache/read model or a recovery-compatible export. Rebuild from authoritative state; never advance JSON before a durable transaction without explicit recovery protocol. Route legacy buy/close/reset APIs through shared adapter. Reset must archive rather than erase history and must separate equity epochs.
5. Reconcile migration on a copy. Verify totals, positions, quantities, cash, fees, realized P&L and history. Retain old data until human signs off. Ensure DB schema changes are additive and use unique temporary constraint names. No automatic destructive migration.

**Acceptance:** For concurrent deposits or withdrawals, every accepted event changes balance exactly once; no overspending; one committed event means one fill/cash delta; failure at each persistence boundary cannot leave inconsistent authoritative state; restart rebuilds derived data. Account reset preserves prior epoch, and duplicate resets cannot erase records.

**Tests:** extend tests/test_paper_trading_accounting.py (concurrent different keys, competing withdrawals, same key different payload, DB failure before/after flush, process interruption simulation, derived cache failure/rebuild); tests/test_paper_trading_migration.py and tests/test_migration_parity.py (fresh and populated disposable PostgreSQL upgrades, preservation of cash/positions, non-destructive failure). Add API tests for both legacy and current routes, and tests for separate account IDs.

**Delivery:** One migration only if necessary, documented rehearsal/backup and test outputs. Stop for approval before any real database migration.

### R02 — Operator approval and immutable execution eligibility [P0]
**Goal:** Approved strategies can be activated through a supported workflow without direct state editing. All automated entries fail closed.

**Existing files:** core/strategy_lab/eligibility.py, strategies.py, validation.py and paper.py; core/intraday/paper_trial.py (approve_trial_strategy, set_strategy_modes, _effective_mode_for); api/paper_trading.py, api/strategy_lab_strategies.py, api/strategy_lab_paper.py, core/auth.py, frontend/src/pages/StrategyLab.tsx and frontend/src/features/trading/.

**Implementation:**
- Register/import built-in versions as immutable configurations; explicitly validate through R03 and approve with authenticated identity, reason, timestamp, artifact/dataset ID and hash. Never pre-approve on migration.
- Reuse current API approval and eligibility functions. If a trial approval endpoint is missing, add protected operator-only POST under existing /api/paper/auto-trial/strategies/{strategy_id}/approve; accept exact immutable version and validation artifact, derive verification server-side; not a caller verified=true flag.
- Paper activation requires approved exact config hash, matching artifact and current status. Re-evaluate at fill time; approval cannot be inherited after edits, deprecation or revoked evidence.
- Separate manual order source from automated strategies; restrict migration and research/direct-call sources to their explicit roles. Do not grant approval through manual-source labels. Risk-reducing exits remain permitted for actual open quantity, with normal account/order checks; no uncovered position or new exposure.
- Frontend show draft/validation required/shadow/approved/blocked, reason, exact version, evidence, explicit approve/reject action; use authenticated API and existing session.

**Acceptance:** No new entry without human approval + server evidence, hash and risk gate; config edit invalidates prior approval; shadow has zero fills; revoked strategy can close existing position safely. No imported code execution, no real order path. Unauthenticated/non-operator approval requests denied.

**Tests:** tests/test_strategy_execution_eligibility.py (each built-in, no approval, wrong version/hash, missing artifact, edited config, revoke, exit-only neutrality); tests/test_indicator_paper_trading.py and tests/test_shared_execution_policy.py (entry versus exit); tests/strategy_lab/test_strategies.py (human identity, evidence binding); frontend/src/pages/StrategyLab.test.tsx plus existing paper-trial UI tests (approval state and rejected activation); add authenticated endpoint test.

### R03 — Provider-backed historical validation [P0]
**Goal:** Trusted validation succeeds end-to-end on actual provider-shaped fixtures and does not let untrusted input become approved evidence.

**Existing files:** api/strategy_lab_strategies.py /versions/{version_id}/validate, core/upstox/client.py, core/trader_core/contracts.py, calendar.py, service.py, core/strategy_lab/indicators.py, strategies.py and validation.py, tests/test_validation_artifacts.py.

**Implementation:**
1. Adapt provider candles with timestamp -> canonical time using existing normalized bar contract; preserve provider instrument, timezone, interval and real closed-bar timestamp. Validate finite OHLCV, nonnegative volume, ordering, duplicate rejection and complete-bar cutoff.
2. Require explicit historical start/end dates (ISO), accepted interval, symbol matching approved version or declared test universe, bounded lookback and server-owned provider request. Pass from_date/to_date to get_candles. Support only verified provider interval combinations; reject unsupported ones. Hide provider credentials from requests and logs.
3. Use existing ExchangeCalendar expected session slots (IST; special sessions, holidays, early closures). Count complete missing sessions and session-boundary gaps, exclude nontrading times and off-session bars from numerator. Calendar missing/expired -> validation unavailable, not assumed coverage. Record calendar revision.
4. Fetch enough historical sessions for indicator warm-up and meaningful sample. Persist immutable provider dataset reference, data hash, normalizer version, engine revision, config hash, requested/returned date range and data-quality report. Retain raw/normalized dataset according to permitted data retention and provider terms; if raw cannot be retained, retain permissible reproducibility metadata and disclose the limitation.
5. Chronological IS/OOS split plus embargo where appropriate. Indicator warm-up may use earlier data but evaluation and threshold fitting never see OOS. Do not tune on holdout. Enforce server-owned minimum sample thresholds, coverage, clean source, no leakage. Insufficient evidence = no approval. Ensure later evidence cannot silently replace artifact bound to approval.
6. Keep caller bars on fixture-only backtest route. Add validation job progress only if existing sync limits demand it; no new queue infrastructure without evidence.

**Acceptance:** Realistic mocked Upstox response with timestamp fields completes /validate, explicit dates passed, correct normalized bars and trusted artifacts returned; both chronological splits exist and disjoint; missing sessions/holidays/short sample correctly categorized; provider failures cannot create eligible artifact; exact dataset/config/engine reproduces metrics. OOS only or synthetic fixtures cannot qualify. API approval remains separate.

**Tests:** tests/test_validation_artifacts.py (full positive route test with provider-shaped payload, forbidden caller bars, date params, bad provider response, weekday/holiday/special session, wholly missing day, start/end omissions, invalid NaN/OHLC, stale/partial bar, leakage and artifact binding). tests/test_market_data_contract.py (contract conversion), add tests/test_trusted_validation_api.py if appropriate.

### R04 — Unified risk and market-data checks [P0]
**Goal:** All automated entry paths use one normalized data and risk policy, including legacy orb/confluence and Strategy Lab.

**Existing files:** core/trader_core/contracts.py and service.py; core/upstox/stream.py get_normalized_quotes; core/intraday/paper_trial.py _fresh_quotes, scan, _scan_entries; core/intraday/risk_engine.py calculate_position_size, validate_risk_checks; core/strategy_lab/paper.py; api/strategy_lab_paper.py; core/experiment/service.py and existing experiment rules/ledger.

**Implementation:**
- Route existing raw quote consumers through validated normalized quote/bar adapter, preserving market timestamp vs received time. Reject stale/future, nonfinite, crossed book (where book available), wrong symbol/provider, duplicate/out-of-order inputs; check exchange session and available data. Do not silently substitute previous-close or fake price.
- Replace legacy simple POSITION_CAP sizing branch with common risk sizing and guard; use legacy signal-specific stop/target, costs, account exposure and risk limits as explicit parameters. Share policy adapters across research/trial/experiment without merging engines' independent accounts.
- Server chooses execution price from fresh provider-backed snapshot or declared simulation bar; caller price allowed only as explicitly marked manual paper override, never trusted automated fill evidence. Use approval + risk at actual simulated fill, not solely signal generation.
- Persist decision ID, reason codes, strategy/version/hash, provider quote timestamp, risk snapshot, cost model, intended/filled qty, order/fill linkage. Entry pause, kill switch, exposure caps and daily loss limits are backend authority; allow only position-reducing exits under pause.
- Define gap/partial fill assumptions and distinguish simulation from brokerage. Existing order paths for market data only; no actual broker order call.

**Acceptance:** Every automated entry (legacy and indicators) passes same common assertions. Stale provider, negative/invalid values, insufficient cash, kill switch, unapproved versions and aggregate exposure stop all new entries. No bypass via source kind or supplied price. Existing manual/exit/replay semantics preserved and explicit.

**Tests:** tests/test_shared_execution_policy.py, tests/test_market_data_contract.py, tests/test_indicator_paper_trading.py; add parametrized legacy/indicator/Strategy Lab/experiment path tests including stale/out-of-order/crossed, daily loss, fee-inclusive budget, exposure, invalid source, risk-reducing close, restart and kill switch.

## 5. Reliability and simulation tickets

### R05 — Backtest accounting, timing and indicator parity [P1]
**Existing files:** core/backtest.py, core/intraday/backtest.py, paper_trial.py, replay.py, core/strategy_lab/strategies.py, core/indicators.py, api/backtest.py, frontend/src/pages/Backtest.tsx, frontend/src/features/chart/indicators.ts and indicators.test.ts, tests/test_indicator_parity.py, tests/test_walk_forward.py.

**Implementation:**
- Fix trade-level realized P&L and return to subtract allocated entry and exit costs; align cash, equity, reported net return, fees and trade journal. Use shared cost function or named versioned cost profile. Do not double-count.
- Signal computed after closed candle; enqueue entry; fill at next eligible bar opening in the correct session; only then change quantity/cash/equity. Missing open -> explicit skipped/blocked event, not close-price substitute. Gap-through-stop uses executable gap price in conservative model; ambiguous same bar stop/target policy explicit.
- Reuse existing RSI/MACD/SMA and intraday/replay engines, align execution policy incrementally. Keep order lifecycle timestamps and no pending fill after end unless explicitly supported for strategy type.
- Shared reference fixture (proposed tests/fixtures/indicator_parity.json) consumed by Python/Vitest, compare warm-up/null, parameter semantics, rounding, sessions, gaps, zero volume, flat series and numerical tolerances for existing indicators. Recheck VWAP session reset and ADX smoothing conventions; don't add indicators solely to increase count.

**Acceptance:** Hand-calculated roundtrip with fees reconciles trade/equity; no future fill booked in earlier bar; exit gap and no-last-bar entry cases correct; replay and live-paper deterministic rules agree on same normalized fixtures. Invalid data produces unavailable metrics. Existing backtests should be rerun with new methodology version; do not compare old and new results as if equivalent.

**Tests:** tests/test_walk_forward.py (next-bar/open missing/cross-session), tests/test_indicator_parity.py and frontend/src/features/chart/indicators.test.ts (shared fixture), tests/test_shared_execution_policy.py (cost and fill), proposed tests/test_backtest_accounting.py (round-trip/partial costs, equity chronology, ambiguity, zero losses/null PF, no future mutation).

### R06 — Worker health, recovery and manual verification [P1]
**Existing files:** core/worker_runtime.py, main.py, docs/OPERATIONS_RUNBOOK.md, tests/test_worker_reliability.py, core/experiment/ledger.py and api/experiment.py.

**Implementation:** Single deployment instance is the default for personal usage. Verify lease semantics on shared storage; if standby supported, periodically attempt lease takeover with bounded retry and verify fencing at writes; otherwise document standby restart as required. Do not assume SQLite is a distributed lease across independent disks.
- Track freshness/last valid quote and provider connection separately; /ready reports database, calendar, feed and worker state without exposing sensitive error text. Market closure distinct from outage. Do not make health endpoints mutate data.
- Start reconciliation before enabling new entries, check last committed order/fill/positions/cash; unresolved state pauses entries and reports reason. Stop tasks cleanly on lease loss and avoid overlap during startup.
- Document manual start/stop, env flags, migration rehearsal, backups, restore, local smoke and incident response. No CI/CD.

**Acceptance/tests:** tests/test_worker_reliability.py (two instances same lease, lost lease, startup failure, retry/takeover or documented restart, lease expires during slow start, stale feed even when process running, safe shutdown, no duplicate session); test restart reconciliation with temporary ledgers. Rehearse populated PostgreSQL migration on a disposable database and verify manual restore. Then observe 10–20 paper/shadow market sessions for operational behavior (not profitability or statistical validation).

## 6. Feature tickets

### R07 — Market Regime Engine v2 [P1; first feature]
**Important:** The classifier and automatic strategy-selection function already exist, so do not create a second classifier. Extend core/intraday/indicator_rules.py detect_market_regime and select_strategies_for_regime; core/indicators.py compute_indicator_snapshot; core/intraday/paper_trial.py; api/paper_trading.py existing indicator catalog, decisions and selection configuration.

**Product behavior:** Trader Desk shows current instrument regime and optional broad-market context, as-of timestamp, timeframe, evidence, data sufficiency, volatility context and suitable/blocked existing strategies. Regime selection is a research/filtering input, not an approval or execution permission.

**Implementation details:**
- Preserve existing enum labels STRONG_BULLISH_TREND, STRONG_BEARISH_TREND, SIDEWAYS, HIGH_VOLATILITY, HIGH_VOL_BREAKOUT, LOW_VOL_CONSOLIDATION, CONFLICTING, INSUFFICIENT_DATA. Add secondary trend/volatility/breadth axes only if backward compatible; no conflicting duplicate enums.
- Existing features ADX, ATR%/relative volatility, VWAP, EMA trend, Supertrend, Bollinger squeeze, RVOL and higher-timeframe trend; add missing-input explicitness and minimum warm-up per feature. Keep deterministic rule version and explain score as heuristic, not calibrated probability. Parameter defaults are starting hypotheses, configurable and backtested; no universal thresholds claimed.
- Use only completed bars and time-aligned higher timeframe. Hysteresis/confirmation windows can reduce rapid flips; store previous/current regime, reasons and effective time. Insufficient/conflicting data defaults to shadow/blocked entries under strict policy.
- Optional broad-market NIFTY context via existing provider/data service; don't infer NIFTY regime from single-stock data. Distinguish per-symbol vs market scope, stale/missing broad data. Research screen can show market context without requiring new external providers. Tie optional breadth to R12.
- Add optional strategy allowed_regimes to versioned config; validate and approve changes via R02. Selector filters already permitted strategies; regime_auto must never override approved hash, risk or execution controls. Make old strategies opt-in to new regime filter after shadow comparison.

**Schema proposal:** RegimeSnapshot {scope, instrument_id, timeframe, as_of, regime, trend_strength, volatility_state, heuristic_score, feature_values, missing_features, reasons[], classifier_version, data_quality, eligible_strategy_ids[], blocked_reasons[]}. Persist regime reference in decision and replays, not full duplicate candle storage.

**API/UI:** Extend existing catalog/decision endpoints or add a protected read-only GET /api/paper/auto-trial/regime?symbol=&timeframe= in api/paper_trading.py (proposal). Add frontend/src/features/trading/MarketRegimePanel.tsx (proposed) in TraderDesk and PaperTrading; reuse TanStack Query, design tokens, accessible evidence details, no invented confidence. Optional history and transitions after v1.

**Acceptance:** deterministic fixture yields expected regime; unknown features never fabricate bullish bias; same data/version replay matches forward classification; only already approved strategies considered, not auto-approved. Show reason when a strategy is blocked. User can opt out of regime filtering; no change to manual paper account.

**Tests:** proposed tests/test_market_regime.py (bull/bear/range/breakout/volatility/conflicting/insufficient, session boundaries, hysteresis, future bar, missing data, per-symbol vs market); extend tests/test_indicator_paper_trading.py and tests/test_strategy_execution_eligibility.py; proposed frontend MarketRegimePanel.test.tsx and manual Trader Desk smoke.

### R08 — Quant Lab and walk-forward research [P1]
**Reuse:** core/intraday/replay.py run_rolling_walk_forward and run_replay; core/backtest.py, core/intraday/backtest.py, core/strategy_lab/strategies.py and validation.py; core/paper_backtest_compare.py; api/backtest.py; frontend/src/pages/Backtest.tsx. Do not run duplicate execution simulation.

**User workflow:** select immutable strategy/version; choose historical date range/universe/timeframe/provider, cost model and test mode; review data availability; run; compare runs and folds; save immutable artifact; optionally request manual approval through Strategy Lab (separate action).

**Implementation:**
1. Baseline comparison with same data universe, cost policy, exposure and date range. Avoid ranking insufficient sample runs; mark no trades and undefined metrics explicitly. Store reproducible run identity, dataset refs, calendar/engine revision, config and run parameters.
2. Extend existing rolling walk-forward to train-only parameter selection over bounded grids, explicit objective, embargo, frozen parameters per fold and unseen test bars. A fixed-strategy rolling evaluation is distinct from true optimization. Repeated testing of holdout must not become optimization; use independent final holdout. No random look-ahead or cross-session fill leakage.
3. Metrics: net/gross return, capital and external flows, drawdown amount/%, expectancy, profit factor (undefined where no losses), win rate, trade count, turnover, gross/net costs, exposure, time in market, per-regime and per-fold breakdown; Sharpe/Sortino only with defined frequency, annualization and minimum sample. Show sample and uncertainty; no promises of returns.
4. Parameter sensitivity table/heatmap, equity/drawdown charts and fold-by-fold reliability; use deterministic stress tests for fees/slippage, gap and delay. Optional seeded bootstrap/Monte Carlo later (state assumptions and sample limitations); never imply synthetic data is observed price.
5. Limit job duration, max combinations, date lookback and symbol count. Reuse existing backend job mechanism if necessary; otherwise start with bounded synchronous local workflow; cancellation/progress and idempotent run ID as needed. Never auto-approve the best model.

**Proposed API/UI:** extend api/backtest.py or add api/quant_lab.py only if a separate feature router improves clarity, register in main.py. POST /api/quant-lab/runs, GET /api/quant-lab/runs/{id}, GET /api/quant-lab/runs/{id}/folds and compare; choose existing endpoint naming conventions. frontend/src/features/research/quant-lab/ (proposed) integrated into Backtest page as tab rather than duplicate navigation. Use existing charts and design tokens.

**Acceptance:** same data/config/version deterministic; folds disjoint with embargo; optimizer sees only IS, OOS cannot affect selection, holdout is independent; realistic fills and costs; comparison apples-to-apples; poor/insufficient results displayed without automatic approval.

**Tests:** extend tests/test_walk_forward.py and tests/test_validation_artifacts.py, proposed tests/test_quant_lab.py (known toy series, fold isolation, missing data, bounded jobs, tie-breaking, cost sensitivity, determinism, zero trades, cancellation, no auto approval). Vitest for configuration validation, fold chart, status/error/empty, comparison eligibility; Playwright local test with mocked provider (no credentials).

### R09 — Intelligent paper trading journal [P1]
**Reuse:** api/paper_trading.py /journal, /analytics, /export, /compare/backtest, /auto-trial/decisions; api/experiment.py /decisions, /today, /performance, /export; core/paper_trading_analytics.py calculate_performance_metrics; core/paper_backtest_compare.py compare_paper_vs_backtest; core/experiment/ledger.py, frontend/src/pages/PaperTrading.tsx. No new order database.

**User workflow:** daily journal shows why a simulated order was entered, rejected or closed; drill down into chart, exact rule/risk, evidence and related fill; compare research expectation to observed paper outcome; add operator notes/tags; export.

**Implementation:**
- Define read model across existing decision/fill events scoped by account, with stable decision_id and execution_key, strategy version, symbol, timestamp/IST session, rule outcome, regime, rejected reason, data freshness, risk check status, intended vs filled price/qty, fees, exit reasons, gross/net P&L and link to evidence. Map legacy missing fields to unavailable, not zero. Keep all rejects, not just winners.
- Add annotation records keyed by account+decision/trade ID; notes separate from immutable execution records. Persist via existing app-state/DB mechanism as appropriate; sanitize free-text. Never allow notes to modify fill price/time or actual source evidence.
- Daily summary: entries/exits/rejections by reason, simulated costs, exposure, missed signals (observed qualifying events without fill, not assumed profits), rule compliance and research-vs-paper divergence (separate per account). Deterministic metrics first; optional Sentinel summarization of derived references, not source of accounting.
- Filter by time/account/strategy/symbol/regime/status; chart jump at decision vs fill timestamps; expandable audit details; CSV export includes account, version, timezone and field explanations.

**Proposed UI:** frontend/src/features/trading/TradeJournalPanel.tsx and TradeDecisionDetail.tsx; use existing PaperTrading page tabs. Extend existing journal/decision APIs with pagination and stable sorting instead of separate duplicate API. Optional operator notes endpoint under /api/paper/journal/{decision_id}/notes scoped to account.

**Acceptance:** each simulated fill maps to decision (or labeled manual source), rejection reason accurately visible, metrics reconcile to ledger, separate accounts never mixed, annotations cannot change immutable data, export same filtered records and net P&L.

**Tests:** tests/test_paper_trading_accounting.py, tests/test_experiment_stage3.py; proposed tests/test_trade_journal.py (entry/rejection/manual/exit, partial fills, pagination, account boundary, analytics net fees, note authorization). Vitest journal mock states/export/filter/note and chart-link tests.

### R10 — Strategy Health Monitor [P1]
**Reuse:** existing /auto-trial/analytics/strategies, /api/experiment/performance, core/paper_trading_analytics.py, core/paper_backtest_compare.py, validation artifacts, Sentinel alerts. Add a research/status layer not an automated strategy optimizer.

**Implementation:** Track each strategy version independently: sample size, recent/rolling net expectancy, net P&L, drawdown, fee drag, signal→fill conversion, rejection mix, stale-data incidents and deviation from OOS baseline (like-for-like timeframe/regime/cost profile). State warm-up/insufficient data explicitly.
- Versioned operator-approved alert thresholds and rolling windows; thresholds illustrative, tuned only against IS evidence, no promise of predictive power. Distinguish data unavailable, low sample, performance deterioration and actual risk-policy violation.
- Status OBSERVING / HEALTHY / WARNING / PAUSED / INSUFFICIENT_DATA is operational research label, not investment rating. Deterministic explanations. For alert repeat, deduplicate per strategy/version/reason/window; cooldown/resolution history.
- Optional policy to pause **new paper entries** on confirmed safety/quality violation only if explicitly configured by operator; do not auto-revise, approve, resume, or promote strategy. Preserve valid exits. Manual resume after human review plus current validated version.
- Expose current status and historic metrics to Trader Desk/Strategy Lab, journal and Sentinel. Link to underlying evidence and relevant version. No cross-account aggregated rankings without explicit comparable scope.

**Proposed locations:** core/intraday/strategy_health.py, api/paper_trading.py existing analytics endpoint extension, frontend/src/features/trading/StrategyHealthPanel.tsx, tests/test_strategy_health.py. Confirm no equivalent already exists before adding file.

**Acceptance:** sample-insufficient not healthy/unhealthy; newer config gets separate history; degraded evidence alert deterministic and deduplicated; stale feed not counted as loss; pause respects operator policy and doesn't block close; no auto approval or self-optimization.

**Tests:** synthetic ledger events: fee drift, drawdown, insufficient sample, changing regimes, version transition, missing quote, repeated alert, resolved condition, safety pause and manual resume. Test UI states and alert links. Validate baseline comparability before drawing performance conclusions.

### R11 — Portfolio Risk Intelligence [P2]
**Reuse:** core/intraday/risk_engine.py; existing paper ledger/repo and analytics; api/paper_trading.py /portfolio, /equity-curve, /auto-trial/risk-config; experiment API; normalized market data. Extend backend policy rather than introduce a second risk engine.

**Implementation:**
- Build read-only risk snapshot per paper account: equity, free/reserved cash, gross/net exposure, instrument and sector concentration, planned stop risk when valid, drawdown from defined high-water equity adjusted for cashflow, open positions and configured limits. Do not treat planned stop distance as maximum possible loss (gaps/slippage).
- Separate current versus proposed post-order exposure; enforce hard limits using existing risk engine. Optional portfolio-wide limits for correlated instruments require operator approval and validated calculation. Never silently override existing caps.
- Correlation using synchronized historical return series (consistent timeframe/date/missing values, minimum observations, no synthetic filling); display undefined if insufficient. Sector classification from verified existing data or explicit unknown. Optional stress scenarios (defined hypothetical shocks) clearly labeled, not forecasts.
- UI risk panel with account selector, exposure breakdown, threshold comparisons and risk decision links. Correlation matrix/stress scenario after core exposure works. Add audit of rejected entries with reason codes.
- New limits versioned and operator-authorized, no auto adjustment by AI.

**Proposed paths/API:** core/intraday/portfolio_risk.py (read-model functions), api/paper_trading.py protected /risk-summary (proposal), frontend/src/features/trading/PortfolioRiskPanel.tsx, tests/test_portfolio_risk.py. Use existing risk config and existing chart components.

**Acceptance:** risk totals reconcile to ledger and data timestamps; missing marks/sector/correlation explicit; proposed order blocked correctly under limits; manual/shadow/exit behavior preserved; no account leakage; no implied guaranteed stop loss.

**Tests:** long exposures with fees/cashflows, partial fills, unknown sector, stale price, correlation constant/missing series, risk-limit edge, gap scenario, concurrent orders, account boundary, UI threshold/status and stale labels.

### R12 — NSE sector rotation and market breadth [P2]
**Reuse:** existing Upstox/NSE data integrations, core/trader_core/service.py/calendar.py/contracts.py, core/indicators.py, existing Dashboard/TraderDesk and screener. Verify provider coverage and permission for historical data; do not add an external subscription by default.

**Implementation:**
- Define explicit tracked universe and version of membership (NIFTY index/sector groups only when supported by provider), reference benchmark and classifications; point-in-time membership for historical tests where available. If only current membership, show survivorship-bias limitation and do not claim valid historical universe results.
- For matched time/date series calculate advance/decline/unchanged/unknown counts, A/D ratio (undefined when zero declines), percentage above moving averages with valid sample denominator, sector returns and benchmark-relative strength over selected lookbacks; no stale or missing symbol included as unchanged. Report coverage and latest common timestamp.
- Relative sector strength using synchronized returns/base index, not raw incomparable levels. Optional ranks only among sectors with enough comparable data, stable tie handling. Display breadth breakdown and sector trends; no direct trading order generated.
- Batch/rate-limit provider requests and reuse Redis cache and normalized data; cap concurrency and TTL, label cached/stale. Avoid redundant per-symbol requests and long-running computation in endpoint.
- Integrate market context into R07 and Sentinel only as optional evidence. No automatic gating until shadow tested and versioned human-approved strategy specifies it.

**Proposed paths/API:** core/market_breadth.py, api/market_breadth.py (new router only if existing market router has no equivalent), frontend/src/features/dashboard/MarketBreadthPanel.tsx and SectorRotationPanel.tsx; use existing dashboard widgets/chart library. Register router explicitly in main.py if added. tests/test_market_breadth.py.

**Acceptance:** counts and denominators reconcile; missing data clearly visible; sector returns benchmark-aligned; mixed timestamps/holidays stale excluded; insufficient coverage suppresses rank, and no misleading history or paper activation. Data fetch bounded and reusable.

**Tests:** equal/negative/positive returns, no declines, partial/stale universe, mismatched sessions, missing sectors, benchmark missing, changing membership, caching batch requests; UI coverage and empty/stale/rank tests.

### R13 — Sentinel and Strategy Lab evidence experience [P2]
**Reuse:** core/sentinel/synthesizer.py and current evidence types, api/sentinel.py, core/strategy_lab/{strategies,validation,eligibility}.py, api/strategy_lab_strategies.py, frontend/src/pages/Sentinel.tsx and StrategyLab.tsx.

**Implementation:**
- Sentinel daily desk briefing from existing journal, regime/breadth, strategy health and risk outputs. Include as-of, cited evidence IDs per claim, conflicting/neutral findings, data freshness and gaps; label heuristic score as uncalibrated. Neutral evidence stays neutral. Suppress unsupported price levels; distinguish calculated scenario from model prose. No generated claims without supporting references presented as facts.
- Reuse structured Gemini output schema; validate references against provided evidence. On timeout or missing data, deterministic safe fallback; no fabricated numbers. Treat research/source text as untrusted, never execute generated code. AI cannot approve or place orders.
- Frontend display evidence links, data/engine version, validity and source freshness. Existing Sentinel auth uses headers/cookie (not URL key); verify operator session WebSocket reconnect and unauthorized behavior.
- Strategy Lab lifecycle UI: source research approval (shadow only) -> immutable draft -> R03 server validation -> R08 comparison -> explicit version approval/rejection -> observation -> authorized paper activation. Show version diffs, artifact hash and evidence, approval history, blocking reasons; source approval never equals executable approval.
- Keep API and UI changes incremental; reuse current approval routes plus R02. Human operator can pause, revoke or edit new draft; previous versions retained.

**Acceptance:** no hallucinated evidence IDs or unsupported facts presented as verified; fallback remains informative and safe; neutral/missing data distinguished; actual operator works with protected WS; UI prevents ambiguous approval, server cannot be bypassed; all imported content schema validated.

**Tests:** tests/test_sentinel_synthesizer.py (unsupported claims, neutral classification, stale, fallback, model malformed, prompt injection); tests/test_sentinel_api.py (auth, evidence serialization); tests/test_account_authorization.py (browser session/WS); tests/strategy_lab/test_sp11_lifecycle_reliability.py, tests/test_strategy_execution_eligibility.py; frontend/src/pages/StrategyLab.test.tsx, proposed Sentinel.test.tsx; local integration tests with fake provider/model only.

## 7. Integration diagram
```mermaid
flowchart TD
  A[Upstox / NSE read-only data] --> B[Normalized MarketDataService + Calendar]
  B --> C[Canonical indicators and existing regime classifier]
  C --> D[Screener and approved strategy selection]
  B --> E[Historical datasets]
  E --> F[Quant Lab / validation]
  G[Strategy Lab immutable versions] --> F
  F --> H[Explicit human approval]
  H --> D
  D --> I[Shared eligibility and risk checks]
  I --> J[Paper simulation only]
  J --> K[Authoritative ledger per account]
  K --> L[Journal and performance]
  L --> M[Strategy health and portfolio risk]
  B --> N[Breadth / sector context]
  N --> C
  M --> O[Sentinel evidence-first research]
  N --> O
  O --> P[Trader Desk]
  K --> P
```
No arrow from Sentinel or generated content to execution authorization. Approval is separate from research and simulation.

## 8. Definition of done for every ticket
- Compare current main with this baseline; document existing functionality and only implement missing pieces.
- Identify exact changed paths, new paths, migrations and why each is needed. Keep commits scoped; conventional commit style. Preserve existing APIs or document a migration and adapt all callers.
- Add or extend targeted backend and frontend regression tests; run in isolation without real credentials or account data; report exact commands and pass/fail counts, failures and skipped cases. No fabricated passing test status.
- Run npm run typecheck, npm run lint, npm test and npm run build when frontend changes; pytest targeted files, then full suite when practical. Confirm package scripts in current repo before running. For disposable PostgreSQL use a separate database URI, explicitly authorized environment, no production migration or reset.
- Manual smoke: operator login, market-data status, paper-only labels, strategy approvals, blocked entries, exits, account separation, UI loading/empty/error states and responsive/accessibility behavior.
- Update implementation tracker (existing docs path), evidence/screenshots/test results in PR or local implementation summary. No CI/CD required. Require explicit operator decision before enabling new paper strategy or applying a migration to persistent data.

## 9. Manual release checklist before feature expansion
- [ ] R01 concurrent balance operations and crash recovery reconcile, populated disposable PostgreSQL migration verified.
- [ ] R02 no automated entry without exact verified/approved immutable version; risk-reducing exits still work.
- [ ] R03 provider-shaped successful end-to-end validation, date range and calendar correctness, independent holdout, server-owned metadata.
- [ ] R04 all automated pathways use normalized fresh data and risk checks, kill switch and account limits.
- [ ] R05 fees/gaps/next-bar/equity timing verified and indicator shared fixtures pass.
- [ ] R06 worker restart and fresh-feed readiness verified; backup/restore rehearsal documented.
- [ ] Observe 10–20 market sessions in paper/shadow mode, recording data outages, duplicate attempts, reconciliation, blocked reasons and incidents. This is an operational test, not proof of investment returns.
- [ ] Only then enable features in sequence; new strategy versions require separate validation and human approval.

## 10. Copy-paste implementation prompt for your coding agent
Use the following for **one ticket only**. Replace TICKET_ID with the next eligible ticket from section 2, and attach this document to your coding agent or repository context.

> You are working on StockPulse Pro, a FastAPI + React TypeScript Indian-market analytics and automated PAPER-TRADING-ONLY application. Read the repository AGENTS.md, latest main source, relevant docs, and the StockPulse Pro Implementation Roadmap. Implement only ticket TICKET_ID. First compare current implementation to the ticket's baseline finding; list what already works and what remains, verify all referenced paths and identify the smallest change set. Reuse existing code, schemas, endpoint conventions, indicator rules, MarketDataService, version/eligibility logic, risk engine, and account-specific ledger. Never create a duplicate engine or ledger authority or merge independent accounts. Preserve paper-only execution, no real broker orders, no generated code execution, no credentials changes, human strategy approval of immutable versions and valid risk-reducing exits. Do not weaken validation to make an old test pass. Do not run destructive migrations, reset balances, change live data or add CI/CD. Use isolated fixtures/disposable DB with approved access; ask before migrations or credential-related work. Implement focused tests for every acceptance criterion, run applicable existing checks and report actual commands/results. Preserve strict TypeScript and design tokens, async SQLAlchemy patterns, and dotenv order; register new routers explicitly. Update implementation tracker and return exact files changed, existing code reused, test outputs and residual risks. Stop after this ticket; do not start the next without my instruction.

### Implementation handoff template
Ticket: ___ | commit: ___ | status: proposed / implemented / tests passed / verified locally / blocked
Existing code reused: ___
Files changed/new (exact paths): ___
Data/migration impact and approval required: ___
Acceptance criteria verified (evidence): ___
Tests run and pass/fail/skip counts: ___
Unresolved issues and dependency status: ___
Manual smoke/rollback steps: ___
Paper-only and approval invariants preserved: ___

## 11. Sources and scope
- GitHub main pinned to commit 4ab1f7a58e28cfd5eb2d6e3a782bd127632e19df, compared with ab80f9fec9ab4c657197da3ff05fa47675228164 during previous audit and confirmed unchanged for this report.
- Project-supplied PROJECT_BRIEF.md, ARCHITECTURE.md, AGENTS.md instructions and prior StockPulse Pro second-/third-/fourth-round audits.
- Existing path/function references verified in targeted source reads for this plan, with proposed filenames explicitly indicated. Estimates and new feature designs are recommendations, not observed implementation status.
- No code, credentials, databases, deployments or original project documents changed. No tests or provider requests to live market services were executed. This roadmap is not a guarantee of strategy effectiveness; backtest outcomes are research evidence and require independent validation and human review before paper execution.
