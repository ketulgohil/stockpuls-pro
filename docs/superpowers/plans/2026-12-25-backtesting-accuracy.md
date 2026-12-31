# Backtesting Accuracy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make the legacy RSI backtester’s price fallback and fee accounting consistent with account-level P&L and paper execution assumptions.

**Architecture:** Keep the existing backtest API and trade model, but enforce one missing-price policy: a trade cannot open or close without the required OHLC price. Include both entry and exit fees in trade-level net P&L, using the same fee assumption already applied to account capital. Add deterministic regression tests for reconciliation and repeated runs.

**Tech Stack:** Python, pytest, existing `core/backtest.py` and paper execution cost helpers.

**Spec:** R05 — Backtesting accuracy

## Global Constraints

- Do not substitute close for a missing open.
- Trade-level and account-level P&L must reconcile.
- Identical input data must produce reproducible results.
- Backtesting and paper execution must use consistent fee assumptions.
- Preserve existing uncommitted P0.1–P0.3 and R04 changes.

### Task 1: Fix RSI missing-price and fee accounting

**Files:**
- Modify: `core/backtest.py`
- Create or modify: `tests/test_backtest.py`

- [ ] Write failing tests for missing open behavior, entry-fee inclusion, account/trade P&L reconciliation, and deterministic repeated results.
- [ ] Run the focused tests and verify they fail for the existing fallback/accounting behavior.
- [ ] Implement the smallest fix in `core/backtest.py`.
- [ ] Run focused tests, relevant paper-execution tests, compile checks, and `git diff --check`.
- [ ] Commit the R05 changes.
