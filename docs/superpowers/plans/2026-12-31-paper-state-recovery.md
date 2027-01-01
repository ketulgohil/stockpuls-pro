# Paper State Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Never represent an unavailable paper account as an empty account; show only validated committed snapshots during outages and keep execution blocked.

**Architecture:** Keep PostgreSQL as execution authority. Introduce an account-scoped, atomic, versioned read-only snapshot separate from legacy JSON caches; expose explicit availability in API responses; make UI distinguish stale/unavailable from fresh empty; retry authoritative reads with a bounded backoff without clearing suspension.

**Tech Stack:** FastAPI, PostgreSQL, React, pytest, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-31-paper-state-recovery-design.md` and the supplied P0 brief.

## Global Constraints

- No production access, migrations, restore, reset, suspension clearing, merge or deployment.
- Redis is optional; neither Redis nor JSON may authorize a paper mutation.
- Legacy JSON without verifiable identity/generation never silently becomes current state.
- Manual and auto-trial ledgers stay isolated; no real-money execution.

## Review Focus

- Restart with Neon down and no verified snapshot: unavailable, not zero positions.
- Corrupt or prior-generation snapshot: unavailable, never imported.
- Concurrent snapshot writes: older revision cannot replace newer.
- Reconnect with unchanged revision zero: fresh authority read still wins; suspension remains.
- Stale response and UI: visibly stale with all execution controls disabled.

---

### Task 1: Reproduce outage and secure snapshot contract

**Files:** `tests/test_paper_state_recovery.py`, `core/paper_read_snapshot.py`, `core/state_store.py`, `core/intraday/paper_trial.py`, `core/paper_trading_repo.py`.

**Interfaces:** `read_verified_snapshot(account_id, path) -> dict | None`; `write_verified_snapshot(account_id, path, payload, revision, generation) -> bool` (both read-only for execution).

- [ ] Write failing tests for restart/outage empty-200, valid/missing/corrupt/prior-generation snapshots, file-write failure and revision ordering.
- [ ] Run focused tests and confirm failures.
- [ ] Implement atomic post-commit snapshot and validation; preserve legacy caches.
- [ ] Run focused tests and existing paper safety suites.

### Task 2: Read-only API and bounded reconnect

**Files:** `api/paper_trading.py`, `api/upstox_trading.py`, `core/intraday/paper_trial.py`, `core/paper_trading_repo.py`, `tests/test_paper_state_recovery.py`.

**Interfaces:** API availability metadata `data_status`, `data_source`, `last_successful_sync_at`, `snapshot_at`, `execution_suspended`, `suspension_reason`, `requires_reconciliation`.

- [ ] Write failing tests for healthy Redis on/off, stale read, unavailable response, no mutation from read and automatic reconnect without execution resume.
- [ ] Run tests and confirm failures.
- [ ] Read authority with bounded backoff on outage; use verified snapshot for display only; keep deny marker and approvals intact.
- [ ] Run focused tests and existing paper safety suites.

### Task 3: Frontend visibility and recovery checklist

**Files:** `frontend/src/pages/Dashboard.tsx`, paper-trading pages/components, `frontend/src/features/trading/paperAutoTrial.ts`, corresponding Vitest tests, `docs/redis-operations.md` or dedicated recovery checklist.

- [ ] Write failing UI tests for fresh empty vs stale vs unavailable and disabled mutation controls.
- [ ] Run tests and confirm failures.
- [ ] Render explicit stale/unavailable states and timestamps; preserve last verified view on transient errors.
- [ ] Document read-only checks for `data_json:paper_auto_trial`, `data_json:paper_trading_portfolio`, `paper_account:manual_desk`, ledger, execution control and persistent files; separate any owner-approved data recovery.
- [ ] Run full backend/frontend suites, typecheck, lint, diff check; review impact and commit to hotfix branch, prepare PR without merge/deploy.
