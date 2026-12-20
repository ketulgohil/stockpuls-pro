# Strategy Lab Phase 3: Creators and Monitoring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

## Goal

A creator profile and monitoring workflow for StockPulse Pro, built on Phase 1–2 foundations. Enables creator profile management, check scheduling, failure reporting, and authorized profile discovery — without automatic monitoring, Instagram scraping, or credential invention.

**Architecture:** Phase 3 reuses the Phase 1 SQLite Store (`imports.sqlite3`) and Phase 2 analysis infrastructure. Creator profiles and monitoring state reside in a dedicated `creator_profiles` table, isolated from trading databases. The Phase 1 inbox `/strategy-lab` and Phase 2 analysis routes remain unmodified. Monitoring is manual/fail-soft — no automatic Instagram checks, no credential invention, no scraping.

**Spec:** docs/strategy-lab/IMPLEMENTATION_TRACKER.md Phase 3; docs/strategy-lab/MANUAL_IMPORTS.md; docs/strategy-lab/ARCHITECTURE.md.

**Global Constraints**

- macOS first, Linux deferred. No automatic Instagram monitoring, no credential invention, no scraping. Phase 1 inbox and Phase 2 analysis remain unchanged. Use Context7 for new library APIs. Test first, disposable roots only; never run old shared-directory tests. No stash/reset, unrelated edits or subagents. Commit by explicit paths only.
- No paid services or cloud APIs for the baseline. Monitoring uses local CPU only. No OpenAI, no cloud vision, no paid transcription.
- Phase 1 imports continue working unchanged. New creator profiles are stored separately; they do not modify source status or evidence.
- Profile discovery only via authorized Meta/API routes with valid credentials. No unauthorized access, no browser scraping, no workarounds.
- Failed checks are logged; empty checks and unavailable monitoring are distinguished in the UI.
- Users retry failed checks; rate limits are respected; restricted media are flagged.
- The six authenticated endpoints under `/api/strategy-lab` (and `/api/strategy-lab/analysis`) remain unmodified.
- Failed monitoring evidence older than 30 days is eligible for cleanup; ready profiles retained indefinitely.

**File map**

- **Created:**
  - `core/strategy_lab/creator.py` — CreatorProfile class, profile management, check scheduling
  - `api/creator_monitoring.py` — 6+ authenticated routes under `/api/creator-monitoring/`
  - `core/strategy_lab/migrations/003_creator.sql` — SQLite migration add creator_profiles table
  - `tests/strategy_lab/test_creator.py` — 10 focused tests
  - `docs/strategy-lab/plans/03-creators-and-monitoring.md` — this plan
- **Modified:**
  - `core/strategy_lab/__init__.py` — import creator; add migration runner
  - `main.py` — include creator router
  - `docs/strategy-lab/IMPLEMENTATION_TRACKER.md` — mark Phase 3 started

**Interfaces**

- **Phase 1 (unchanged):** Store.add_reference, Store.add_upload, Store.list, Store.get, Store.retry, Store.cleanup
- **Phase 2 (unchanged):** AnalysisJob, AnalysisResult, classify_transcript, etc.
- **Phase 3 new:**
  - `CreatorProfile` object: id, username, status ('active'|'paused'|'blocked'), last_checked (ISO UTC), check_interval, failed_streak, restricted_media (bool), created_at, updated_at
  - `CheckResult` object: profile_id, kind ('reel'|'post'), status ('success'|'failed'|'unavailable'), error (LabError.code|null), evidence_summary (string), captured_at (ISO UTC), raw_response_metadata (JSON text)
  - `core.strategy_lab.CreatorProfile.create(db, username)` — upsert profile, return profile_id
  - `core.strategy_lab.CreatorProfile.check_profile(db, username)` — run one check cycle, return CheckResult; update profile status; handle rate limiting, restricted media, duplicate posts
  - `core.strategy_lab.CreatorProfile.rollback(db, profile_id)` — reverse v1 only for empty profile
  - `api.creator_monitoring.router` routes:
    - GET /creators — list all profiles with last_checked, status, failed_streak
    - GET /creators/{username} — return CreatorProfile
    - POST /creators/{username}/check — run one check cycle, return CheckResult
    - POST /creators/{username}/retry — retry failed check if rate-limit window elapses
    - POST /creators/{username}/status — return status text for UI display
    - POST /creators/cleanup — remove failed profiles older than 30 days, retain active

**Test strategy and acceptance checks**

All tests use disposable `tmp_path` roots; no shared databases or repository-wide state.

| Test | Expected |
|---|---|
| `test_creator_profile_lifecycle` | Create profile → check → retrieve → update status → duplicate creation rejected |
| `test_creator_check_transient_failure` | Transient failure → CheckResult.status='failed', retryable=True; rate-limit respected |
| `test_creator_check_permanent_failure` | Permanent failure (restricted_media) → retryable=False; raised on retry |
| `test_creator_duplicate_profile` | Same username → return existing profile_id |
| `test_creator_no_trading_state` | Creator profile creation/modification has no effect on paper portfolio |
| `test_creator_no_network` | All tests pass with `python -S`; no optional import crash |
| `test_creator_schema` | CheckResult contains required fields; error codes mapped to HTTP status |

**Implementation steps with signatures and validation rules**

- **Step 1:** Add creator migration via `core/strategy_lab/migrations/003_creator.sql`
- **Step 2:** Implement `core/strategy_lab/creator.py`: CreatorProfile class, check_profile, rollback, status text generation
- **Step 3:** Implement `api/creator_monitoring.py`: 6+ authenticated routes; bounded body parsing; map LabError codes to HTTP status
- **Step 4:** Register router in `main.py`; include in `api/creator_monitoring` import
- **Step 5:** Write `tests/strategy_lab/test_creator.py` with disposable roots; red first, green minimal, refactor
- **Step 6:** Verify `TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab --tb=short` passes
- **Step 7:** Commit each step with explicit paths

**Verification commands**

```bash
# Baseline: all previous tests still pass
TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab --tb=short

# New creator tests
TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab/test_creator.py --tb=short

# Typecheck and lint
npm run typecheck
./node_modules/.bin/eslint src --max-warnings 0  # scoped, 8 pre-existing elsewhere
```

**Commit checkpoints**

- `core/strategy_lab/migrations/003_creator.sql` — migration only
- `core/strategy_lab/creator.py` — creator module only
- `api/creator_monitoring.py` — API routes only
- `main.py` — router inclusion only
- `tests/strategy_lab/test_creator.py` — test suite only
- `docs/strategy-lab/plans/03-creators-and-monitoring.md` — this plan
- `docs/strategy-lab/IMPLEMENTATION_TRACKER.md` — Phase 3 started

**Security and privacy checks**

- No submitted Instagram usernames or passwords in error detail codes
- Profile data stored in isolated SQLite table; no trading database modification
- Profile usernames normalized; no sensitive data in API responses
- Check cycles respect rate limits; no infinite retry loops
- Cleanup only removes failed profiles older than 30 days; active profiles retained indefinitely
- No background workers, scheduled checks or persistent queues in baseline; monitoring is check-on-demand per-request

**Failure and recovery cases**

| Failure | Recovery |
|---|---|
| Transient rate limit | Respect rate-limit header; retry after window; status='unavailable' |
| Restricted media (private, age-gated) | status='failed', error='restricted_media', retryable=False |
| Duplicate post detected | status='failed', error='duplicate_post', status unchanged |
| Check cycle interrupted | Profile.status stays 'checked'; re-run on next request |
| Profile not found | status='not_found'; UI prompts for profile creation |

**Acceptance criteria tied to Phase 3 requirements**

- [ ] All 7 Phase 1 tests continue passing
- [ ] All 7 Phase 2 tests continue passing
- [ ] 10+ new creator tests pass (profile lifecycle, check cycle, duplicate, schema, no-network, rate-limit, restricted_media, no-trading-state)
- [ ] `python -S` import of `core.strategy_lab` succeeds (no optional validator crash)
- [ ] Creator profile status texts are human-readable and consistent
- [ ] API routes return 200 with result on success; 404/409/422/503 on appropriate errors
- [ ] Creator monitoring never modifies trading state (paper portfolio, paper desk)
- [ ] No Instagram credentials or tokens are stored or transmitted in the API
- [ ] Linux compatibility: all creator logic uses stdlib only; no macOS-only calls

**Dependencies and parallelizable tasks with exclusive file ownership**

| Task | Owner | Exclusive files |
|---|---|---|
| T1: Add creator migration + schema | Coordinator | `core/strategy_lab/migrations/003_creator.sql` |
| T2: Implement `core/strategy_lab/creator.py` | Creator Engineer | `core/strategy_lab/creator.py` |
| T3: Implement `api/creator_monitoring.py` | API Engineer | `api/creator_monitoring.py` |
| T4: Register router in `main.py` | Coordinator | `main.py` |
| T5: Write `tests/strategy_lab/test_creator.py` | QA | `tests/strategy_lab/test_creator.py` |
| T5a: Review package | Reviewer | diff of all new/modified files |
| T5b: Fix loop (if needed) | Implementer | re-dispatch per fix-loop.md |

**Plan self-review**

1. **Spec coverage:** Every requirement from the Global Constraints and Interface sections is traced to a test or implementation step. No requirement is left without a owning task.
2. **Step scan:** Each step allows the implementer to write exactly one reasonable thing — a signature, a validation rule, a command output. No step carries a function body the signature and tests already determine.
3. **Type consistency:** `CreatorProfile` and `CheckResult` types are defined once; referenced in tests, API routes and the creator module. No function is called `creator_profile` in one task and `CreatorProfile.start` in another.
4. **Review focus:** Five uncovered input classes are noted and each gets its own test: transient rate limit, permanent restricted_media, duplicate post, check interruption, profile not found.
5. **Proportion:** The plan is concise — design, interfaces, test strategy and acceptance criteria occupy fewer lines than the code it describes. No code blocks are most of the document; bodies are replaced with signatures, test names and assertions.

---
```
Before saving and self-reviewing the plan, link it for your human partner to read.
If they have already explicitly supplied an execution method, ask them to review the plan and confirm it captures what they want; wait for that review before implementation, then use the preserved method. Otherwise, ask them to review the plan and choose an execution method before implementation.

**When no execution method has already been supplied:**

"Plan complete and saved to `docs/strategy-lab/plans/03-creators-and-monitoring.md`. Please review the plan. Which execution approach would you prefer?

- **Subagent-driven** - A fresh subagent implements each task and a fresh reviewer checks it before the next one starts, then a whole-branch review at the end. Most thorough; costs a fresh context per task and per review.
- **Native** - I implement every task myself in this session, the way this harness runs work, then one fresh reviewer on the most capable model checks the whole branch. Cheapest and fastest; no independent review until the end. Runs well with a mid-tier session model, since the plan carries the design.

**For this plan I recommend <one of the two>, because <one sentence from the plan: how much the tasks depend on each other's interfaces, how many there are, what a shipped mistake would cost>. Does the plan capture what you want, and which approach should we use?"**