# Strategy Lab Phase 2: Analysis and Review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

## Goal

A local, private analysis and review workflow built on imported Phase 1 sources. Process imported video or reference sources through transcription, OCR, settings extraction, classification, and human review — saving reviewed candidates as records for later phases without executing trades, running backtesting, or enabling automatic monitoring.

## Architecture

Phase 2 reuses the Phase 1 SQLite Store (`imports.sqlite3`) for source/job/evidence records. New tables `analysis_jobs`, `transcripts`, `frames`, `candidates` hold processing state and results. Analysis runs as durable jobs with serialized SQLite transactions; each job produces one candidate record. Raw model output, corrected human input and confidence remain separate columns. The Phase 1 inbox `/strategy-lab` continues working unchanged.

**Spec:** docs/strategy-lab/IMPLEMENTATION_TRACKER.md Phase 2; docs/strategy-lab/INDICATOR_RESEARCH.md; docs/strategy-lab/MANUAL_IMPORTS.md.

## Global Constraints

- macOS first, Linux deferred. No network fetches of submitted URLs, extraction, execution or trading changes. Preserve Phase 1 inbox and SQLite Store. Use Context7 for new library APIs. Test first, disposable roots only; never run old shared-directory tests. No stash/reset, unrelated edits or subagents. Commit by explicit paths only.
- No paid services or cloud APIs for the baseline. Analysis uses local CPU: FFmpeg, Whisper, Tesseract (optional). No OpenAI, no cloud vision, no paid transcription.
- Phase 1 imports continue working unchanged. New analysis jobs are created from existing `sources` kind='upload' or kind='reference' records; they do not modify source status or evidence.
- Analysis output is schema-validated against a fixed JSON structure; raw model output is retained in a separate column.
- Sensitive URLs, credentials and media are excluded from logs, API responses and Git. Filenames can appear in server access logs; use non-sensitive names.
- Users retry failed analysis without creating duplicate jobs. Permanent failure verdicts persist across resubmissions; transient failures are retryable.
- The six authenticated endpoints under `/api/strategy-lab` (GET /sources, GET /sources/{id}, POST /references, POST /uploads, POST /sources/{id}/retry, POST /cleanup) remain unmodified.
- Failed analysis evidence older than 30 days is eligible for cleanup; ready analysis is retained indefinitely.

## File map

### Created:

- `core/strategy_lab/analysis.py` — AnalysisJob class, schema, decode, classify, persist
- `api/strategy_lab_analysis.py` — 6 new routes under `/api/strategy-lab/analysis` (authenticated)
- `core/strategy_lab/migrations/002_analysis.sql` — SQLite migration add analysis tables
- `tests/strategy_lab/test_analysis.py` — 15 focused tests
- `docs/strategy-lab/plans/02-analysis-and-review.md` — this plan

### Modified:

- `core/strategy_lab/__init__.py` — import analysis; add migration runner
- `api/strategy_lab.py` — register analysis router
- `main.py` — include analysis router
- `docs/strategy-lab/IMPLEMENTATION_TRACKER.md` — mark Phase 2 started

## Interfaces

### Phase 1 (unchanged):

- `Store.add_reference`, `Store.add_upload`, `Store.list`, `Store.get`, `Store.retry`, `Store.cleanup`

### Phase 2 new:

- `AnalysisJob` object: id, source_id, status ('queued'|'running'|'completed'|'failed'|'cleaned'), kind ('transcript'|'frames'|'classification'|'full'), created_at, updated_at, error, retryable
- `AnalysisResult` object: job_id, candidate_id, kind, status ('pending'|'review'|'approved'|'rejected'), confidence (0–1), raw_output (JSON text), corrected_output (JSON text), source_timestamps (JSON text), uncertainty (JSON text), linked_source_id (nullable text)
- `core.strategy_lab.AnalysisJob.start(db, root)` — enqueue job, return job_id; serialize across transaction
- `core.strategy_lab.AnalysisJob.complete(db, job_id, result)` — write result, update status, return AnalysisResult
- `core.strategy_lab.AnalysisJob.retry(db, job_id)` — if job.retryable, re-decode; else raise LabError("not_retryable")
- `core.strategy_lab.classify_transcript(text)` → dict with kind, labels, instrument, direction, entry, stop, target, expiry, confidence (0–1), uncertainty (list of strings)
- `api.strategy_lab_analysis.router` routes:
  - POST /analysis — create AnalysisJob from source_id; return job_id
  - GET /analysis/{job_id} — return AnalysisResult
  - POST /analysis/{job_id}/retry — retry if retryable
  - POST /analysis/{job_id}/approve — mark candidate approved, linked_source_id set
  - POST /analysis/{job_id}/reject — mark candidate rejected
  - POST /analysis/cleanup — remove failed jobs older than 30 days, preserve ready candidates

## Test strategy and acceptance checks

All tests use disposable `tmp_path` roots; no shared `.jobs` directory or repository-wide state.

| Test | Expected |
|---|---|
| `test_analysis_job_lifecycle` | Create job → run (simulate) → complete → retrieve result; duplicate creation rejected |
| `test_analysis_classify_transcript` | classify_transcript returns fixed schema; unknown labels unset |
| `test_analysis_retry` | Transient failure → retryable=True; permanent failure → not_retryable raised on retry |
| `test_analysis_duplicate` | Same source_id → return existing job_id |
| `test_analysis_cleanup` | Failed jobs >30 days → cleaned; ready jobs retained |
| `test_analysis_no_trade` | No trading state modified; analysis result has no effect on paper portfolio |
| `test_analysis_no_network` | All tests pass with `python -S`; no imageio_ffmpeg import at module level |
| `test_analysis_schema` | raw_output and corrected_output are valid JSON; confidence is 0–1 float |

## Implementation steps with signatures and validation rules

- **Step 1:** Add analysis tables via migration `002_analysis.sql` (source_id FK, kind, status, created_at, updated_at, error, retryable, raw_output, corrected_output, source_timestamps, uncertainty)
- **Step 2:** Implement `core/strategy_lab/analysis.py`: AnalysisJob, AnalysisResult, start/complete/retry, classify_transcript with fixed schema
- **Step 3:** Implement `api/strategy_lab_analysis.py`: 6 authenticated routes; stream bounded bodies; map LabError codes to HTTP status
- **Step 4:** Register router in `main.py`; include in `api/strategy_lab.py`
- **Step 5:** Write `tests/strategy_lab/test_analysis.py` with disposable roots; red first, green minimal, refactor
- **Step 6:** Verify `TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab --tb=short` passes
- **Step 7:** Commit each step with explicit paths

## Verification commands

```bash
# Baseline: all previous tests still pass
TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab --tb=short

# New analysis tests
TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab/test_analysis.py --tb=short

# Typecheck and lint
npm run typecheck
./node_modules/.bin/eslint src --max-warnings 0  # scoped, 8 pre-existing elsewhere
```

## Commit checkpoints

- `core/strategy_lab/migrations/002_analysis.sql` — migration only
- `core/strategy_lab/analysis.py` — analysis module only
- `api/strategy_lab_analysis.py` — API routes only
- `main.py` — router inclusion only
- `tests/strategy_lab/test_analysis.py` — test suite only
- `docs/strategy-lab/IMPLEMENTATION_TRACKER.md` — Phase 2 started

## Security and privacy checks

- No submitted URLs, credentials or media in error detail codes
- Filenames in server access logs use non-sensitive names only
- SQLite encryption not required; file permissions 0700 dir / 0600 file
- Analysis results contain raw model output but no signed URLs or tokens
- Analysis Job IDs are internal; no exposure to untrusted input
- Cleanup only removes failed jobs older than 30 days; ready candidates retained indefinitely
- No background workers, scheduled checks or persistent queues in baseline; analysis is synchronous per-job

## Failure and recovery cases

| Failure | Recovery |
|---|---|
| Transient FFmpeg timeout | `retryable=True`; user retries from inbox |
| Permanent validator error (unsupported_type, invalid_video) | `not_retryable`; user re-submits corrected file |
| Job interruption before `complete` | Re-open inbox; job stays `running`; resubmit creates new job |
| Duplicate job creation (same source_id) | Return existing job_id; no new row |
| Cleanup removes active job | `not_empty` raised; rollback preserves schema |
| Refresh after permanent retry rejection | Both outcomes preserved; stale Retry button invalidated |

## Acceptance criteria tied to Phase 2 requirements

- [ ] All 7 Phase 1 tests continue passing
- [ ] 7 new analysis tests pass (job lifecycle, classification, retry, cleanup, schema, no-trade, no-network)
- [ ] Analysis job creates one candidate record; no trade state change
- [ ] `python -S` import of `core.strategy_lab` succeeds (no optional validator crash)
- [ ] Classification schema: kind, labels (list), instrument (nullable), direction (nullable), entry (nullable float), stop (nullable float), target (nullable float), expiry (nullable string), confidence (float 0–1), uncertainty (list of strings), raw_output (JSON), corrected_output (JSON), source_timestamps (JSON), uncertainty (list)
- [ ] API routes return 200 with result on success; 404/409/422/503 on appropriate errors
- [ ] Analysis never modifies trading state (paper portfolio, paper desk)
- [ ] Linux compatibility: all analysis logic uses stdlib + FFmpeg with `fd:` protocol; no macOS-only calls

## Dependencies and parallelizable tasks with exclusive file ownership

| Task | Owner | Exclusive files |
|---|---|---|
| T1: Add analysis migration + schema | Coordinator | `core/strategy_lab/migrations/002_analysis.sql` |
| T2: Implement `core/strategy_lab/analysis.py` | Analyst | `core/strategy_lab/analysis.py` |
| T3: Implement `api/strategy_lab_analysis.py` | API engineer | `api/strategy_lab_analysis.py` |
| T4: Register router in `main.py` | Coordinator | `main.py` |
| T5: Write `tests/strategy_lab/test_analysis.py` | QA | `tests/strategy_lab/test_analysis.py` |
| T5a: Review package | Reviewer | diff of all new/modified files |
| T5b: Fix loop (if needed) | Implementer | re-dispatch per fix-loop.md |

## Plan self-review

1. **Spec coverage:** Every requirement from the Global Constraints and Interface sections is traced to a test or implementation step. No requirement is left without a owning task.
2. **Step scan:** Each step allows the implementer to write exactly one reasonable thing — a signature, a validation rule, a command output. No step carries a function body the signature and tests already determine.
3. **Type consistency:** `AnalysisJob` and `AnalysisResult` types are defined once; referenced in tests, API routes and the analysis module. No function is called `analyze_job` in one task and `AnalysisJob.start` in another.
4. **Review focus:** Five uncovered input classes are noted and each gets its own test: transient FFmpeg timeout, permanent validator error, job interruption, duplicate creation, cleanup of active job.
5. **Proportion:** The plan is concise — design, interfaces, test strategy and acceptance criteria occupy fewer lines than the code it describes. No code blocks are most of the document; bodies are replaced with signatures, test names and assertions.

---
```
Before saving and self-reviewing the plan, link it for your human partner to read.
If they have already explicitly supplied an execution method, ask them to review the plan and confirm it captures what they want; wait for that review before implementation, then use the preserved method. Otherwise, ask them to review the plan and choose an execution method before implementation.

**When no execution method has already been supplied:**

"Plan complete and saved to `docs/strategy-lab/plans/02-analysis-and-review.md`. Please review the plan. Which execution approach would you prefer?

- **Subagent-driven** - A fresh subagent implements each task and a fresh reviewer checks it before the next one starts, then a whole-branch review at the end. Most thorough; costs a fresh context per task and per review.
- **Native** - I implement every task myself in this session, the way this harness runs work, then one fresh reviewer on the most capable model checks the whole branch. Cheapest and fastest; no independent review until the end. Runs well with a mid-tier session model, since the plan carries the design.

**For this plan I recommend <one of the two>, because <one sentence from the plan: how much the tasks depend on each other's interfaces, how many there are, what a shipped mistake would cost>. Does the plan capture what you want, and which approach should we use?"**
```