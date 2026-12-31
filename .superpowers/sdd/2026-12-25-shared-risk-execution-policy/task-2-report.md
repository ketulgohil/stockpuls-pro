# Task 2 Report: Intraday Paper Execution Policy

## Files changed

- `core/intraday/paper_trading.py`
  - Validates engine quotes through `core.execution_policy`.
  - Rejects caller price authority when an engine quote is present.
  - Uses shared adverse fills, fees, execution sizing, and exit accounting.
  - Keeps manual no-engine execution behavior intact.
- `core/intraday/paper_trial.py`
  - Replaces local fresh-quote validation with shared validation.
  - Uses shared sizing, fill, and transaction-cost calculations for automated
    entry, indicator exits, session exits, and simulation paths.
  - Preserves existing strategy, kill-switch, and persistence workflows.
- `tests/test_paper_trading.py`
  - Added engine-price-authority and stale-auto-quote regressions.
- `tests/test_paper_trial.py`
  - Added shared engine fill/fee regression and enriched quote fixtures with
    valid bid/ask data required by the shared contract.

## Commit

- `670ab00` — `feat: apply shared execution policy to intraday paper engines`

## Tests and results

- TDD red run:
  - `PYTHONPATH=. venv/bin/pytest -q tests/test_paper_trading.py tests/test_paper_trial.py -k 'execution_policy or quote or sizing or fee or slippage'`
  - Failed as expected: 2 new tests exposed caller-price authority and missing
    engine-aware auto-buy integration.
- Focused green run:
  - `PYTHONPATH=. venv/bin/pytest -q tests/test_execution_policy.py tests/test_shared_execution_policy.py tests/test_paper_trading.py -k 'execution_policy or quote or sizing or fee or slippage'`
  - **22 passed, 4 deselected**
- Intraday focused regressions:
  - **4 passed**
- `venv/bin/python -m py_compile core/intraday/paper_trading.py core/intraday/paper_trial.py`
  - Passed.
- `git diff --check`
  - Passed.

## Concerns

- The full `tests/test_paper_trading.py tests/test_paper_trial.py` run has
  three failures in pre-existing strategy-eligibility/baseline-mode behavior
  (`test_trial_observes_budget_and_exits_even_when_paused`,
  `test_new_rules_default_to_shadow_and_baselines_are_live`, and
  `test_strategy_modes_persist_and_reject_bad_values`). These are unrelated to
  quote/fill policy and involve existing validation/approval changes already
  present in the working tree.
- The commit intentionally touched only the four Task 2 files; unrelated
  working-tree modifications remain uncommitted.

## Round 1 fixes

- Fixed session-exit ordering so exits initialize and use the current-session
  tape/quote context, never `None` or a stale prior tape.
- Prevented transaction-cost double counting by passing raw reference prices to
  `calculate_transaction_costs`; already-slipped fills are no longer slipped
  again, and simulation net P&L uses one fee/slippage calculation.
- Unified explicit `slippage_bps` precedence across trial entry, exit, sizing,
  and simulation paths.
- Validated `update_mtm` execution quotes; malformed caller marks may update no
  fill and cannot trigger a stop/target execution.
- Added identical sizing coverage between paper auto-buy and shared policy,
  plus regressions for stale tape, unvalidated MTM, explicit slippage override,
  and cost accounting.

### Round 1 verification

- Focused round-1 tests: **6 passed**.
- Full intraday files: **16 passed, 3 pre-existing strategy-eligibility
  failures** (same three failures listed above).
- `venv/bin/python -m py_compile core/intraday/paper_trading.py
  core/intraday/paper_trial.py`: passed.
- `git diff --check`: passed.

## Round 2 fixes

- Session exits now require a fresh, validated current quote. Missing or stale
  quotes defer the exit without falling back to stored `current_price`; valid
  quotes are fetched even when the scan is outside an active session window.
- Added a cross-engine sizing regression that runs actual `PaperTrialDesk`
  entry sizing and `PaperTradingDesk` auto-buy sizing against the same quote,
  stop, capital, and risk inputs.

### Round 2 verification

- TDD red run: the new stale/no-quote exit regression failed before the guard
  was added.
- Round 2 focused tests: **6 passed**.
- Full intraday files: **18 passed, 3 pre-existing strategy-eligibility
  failures** (the same baseline-mode failures listed above).
- `venv/bin/python -m py_compile core/intraday/paper_trading.py
  core/intraday/paper_trial.py`: passed.
- `git diff --check`: passed.
