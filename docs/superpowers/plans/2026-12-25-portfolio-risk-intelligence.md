# Portfolio Risk Intelligence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete R11 by making portfolio risk snapshots persistent, data-quality aware, correlation-aware, and enforceable by the existing automated pre-trade gate.

**Architecture:** Keep `compute_portfolio_risk_summary()` as the single pure risk-summary calculator. Persist only account HWM metadata in each desk’s existing state, provide server-owned sector/return inputs at the API boundary, and pass validated summary breaches into `validate_risk_checks()` without changing exit behavior.

**Tech Stack:** Python, pytest, FastAPI, existing JSON-backed intraday desks, React/TypeScript, TanStack Query, Vitest, React Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-25-portfolio-risk-intelligence-design.md`

## Global Constraints

- Risk calculations remain server-authoritative.
- Missing/stale marks, missing sectors, and insufficient correlation samples are explicit flags; they do not become synthetic values.
- A risk breach blocks new automated entries only through the existing `validate_risk_checks()` path.
- Exit and risk-reducing paths remain unchanged.
- Manual and automated paper accounts remain isolated.
- Do not replace `core.intraday.risk_engine` or the existing risk API.

## Review Focus

- Legacy state has no HWM: initialize once, persist it, and never reduce it.
- A missing or stale mark must be visible as unavailable/stale rather than silently treated as live.
- Unknown sector mappings must be explicit and must not be inferred from symbol names.
- Return series with mismatched timestamps/lengths or insufficient observations must not produce correlation values.
- A portfolio breach must block a new automated entry but must not block a risk-reducing exit.

---

### Task 1: Make portfolio risk calculations data-quality and correlation aware

**Files:**
- Modify: `core/intraday/portfolio_risk.py`
- Modify: `tests/test_portfolio_risk.py`

**Interfaces:**
- Preserve `compute_portfolio_risk_summary(...)`.
- Add optional inputs `mark_freshness_seconds`, `correlation_returns`, `correlation_min_observations`, and `now`.
- Produce `stale_marks`, `mark_data_quality`, `sector_data_quality`, `correlation`, and `portfolio_data_quality` fields.
- Add `compute_pairwise_correlations(returns_by_symbol, min_observations=10)` returning deterministic pair records with symbols, correlation, and observation count.

- [ ] Write failing unit tests for stale timestamps, missing timestamps, unknown sectors, synchronized correlation, mismatched return observations, and insufficient samples.
- [ ] Run the focused tests and confirm the new assertions fail for the current summary contract.
- [ ] Implement finite/positive mark validation plus timestamp freshness classification without inventing a live price.
- [ ] Implement server-side pairwise correlation aggregation over synchronized valid return observations.
- [ ] Add explicit data-quality status fields while preserving existing numeric summary fields.
- [ ] Run `pytest tests/test_portfolio_risk.py -q` and confirm all tests pass.
- [ ] Run `python3 -m py_compile core/intraday/portfolio_risk.py` and `git diff --check`.
- [ ] Commit as `add data-quality and correlation portfolio risk`.

### Task 2: Persist HWM and provide authoritative risk-summary inputs

**Files:**
- Modify: `core/intraday/paper_trial.py`
- Modify: `core/intraday/paper_trading.py`
- Modify: `api/paper_trading.py`
- Modify: `tests/test_portfolio_risk.py`
- Modify or create: `tests/test_paper_trial.py`
- Modify or create: `tests/test_paper_trading.py`

**Interfaces:**
- Persist `equity_high_water_mark` and `equity_high_water_mark_at` in both desk state files.
- Update HWM only from authoritative account equity updates using `max(previous, current_equity, initial_capital)`.
- Expose server-owned sector mappings and optional synchronized return observations through one API/config helper; do not accept them from the browser.
- `/api/paper/risk-summary` passes persisted HWM, server-owned sector mappings, current quote timestamps, and return observations to `compute_portfolio_risk_summary`.

- [ ] Write failing tests for HWM initialization, persistence across reload, monotonic updates, and separate manual/automated values.
- [ ] Write a failing endpoint test proving `/risk-summary` forwards HWM, sector map, and correlation inputs to the calculator.
- [ ] Run the focused tests and confirm they fail because the state and endpoint currently omit those inputs.
- [ ] Implement minimal state fields and update points in both desks’ existing load/save paths.
- [ ] Implement a server-owned mapping loader with an empty/default mapping that leaves symbols explicitly `UNKNOWN`; do not infer sectors.
- [ ] Pass fresh quote metadata and available synchronized returns from the existing server-side desk/engine state.
- [ ] Run focused desk and endpoint tests plus `tests/test_portfolio_risk.py`.
- [ ] Run compile and diff checks.
- [ ] Commit as `persist portfolio risk high water marks`.

### Task 3: Connect portfolio breaches to the automated pre-trade gate

**Files:**
- Modify: `core/intraday/risk_engine.py`
- Modify: `core/intraday/paper_trial.py`
- Modify: `tests/test_paper_trial.py`
- Create: `tests/test_risk_engine.py`

**Interfaces:**
- Extend `validate_risk_checks(..., portfolio_breaches: Optional[List[str]] = None)`.
- Add a `portfolio_limits` check record that fails when validated breach codes are present and includes those codes in `failed_checks`/`rejection_reason`.
- `PaperTrialDesk._scan_entries()` computes the current summary and passes only its validated `limit_breaches` into the existing gate.

- [ ] Write failing tests proving a utilization/instrument/drawdown portfolio breach blocks a new automated entry with a machine-readable reason.
- [ ] Write a failing regression test proving an existing risk-reducing exit still executes while the breach is active.
- [ ] Run the focused tests and confirm they fail before the gate integration.
- [ ] Add the optional portfolio-breach check without changing existing checks or kill-switch semantics.
- [ ] Invoke the summary at the entry boundary using the same cash, positions, marks, HWM, and risk config as the endpoint.
- [ ] Preserve shadow-mode recording and existing approval/idempotency behavior.
- [ ] Run the full paper-trial and risk-engine suites.
- [ ] Run compile and diff checks.
- [ ] Commit as `enforce portfolio risk breaches before entries`.

### Task 4: Expose the completed risk intelligence in the dashboard

**Files:**
- Modify: `frontend/src/features/trading/PortfolioRiskPanel.tsx`
- Modify: `frontend/src/features/trading/PortfolioRiskPanel.test.tsx`

**Interfaces:**
- Extend `PortfolioRiskSummary` for HWM persistence/data quality, stale marks, sector status, and correlation output.
- Keep the existing account selector and `/paper/risk-summary` query.

- [ ] Write failing component tests for HWM/drawdown status, stale/missing current-price warnings, unknown sectors, correlation availability, and breach badges.
- [ ] Run the focused Vitest test and confirm the new assertions fail.
- [ ] Add compact accessible sections for mark quality, sector exposure, and correlation; distinguish warnings from blocking breaches.
- [ ] Render unavailable correlation as an explicit status rather than an empty or fabricated value.
- [ ] Run the component test and existing frontend type/lint checks.
- [ ] Commit as `display portfolio risk data quality`.

### Task 5: Full verification and regression review

**Files:**
- No production files unless verification reveals a defect.

- [ ] Run `pytest tests/test_portfolio_risk.py tests/test_paper_trial.py tests/test_paper_trading.py tests/test_risk_engine.py -q`.
- [ ] Run the repository’s frontend test/typecheck command for the changed component.
- [ ] Run `python3 -m py_compile` on all changed Python files.
- [ ] Run `git diff --check`.
- [ ] Review the final diff for account isolation, server authority, and unchanged exit behavior.
- [ ] Record any unrelated pre-existing failures by exact test name; do not hide them.
