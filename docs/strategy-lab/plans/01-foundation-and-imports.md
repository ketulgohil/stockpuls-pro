# Strategy Lab Phase 1 remediation implementation plan

**Goal:** A private, reviewable manual import inbox in StockPulse Pro.
**Architecture:** One local SQLite database holds linked sources, jobs and original evidence, including bounded video bytes, atomically. A protected FastAPI router serves the React page. This avoids cross-store inconsistencies and any migration of trading state.
**Spec:** docs/strategy-lab/IMPLEMENTATION_TRACKER.md Phase 1 and approved remediation 1A–1D.

## Global Constraints

macOS first, Linux deferred. No network fetches of submitted URLs, extraction, execution or trading changes. Preserve Phase 0 standalone tools. Use Context7 for new library APIs. Test first, temporary roots only; never run old shared-directory tests. No stash/reset, unrelated edits or subagents. Commit by explicit paths only.

## Review Focus

HTML renamed as video; redirect links; concurrent duplicates; interruption before commit; cleanup of active or unrelated data.

### Task 1: Atomic manual imports

- [ ] Replace unsafe tests in tests/strategy_lab/test_{import,jobs,inbox}.py with offline failing tests. Verify malformed/empty/fake/oversized media, valid MP4 MOV AVI fixtures, symlinks, hostile URLs, restart/concurrent duplicates, retry after transient failure, interruption recovery, cleanup boundaries, permissions and reversible migration on disposable data.
- [ ] Replace scripts/strategy_lab_{import,jobs,inbox}.py as appropriate with core/strategy_lab modules; remove unsafe duplicate draft helpers and network/probe changes in scripts/strategy_lab_{video,probe}.py (restore Phase 0 behavior from 1265755). No external callers need draft CLI compatibility. Use existing imageio-ffmpeg with forced local demuxers, no network/external references, bounded decode and timeout. Document/install dependency separately if needed. Check real container/video, enforce 64 MiB before hashing. Strict HTTPS Instagram reel/p permalink only, strip tracking data, reject redirect inputs.
- [ ] Implement core.strategy_lab.Store(root: Path | None = None) with STRATEGY_LAB_DIR default ~/.stockpulse/strategy-lab outside git. Protect private permissions, symlinks, versioned migrations and rollback. SQLite transactions and unique keys, sequential validation, durable retryable transient failures with retained input; permanent validation failures raise LabError(code) with .code string. Expire only owned failed temporary evidence after 30 days; retain successful records. No recursive deletes. Implement references via add_reference(url: str), files via add_upload(filename: str, data: bytes), retry(id), get(id), list(), cleanup() -> int. Return dict records (list returns list of records) with id, kind ('reference'|'upload'), label, status ('ready'|'failed'|'cleaned'), created_at (ISO UTC), sha256 (nullable), size_bytes, error (nullable code), retryable (bool), evidence (list of safe metadata dicts). No private paths or bytes in records. Submissions/retry return record plus duplicate: bool.
- [ ] Verify `TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab` then commit scoped changes.

### Task 2: Protected inbox API

- [ ] Write tests/strategy_lab/test_api.py first with isolated router, auth, oversized streaming body, invalid inputs, duplicate and lifecycle assertions.
- [ ] Add api/strategy_lab.py and register in main.py. Use verify_api_key on all /api/strategy-lab routes. GET /sources, GET /sources/{id}, POST /references JSON {url}, POST /uploads?filename=... raw bytes capped 64 MiB while streaming, POST /sources/{id}/retry, POST /cleanup returns {count}. Return Task 1 Store results directly. Map errors to safe detail codes and statuses, keep blocking work off event loop.
- [ ] Verify focused tests and commit scoped files.

### Task 3: StockPulse inbox

- [ ] Write failing frontend/src/pages/StrategyLab.test.tsx for accessible UI and actual interactions including errors and duplicate feedback.
- [ ] Integrate frontend/src/pages/StrategyLab.tsx with frontend/src/App.tsx and frontend/src/config/navigation.ts and dedicated API helper if needed. Follow existing styles, authenticated API and Task 2 contract. Provide permission confirmation, reference-only notice, history, details with evidence, retry and confirmed cleanup. Handle missing auth, pending requests, errors, refresh and empty state.
- [ ] Run focused frontend tests, typecheck, lint and commit scoped files.

Coordinator verifies regressions, independent reviews and documentation before closing. Phase 2 needs separate approval.
