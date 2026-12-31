# Shared Risk and Execution Policy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Strategy Lab, automated trial, and intraday paper trading use one server-authoritative quote, sizing, fee, and slippage contract.

**Architecture:** Add a pure `core/execution_policy.py` module with shared quote validation, fill-price, transaction-cost, and risk-sizing functions. Adapt each engine to call those functions at its execution boundary; keep each engine’s existing storage and approval workflows intact.

**Tech Stack:** Python, pytest, existing `core.intraday.risk_engine` helpers, SQLite-backed Strategy Lab paper execution, JSON-backed intraday paper execution.

**Spec:** R04 — Shared risk and execution policy

## Global Constraints

- Client-provided prices must not be authoritative for simulated execution.
- Quote freshness, bid/ask validity, and volume validity must be checked consistently.
- Position sizing must use the shared policy.
- Fee and slippage calculations must use the shared policy.
- Risk-reducing exits remain executable where the existing engine permits them.
- Existing P0.1/P0.2/P0.3 changes and unrelated working-tree changes must be preserved.

## Review Focus

- A stale, future-dated, malformed, zero-volume, or crossed quote must be rejected consistently by every engine. Test in the shared policy fixture suite.
- A buy must use the server quote-derived fill, not a caller-supplied price. Test each engine’s buy boundary.
- A sell must use the server quote-derived adverse fill and shared fees. Test each engine’s exit boundary.
- Sizing must account for stop risk, exposure, utilization, cash, fees, and slippage without exceeding available capital. Test with identical capital and stop inputs across engines.
- Existing engine-specific persistence/idempotency and approval gates must remain intact. Run each engine’s existing regression suite after adaptation.

---

### Task 1: Define the shared execution-policy contract

**Files:**
- Create: `core/execution_policy.py`
- Create: `tests/test_execution_policy.py`

**Interfaces:**
- Produces `validate_quote(quote, now, max_age_seconds) -> dict`
- Produces `calculate_fill_price(reference_price, side, slippage_bps) -> float`
- Produces `calculate_transaction_costs(entry_price, exit_price, quantity, fee_bps, slippage_bps) -> dict`
- Produces `calculate_execution_size(available_cash, total_capital, entry_price, stop_loss, risk_config, current_invested=0.0) -> dict`
- Produces `ExecutionPolicyError` for invalid quote or execution inputs.

- [ ] **Step 1: Write failing shared-policy tests**
  - Test fresh valid quote acceptance.
  - Test stale, future, malformed, negative-volume, and crossed-bid/ask rejection.
  - Test buy slippage increases and sell slippage decreases the reference price.
  - Test fee/slippage outputs are identical for the same inputs.
  - Test sizing never exceeds cash, exposure, utilization, or risk budget.

- [ ] **Step 2: Run the tests and verify they fail for missing shared functions**

  Run: `PYTHONPATH=. venv/bin/pytest -q tests/test_execution_policy.py`

- [ ] **Step 3: Implement the pure policy functions**
  - Normalize timestamps through the existing ISO/date conventions.
  - Treat `max_age_seconds` as a hard upper bound and reject future quotes.
  - Use adverse-side slippage: buy higher, sell lower.
  - Delegate sizing math to the existing risk-engine semantics where possible, with one shared cost callback.

- [ ] **Step 4: Run the shared-policy tests and verify they pass**

- [ ] **Step 5: Run `python3 -m py_compile core/execution_policy.py` and `git diff --check`**

### Task 2: Apply the contract to automated intraday paper trading

**Files:**
- Modify: `core/intraday/paper_trading.py`
- Modify: `core/intraday/paper_trial.py`
- Modify: `tests/test_paper_trading.py`
- Modify: `tests/test_paper_trial.py`

**Interfaces:**
- Consumes the policy functions from Task 1.
- `PaperTradingDesk.execute_buy()` derives price from a validated engine quote when an engine is supplied; caller price is metadata/request context only.
- Automated trial entry and exit paths use the same quote validation, fill-price, cost, and sizing functions.

- [ ] **Step 1: Add failing tests for manual/automatic intraday execution**
  - `PaperTradingDesk.execute_buy()` rejects a supplied price that disagrees with the validated engine quote.
  - Auto-buy rejects stale/crossed/invalid quotes.
  - Auto-buy and trial entry produce the same quantity for identical policy inputs.
  - Trial buy and sell fills use shared slippage and fees.
  - Existing session-exit and stop/target behavior remains available.

- [ ] **Step 2: Run the new tests and verify they fail at the current divergent paths**

  Run: `PYTHONPATH=. venv/bin/pytest -q tests/test_paper_trading.py tests/test_paper_trial.py -k 'execution_policy or quote or sizing or fee or slippage'`

- [ ] **Step 3: Adapt `PaperTradingDesk`**
  - Validate the engine quote before using it.
  - Reject client price authority when a quote context exists.
  - Apply shared buy/sell fill prices and transaction costs to cash and realized P&L.
  - Preserve explicit manual execution only where no engine quote is available and existing callers intentionally use manual mode.

- [ ] **Step 4: Adapt `PaperTrialDesk`**
  - Replace `_fresh_quotes` validation with the shared quote validator while retaining symbol normalization.
  - Replace direct sizing and ad hoc cost calculations at entry/exit boundaries with shared policy calls.
  - Keep strategy eligibility, revocation, and risk checks unchanged except for the shared execution inputs.

- [ ] **Step 5: Run both intraday test files and verify they pass**

### Task 3: Apply the contract to Strategy Lab paper orders

**Files:**
- Modify: `core/strategy_lab/paper.py`
- Modify: `tests/test_strategy_execution_eligibility.py`
- Modify: `tests/test_validation_artifacts.py`
- Add or modify: `tests/test_strategy_lab_paper_execution_policy.py`

**Interfaces:**
- Consumes the policy functions from Task 1.
- `execute_paper_order()` accepts quote context but derives the fill from the validated server quote; the incoming `price` cannot override it.
- Existing account risk limits remain the source of configuration, translated into the shared policy input shape.

- [ ] **Step 1: Add failing Strategy Lab policy tests**
  - A stale or crossed quote creates a rejected order.
  - A caller-supplied price differing from the quote is not used for the filled order.
  - Buy and sell fills use the same shared bps semantics as the intraday engines.
  - Risk sizing/limits reject orders that exceed shared cash or exposure calculations.
  - Idempotent duplicate execution still returns the original order.

- [ ] **Step 2: Run the new Strategy Lab tests and verify they fail**

  Run: `PYTHONPATH=. venv/bin/pytest -q tests/test_strategy_lab_paper_execution_policy.py`

- [ ] **Step 3: Adapt `execute_paper_order()`**
  - Validate quote time and quote fields before execution.
  - Resolve the authoritative reference price from quote data, not the caller’s `price`.
  - Use shared fill and cost calculations for both buy and sell.
  - Preserve approval, pause, expiry, idempotency, and database transaction behavior.

- [ ] **Step 4: Run Strategy Lab paper and eligibility tests**

  Run: `PYTHONPATH=. venv/bin/pytest -q tests/test_strategy_lab_paper_execution_policy.py tests/test_strategy_execution_eligibility.py tests/test_validation_artifacts.py`

### Task 4: Run the cross-engine fixture suite and refactor only after green

**Files:**
- Modify: `tests/test_execution_policy.py`
- Modify: `tests/test_paper_trading.py`
- Modify: `tests/test_paper_trial.py`
- Modify: `tests/test_strategy_lab_paper_execution_policy.py`

- [ ] **Step 1: Create shared parameterized fixtures**
  - One valid quote.
  - One stale quote.
  - One future quote.
  - One crossed quote.
  - One invalid-volume quote.
  - One identical buy/sell sizing scenario.

- [ ] **Step 2: Run the full relevant suite**

  Run: `PYTHONPATH=. venv/bin/pytest -q tests/test_execution_policy.py tests/test_paper_trading.py tests/test_paper_trial.py tests/test_strategy_lab_paper_execution_policy.py tests/test_strategy_execution_eligibility.py tests/test_validation_artifacts.py`

- [ ] **Step 3: Run repository verification**

  Run: `PYTHONPATH=. venv/bin/pytest -q`

  Expected: all project tests pass; any pre-existing unrelated collection failure is reported explicitly.

- [ ] **Step 4: Run `python3 -m py_compile` on modified Python files and `git diff --check`**

- [ ] **Step 5: Review the final diff for client-price trust, fee/slippage consistency, and preservation of existing uncommitted work**
