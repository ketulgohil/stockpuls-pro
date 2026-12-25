# R05 Task 1 Report

## Status
Implemented and verified.

## Scope
- Updated `core/backtest.py` RSI execution so pending orders execute only when a valid positive `Open` exists. Missing `Open` values and frames without an `Open` column no longer fall back to `Close`.
- Updated RSI closed-trade `pnl` to subtract both the stored entry fee and exit fee from gross P&L.
- Added `tests/test_backtest.py` covering missing-open behavior, entry/exit fee accounting, account/closed-trade reconciliation, and deterministic repeated runs.

## TDD evidence
- New focused tests were run against the existing implementation and failed for the intended behaviors: missing-open execution occurred, entry fee was omitted from `pnl`, and account equity did not reconcile with reported closed-trade P&L.
- After the minimal implementation change, focused tests passed.

## Verification
- `venv/bin/python -m pytest -q tests/test_backtest.py tests/test_daily_backtest.py tests/test_paper_trading_accounting.py tests/test_paper_trading.py`
  - Result: **33 passed**, 15 existing deprecation warnings.
- `venv/bin/python -m py_compile core/backtest.py tests/test_backtest.py`
  - Result: passed.
- `git diff --check`
  - Result: passed.

## Preservation
Only `core/backtest.py` and `tests/test_backtest.py` were staged for this task commit. Existing unrelated working-tree changes were left untouched.
