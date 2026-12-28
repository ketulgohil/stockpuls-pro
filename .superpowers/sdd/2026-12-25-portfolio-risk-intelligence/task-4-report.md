# Task 4 Report: Dashboard Portfolio Risk Intelligence

## Status
Implemented and committed Task 4 only.

## Files changed
- `frontend/src/features/trading/PortfolioRiskPanel.tsx`
  - Extended `PortfolioRiskSummary` with stale-mark, mark/sector/portfolio quality, and correlation contract fields.
  - Added high-water mark display alongside drawdown.
  - Added accessible Mark quality, Sector exposure, and Correlation sections.
  - Shows stale/missing marks and unknown sectors as warnings, with explicit unavailable correlation reasons.
  - Labels limit breaches as blocking portfolio risk breaches and preserves the existing account selector and `/paper/risk-summary` query.
- `frontend/src/features/trading/PortfolioRiskPanel.test.tsx`
  - Added component coverage for HWM/drawdown data, stale/missing marks, unknown sectors, available correlation pairs, unavailable correlation, degraded data quality, and breach badges.

## Commit
`1e2961d display portfolio risk data quality`

## Tests and checks
- TDD red run: focused Vitest initially failed 2 new assertions as expected.
- Focused Vitest green: `npm test -- --run src/features/trading/PortfolioRiskPanel.test.tsx` — 4 tests passed.
- Type check: `npm run typecheck` — passed.
- Changed-file ESLint: `npx eslint src/features/trading/PortfolioRiskPanel.tsx src/features/trading/PortfolioRiskPanel.test.tsx --report-unused-disable-directives --max-warnings 0` — passed.
- Full frontend lint: not clean because of 6 pre-existing warnings in unrelated files (`GlobalApiKeyButton.tsx`, `MarketStatusBadge.tsx`, `Screener.tsx`, `StrategyLab.tsx`). No warnings were reported for the Task 4 files.

## Concerns
- The reviewed response currently exposes the persisted HWM as `high_water_equity` but does not expose a separate HWM persistence/timestamp quality field; the dashboard therefore displays the authoritative HWM value without claiming persistence metadata.
- Existing unrelated working-tree changes were left untouched.

# Round 1 Fix Report

## Findings addressed
- Added `high_water_equity_persisted`, `high_water_equity_legacy_initialized`, and `equity_high_water_mark_at` to the server summary, API forwarding, desk persistence metadata, and TypeScript contract; the panel now renders HWM persistence/legacy status and timestamp beside drawdown.
- Normalized top-level and nested mark symbols, including missing, stale, missing-timestamp, and future marks. Mark quality always renders an explicit available/unavailable status and backend reasons.
- Added `role="alert"` to the blocking breach group while retaining separate warning/status rendering for data quality.
- Expanded typed quality interfaces and replaced `as never` fixture casts with a typed `riskSummary()` fixture helper.

## Round 1 files
- `api/paper_trading.py`
- `core/intraday/paper_trading.py`
- `core/intraday/portfolio_risk.py`
- `frontend/src/features/trading/PortfolioRiskPanel.tsx`
- `frontend/src/features/trading/PortfolioRiskPanel.test.tsx`
- `tests/test_portfolio_risk.py`

## Round 1 verification
- Focused Vitest: `npm test -- --run src/features/trading/PortfolioRiskPanel.test.tsx` — 7 tests passed.
- Frontend typecheck: `npm run typecheck` — passed.
- Changed-file ESLint — passed with `--max-warnings 0`.
- Backend Python compile check — passed.
- Backend risk-summary smoke check — passed.
- Full Python pytest was not runnable because the environment has no `pytest` module (`python3: No module named pytest`).

## Round 1 concerns
- Existing unrelated working-tree modifications remain untouched.
- Full frontend lint remains outside this fix scope and retains the previously reported unrelated warnings.

# Round 2 Fix Report

## Findings addressed
- Fresh paper desks now initialize `equity_high_water_mark_at` at creation before the first state save; reload retains it, and lower-equity updates leave the HWM timestamp unchanged.
- Risk summaries now emit `mark_data_quality.invalid_symbols` and the `invalid_current_price` reason for non-null NaN, zero, negative, or nonnumeric current prices, while preserving missing-symbol reporting.
- The dashboard contract and Mark quality section render invalid symbols and their backend reasons without changing the existing warning/breach behavior.

## Round 2 tests and verification
- TDD red run: the new invalid-mark UI assertion failed before implementation.
- Focused Vitest: `npm test -- --run src/features/trading/PortfolioRiskPanel.test.tsx` — 8 tests passed.
- Frontend typecheck: `npm run typecheck` — passed.
- Changed-file ESLint — passed with `--max-warnings 0`.
- Backend Python compile check — passed.
- Backend HWM reload and invalid-mark smoke checks — passed.
- Full Python pytest was not runnable because the environment has no `pytest` module (`python3: No module named pytest`).

## Round 2 concerns
- Existing unrelated working-tree modifications remain untouched.
- Full frontend lint retains the previously reported unrelated warnings.
