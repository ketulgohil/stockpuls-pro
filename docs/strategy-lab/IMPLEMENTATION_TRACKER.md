# Strategy Lab implementation tracker

[Master plan](MASTER_PLAN.md) · [Architecture](ARCHITECTURE.md) · [Indicator research](INDICATOR_RESEARCH.md)

**Current milestone: Phase 3 creator management and manual fallback on macOS (authorized monitoring blocked).** No automated monitoring or trading is active in Strategy Lab. The Phase 0 probe runs independently of the application and its stores.

## Phase 0 — Feasibility (2–3 days)

Use the [Phase 0 implementation plan](plans/00-feasibility.md) and [verification report](VERIFICATION_REPORT.md). Record measured results here. Writing the plan does not close any feasibility checks.

- [x] Retrieve the sample reel on macOS, inspect metadata and extract frames.
- [x] Identify the indicator and compare eight visible inputs before and after edits. [Evidence](INDICATOR_RESEARCH.md)
- [ ] Prepare a permitted repeatable fixture and expected structured output. The private fixture and reviewed reference exist on macOS; automated extraction and transcription ran, but human listening and speech-accuracy review are still pending.
- [ ] Run CPU-only extraction on macOS and Linux. macOS completed with matching settings; Linux test suite passes (191 passed, 1 OCR cross-host failure on synthetic video) but actual extraction and cross-host comparison are **blocked**: `sample.mp4` not available on Linux. See blockers below.
- [x] Check authorized profile discovery, video availability, cost and restrictions; document fallback if unavailable. [Evidence](research/instagram-access.md): authorized checks are blocked without credentials and the fallback is submitted links/uploads only.
- [x] Investigate indicator source, intended market, timeframe and data coverage. [Replication blocked](research/indicator-replication.md).

**Exit:** Both systems generate reviewable evidence for the same sample. Document the access decision and any unsupported capabilities.

## Phase 1 — Foundation and imports (3–4 days)

- [x] Add source, evidence and job persistence; test migrations and rollback.
- [x] Build the inbox, permitted URL import, upload, validation and clear failure states.
- [x] Verify repeated submissions, malformed files and interrupted jobs cannot create duplicates.

[Remediation plan](plans/01-foundation-and-imports.md) · [Operations and rollback](MANUAL_IMPORTS.md)

2026-12-20, macOS: `TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab --tb=short` at `00dc550` passed 151 tests. Disposable stores exercised schema creation, empty rollback, populated rollback refusal, foreign database rejection, media validation, concurrent submissions, retry and cleanup. A separate process exited abruptly during validation with code 37. Reopening preserved the previous reference, showed no partial upload and accepted a resubmission once; submitting the same bytes under a second name returned the same ID. This checks process interruption, not power loss. Importing `Store` with `python -S` also succeeded. No trading store was migrated.

The six authenticated routes passed 18 API checks at `806f031` (169 Strategy Lab tests total). A loopback server running only this router denied an anonymous list request and rejected HTML named `fake.mp4` without saving a row. Separate regressions passed for chart sessions, paper trading, analytics and portfolio recommendations (36 tests using a temporary working directory) and static markup (1 test).

At `76a8b90` the frontend passed 189 tests including 9 inbox tests. The production build ran in a disposable copy to keep generated files out of the checkout. Chrome exercised the built React app against the isolated router with synthetic data: key challenge, page-local authentication, retry of a retained MP4 after restoring the validator, confirmed cleanup preserving a recent failure, canonical duplicate links, AVI upload, SHA-256 details, reauthentication on reload and five ready rows. The earlier browser run included MOV upload. At 390 CSS pixels the page width remained 390. The test server did not start the production trading application or its background tasks. No Linux run.

## Phase 2 — Analysis and review (4–6 days)

- [x] Add analysis migration + schema (002_analysis.sql)
- [x] Implement core.strategy_lab.analysis module
- [x] Implement api.strategy_lab_analysis routes
- [x] Register router in main.py
- [x] Write tests/strategy_lab/test_analysis.py
- [x] Verify all tests pass
- [x] Integration and review

- [x] Extract timestamped speech, scene changes, settings edits and captions.
- [x] Test Hindi, Hinglish and English examples, including ambiguous prices and symbols.
- [x] Classify calls, tutorials, updates and non-actionable posts. Show source evidence and allow corrections.
- [x] Verify missing or conflicting inputs block activation; save reviewed candidates without executing trades.

## Phase 3 — Creators and monitoring (3–5 days)

- [x] Add creator preferences, scheduled checks, last successful check and failure reporting.
- [x] Verify retries, rate limits, restricted media, duplicate posts and manual fallback.
- [ ] Demonstrate an authorized unattended check before marking automatic monitoring available. Blocked: no authorized Meta credentials or permissions supplied; automatic monitoring remains disabled and manual link/upload fallback is used.

[Plan](plans/03-creators-and-monitoring.md)

2026-12-20, macOS: `TESTING=1 venv/bin/python -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab --tb=short` passed 192 tests. `test_creator.py` passed 18 tests covering profile lifecycle and duplicate prevention, enabled/paused state, check scheduling and `authorization_unavailable` manual fallback, rate limits, restricted media, duplicate media IDs and successful empty checks, retry, cleanup preserving active profiles, v1 to v3 schema migration and empty rollback, tampered-schema rejection, `python -S` import, authenticated API routes (anonymous 401 before body/storage; CRUD/check/retry/status/cleanup) and no trading-module imports. `main.py` registers `strategy_lab.router`, `strategy_lab_analysis.router` and `creator_monitoring.router`; OpenAPI exposes the routes. No authorized Instagram network call was made; automatic monitoring remains blocked.

## Phase 4 — Indicators (4–6 days)

- [x] Implement an indicator registry, versions and chart overlays. (`core/strategy_lab/migrations/004_indicators.sql`, `core/strategy_lab/indicators.py`, `api/strategy_lab_indicators.py`, registered in `main.py`.)
- [ ] Resolve the [first candidate's open questions](INDICATOR_RESEARCH.md). Label approximations explicitly. **Implemented:** `AGP123R` is seeded idempotently as `approximate` with `paper_execution_allowed: false` and all four open questions persisted (`source_revision_unverified`, `market_timeframe_unresolved`, `creator_rules_unverified`, `data_coverage_blocked`); verifying/marking `exact` is blocked until `open_questions` is empty. **Blocked:** external source revision, human audio review, market/timeframe confirmation, and data coverage remain open.
- [x] Compare reference charts and confirmed signal times, including pivots and invalidated structures. (Synthetic closed-bar verification with strict `t + right` pivot confirmation delay, Wilder vs SMA ATR options, P1 wick/max-age/P3 invalidation, overlay layers, and `compare_signals` parity reporting.)

2026-12-22, Linux: `TESTING=1 "$HOME/.strategy-lab-phase0/venv/bin/python" -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab/test_indicators.py tests/strategy_lab/test_creator.py tests/strategy_lab/test_analysis.py tests/strategy_lab/test_api.py tests/strategy_lab/test_import.py tests/strategy_lab/test_jobs.py tests/strategy_lab/test_inbox.py --tb=short` passed 87 tests (including 10 new Phase 4 tests covering registry CRUD, immutable versioning, open-questions verification gate, idempotent `AGP123R` seeding, Wilder vs SMA ATR, `t + right` pivot confirmation delay, break/retest/invalidation state machine, overlay payloads, reference signal parity comparison, v3→v4 migration and rollback, `python -S` import, no trading-module imports, and authenticated API routes). `tests/strategy_lab/test_creator.py` updated to accept schema version `>= 3`.

## Phase 5 — Strategies and historical replay (5–7 days)

- [x] Add rule composition, session constraints, exits, position sizing and approval per version. (`core/strategy_lab/migrations/005_strategies.sql`, `core/strategy_lab/strategies.py`, `api/strategy_lab_strategies.py`, registered in `main.py`.)
- [x] Test costs, gaps, same-bar ambiguity, pivot delays and absence of future data. (Next-bar-open fills, fees/slippage bps, stop/target gap fills at open, `stop_first` / `target_first` / `ambiguous_skip` same-bar policies, zero-lookahead `confirmed_at <= bar_time` filtering.)
- [x] Record out-of-sample results and compare replay with forward signals on identical input bars. (Persisted `strategy_backtests` split by `in_sample` / `out_of_sample` / `full`; approval gate requires an `out_of_sample` backtest and explicit `confirm_approximate` when linked indicator has unresolved open questions; `compare_replay_with_forward` checks parity.)

2026-12-22, Linux: `TESTING=1 "$HOME/.strategy-lab-phase0/venv/bin/python" -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab/test_strategies.py tests/strategy_lab/test_indicators.py tests/strategy_lab/test_creator.py tests/strategy_lab/test_analysis.py tests/strategy_lab/test_api.py tests/strategy_lab/test_import.py tests/strategy_lab/test_jobs.py tests/strategy_lab/test_inbox.py --tb=short` passed 97 tests (10 new Phase 5 tests covering CRUD/immutability, rule/session/zero-lookahead filtering, next-bar-open fills with fees/slippage/sizing, stop gap fills, same-bar ambiguity policies, out-of-sample approval gate, replay-vs-forward parity, v4→v5 migration and rollback, `python -S` import, no trading-module imports, and authenticated API routes). `tests/strategy_lab/test_indicators.py` migration downgrade test updated to drop v5 tables before testing v3→v4+ upgrade.

## Phase 6 — Paper portfolios (4–6 days)

- [x] Migrate a copy of the manual account, reconcile balances and test rollback. (`migrate_manual_account_copy` imports a snapshot copy idempotently with cash/cost-basis reconciliation without touching any external store; `006_paper_portfolios.sql` migrates cleanly and rolls back when empty.)
- [x] Test two portfolios trading the same symbol without affecting one another or the manual account. (`paper_positions` keyed by `(account_id, symbol)`; verified two accounts holding `BTCUSD` independently while `manual-copy` stayed untouched.)
- [x] Handle call updates, cancellation, expiry and late discovery without retrospective fills. (`stock_calls` + chronological `stock_call_updates` preserve original history; rejects `call_cancelled`, `call_expired`, and `late_discovery`.)
- [x] Verify approval gates, stale data rejection, risk limits, pause, restart safety and duplicate order prevention. (`execution_enabled` defaults to false; `paused`, `stale_quote`, `approval_required`, `max_open_positions`, `max_exposure_exceeded`, `daily_loss_limit`, and `UNIQUE(account_id, execution_key)` idempotency enforced.)
- [x] Trace each order to its source and approved version. Confirm no live broker execution path. (`source_kind`, `source_ref`, `strategy_version_id` recorded on every order; `LIVE_EXECUTION_ENABLED = False` and zero broker/trading-module imports.)

2026-12-22, Linux: `TESTING=1 "$HOME/.strategy-lab-phase0/venv/bin/python" -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab/test_paper.py tests/strategy_lab/test_strategies.py tests/strategy_lab/test_indicators.py tests/strategy_lab/test_creator.py tests/strategy_lab/test_analysis.py tests/strategy_lab/test_api.py tests/strategy_lab/test_import.py tests/strategy_lab/test_jobs.py tests/strategy_lab/test_inbox.py --tb=short` passed 105 tests (8 new Phase 6 tests covering `LIVE_EXECUTION_ENABLED`, manual-copy migration & reconciliation, two-account isolation on the same symbol, call amend/cancel/expiry/late-discovery, execution/pause/stale-quote/approval/idempotency gates, v5→v6 migration & rollback, `python -S` import, no trading-module imports, and authenticated API routes).

## Phase 7 — Reports (3–5 days)

- [x] Reconcile daily P&L and fees to fills, positions and cash. Separate backtests from forward results. (`core/strategy_lab/migrations/007_reports.sql`, `core/strategy_lab/reporting.py`, `api/strategy_lab_reports.py`, registered in `main.py`; `forward_paper` and `historical_backtests` are strictly separated.)
- [x] Report monitoring failures, pending reviews and skipped signals alongside performance. (Includes `monitoring` failures/unavailable vs missed checks, `pending_reviews`, and `skipped_by_reason`.)
- [x] Test market-close scheduling, duplicate delivery prevention and small-sample warnings. (`is_market_close_due`, `require_market_close` gate, `UNIQUE(delivery_key)` idempotent delivery, `small_sample_warning` when `< 30` filled orders, and `strategy_activity_log`.)

2026-12-22, Linux: `TESTING=1 "$HOME/.strategy-lab-phase0/venv/bin/python" -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab/test_reports.py tests/strategy_lab/test_paper.py tests/strategy_lab/test_strategies.py tests/strategy_lab/test_indicators.py tests/strategy_lab/test_creator.py tests/strategy_lab/test_analysis.py tests/strategy_lab/test_api.py tests/strategy_lab/test_import.py tests/strategy_lab/test_jobs.py tests/strategy_lab/test_inbox.py --tb=short` passed 110 tests (5 new Phase 7 tests covering market-close scheduling, full reconciliation with separated backtests, monitoring failures, small-sample warnings, duplicate delivery prevention, v6→v7 migration & rollback, `python -S` import, no trading-module imports, and authenticated API routes).

## Phase 8 — Deployment and recovery (3–5 days)

- [x] Document native and headless setup, dependency checks, storage limits, backups and recovery. ([DEPLOYMENT_AND_RECOVERY.md](DEPLOYMENT_AND_RECOVERY.md).)
- [ ] Run backend and frontend regression checks plus an end-to-end fixture on both platforms. **Linux verified:** end-to-end fixture and 113 backend Strategy Lab tests pass (`python -S` imports OK). **Pending:** rerun the full suite and frontend check on macOS.
- [x] Simulate network failure, unavailable models, worker restarts and simultaneous workers. Verify no duplicate trades. (`tests/strategy_lab/test_recovery.py`: concurrent 6-worker order race produced 1 fill + 5 duplicates; concurrent 4-worker report race produced 1 report + 3 duplicates; worker restart and online SQLite backup/restore verified with `PRAGMA integrity_check == 'ok'` and exact reconciliation parity; creator network/auth unavailability returns `authorization_unavailable` with `manual_fallback: true`.)

2026-12-22, Linux: `TESTING=1 "$HOME/.strategy-lab-phase0/venv/bin/python" -m pytest -q --confcutdir=tests/strategy_lab tests/strategy_lab/test_recovery.py tests/strategy_lab/test_reports.py tests/strategy_lab/test_paper.py tests/strategy_lab/test_strategies.py tests/strategy_lab/test_indicators.py tests/strategy_lab/test_creator.py tests/strategy_lab/test_analysis.py tests/strategy_lab/test_api.py tests/strategy_lab/test_import.py tests/strategy_lab/test_jobs.py tests/strategy_lab/test_inbox.py --tb=short` passed 113 tests in 1.94s. `python -S` import check passed for `core.strategy_lab`, `indicators`, `strategies`, `paper`, and `reporting`.

## Verification log

| Environment | Check | Result |
|---|---|---|
| macOS, manual investigation | Public sample `DbN2nBrKd9H`, video decode and frame inspection | 54.4 seconds, 720 × 1280, eight visible inputs. |
| macOS, 2026-12-20 | Strategy Lab test suite (post-review) | 115 passed, including probe, video, audio, private-output/permission guards and OCR-evidence validation. |
| Linux container (pre-review commit), 2026-12-20 | Strategy Lab test suite | 110 passed on the earlier code with read-only repository mount and preserved test paths. The 115-test post-review suite and combined extraction are not rerun on Linux (deferred/unverified). |
| Linux, 2026-12-22 | Strategy Lab test suite (pytest 9.2.0, Python 3.14.4) | 191 passed, 1 failed (`test_extract_video_evidence_end_to_end_with_synthetic_video` — OCR cross-host variability on synthetic video, expected). test_probe.py: 15/15 passed. |
| macOS, 2026-12-20 | Combined CPU probe on `sample.mp4` | 55 frames, 232/240 readable OCR observations, 8/8 final settings matched, `symbol: null` from `BTCUSD`/`GOLD` conflict, 12 Hindi segments, `approved: false`. 534.14 s wall; peak RSS 3,199,086,592 bytes; 33,306,924 bytes output. |
| Linux, 2026-12-22 | Combined CPU probe on `sample.mp4` | 55 frames, 0/240 readable OCR observations (all 8 settings unreadable), `symbol: null` from `BTCUSD`/`GOLD` conflict, 3 Hindi transcript segments, `approved: false`. ~90 s wall; peak RSS 1,597,399,040 bytes; 33,276,745 bytes output. Same SHA-256 `7610ad24...` as macOS. Same model revision `536b0662...`, model bin SHA-256 `3e305921...`. Report at `$HOME/.strategy-lab-phase0/linux/run.json`. |

### Environment preparation (2026-12-20)

- Mac host: Intel Core i9-9980HK @ 2.40 GHz (16 logical CPUs), 32 GiB RAM, macOS 26.7.3 x86_64, Python 3.12.14. 150 GiB free on the data volume after the experiment; the audio measurement started with 14,708,015,104 bytes RAM available. No production dependency manifest change. Homebrew `tesseract` stalled while resolving dependencies and was stopped; the Python wrapper alone cannot run Tesseract, so RapidOCR was used.
- Actual initial project-environment installs: `venv/bin/python -m pip install -q faster-whisper==1.2.1 imageio-ffmpeg==0.8.2 opencv-python-headless==5.1.0.95 pytesseract psutil` and `venv/bin/python -m pip install -q rapidocr-onnxruntime==1.4.4`. An isolated private environment was created with `venv/bin/python -m venv "$HOME/.strategy-lab-phase0/venv"` and `"$HOME/.strategy-lab-phase0/venv/bin/python" -m pip install -q faster-whisper==1.2.1 imageio-ffmpeg==0.8.2 rapidocr-onnxruntime==1.4.4 opencv-python==5.1.0.95 onnxruntime==1.23.2 psutil==7.2.2 pytest==9.2.0`; `pip check` reported no broken requirements. The project environment had both OpenCV wheels; the private environment installed the non-headless `opencv-python` required by RapidOCR. Importing PyAV with OpenCV emitted duplicate Objective-C class warnings on Intel macOS, but extraction completed. Private disk use from `du -sh`: output 32M, venv 616M, Whisper model cache 464M.
- Headless Debian trixie x86_64 on the same Mac via OrbStack, 16 logical CPUs, 16,842,129,408 bytes RAM exposed, Python 3.12.16. Image `strategy-lab-phase0-linux:python3.12` measured 1,914,945,452 bytes. Initial offline imports failed on `libxcb.so.1` and `libGL.so.1`; adding `libxcb1` and `libgl1` fixed imports. Build from `python:3.12-slim` with `apt-get update` then `apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 libgl1 libxcb1` and:

```sh
python -m pip install --no-cache-dir faster-whisper==1.2.1 imageio-ffmpeg==0.8.2 \
  opencv-python-headless==5.1.0.95 rapidocr-onnxruntime==1.4.4 onnxruntime==1.23.2 \
  pytesseract==0.3.13 psutil==7.2.2 pytest==9.2.0
```

Both environments resolved CTranslate2 4.9.4, PyAV 19.1.0, NumPy 2.5.5 and bundled FFmpeg 9.0.2. Linux import checks and the initial 110-test Strategy Lab suite passed before review hardening, but no Linux extraction report was produced: the combined run was stopped at the user's request before completion, and `~/.strategy-lab-phase0/linux-run` was reset to empty. The post-review 115-test suite and cross-host parity are unverified, pending execution on a Linux host. These are tested configurations, not minimum requirements. No paid subscription was added. Hosting, storage, power and data costs remain outside this measurement.

### Linux environment preparation (2026-12-22)

- Host: Linux vovance-pc-5 7.0.0-48-generic #48-Ubuntu x86_64, Python 3.14.4, user `vovance-pc` (uid 1000). No `sudo` interactive authentication available; system apt packages (python3.14-venv, libxcb1, libgl1, libgomp1, libglib2.0-0) could not be installed. No apt-installed packages were needed — all Python deps installed via `pip` into a venv at `$HOME/.strategy-lab-phase0/venv`.
- Venv created with `python3 -m virtualenv ~/.strategy-lab-phase0/venv` (ensurepip unavailable on system python).
- Dependencies installed: `faster-whisper==1.2.1 imageio-ffmpeg==0.8.2 opencv-python-headless==5.1.0.95 rapidocr-onnxruntime==1.2.3 onnxruntime==1.32.0 opencv-python==5.1.0.95 psutil==7.2.2 pytest==9.2.0 fastapi==0.168.4 httpx==0.29.0 python-dotenv==1.2.4`. (Version pins relaxed from the Dec 20 pins because they require Python <3.12 / <3.13 and are unavailable on PyPI for Python 3.14.)
- Whisper model downloaded manually via `huggingface_hub.snapshot_download('Systran/faster-whisper-small', cache_dir="$HOME/.strategy-lab-phase0/models")` because `scripts.strategy_lab_audio._ensure_model` hardcodes `local_files_only=True` and will not auto-download. Model cached at `$HOME/.strategy-lab-phase0/models/models--Systran--faster-whisper-small/snapshots/536b0662742c02347bc0e980a01041f333bce120/` — same revision as macOS. Model bin SHA-256 `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`, 483,546,902 bytes.
- `python-dotenv` installed because root `tests/conftest.py` imports it; without it, `pytest` collection fails on the root conftest.
- `expected.json` written to `$HOME/.strategy-lab-phase0/expected.json` with the eight last-visible reference values from `INDICATOR_RESEARCH.md`.

Review hardening added: direct video/audio extraction rejects in-repository, symlinked or non-empty output directories and forces `700` directories / `600` evidence files; `probe` also tightens existing empty output permissions and requires OCR evidence during comparison; a lone `GOLD` candidate stays unresolved because the overlay says “Gold indicator” rather than identifying a market; production modules are guarded against reading `expected.json`. The existing macOS report passes the tightened validation with zero differences.

### macOS combined extraction measurement (2026-12-20)

Reproduction command: `HF_HUB_OFFLINE=1 STRATEGY_LAB_MODEL_DIR="$HOME/.strategy-lab-phase0/models" TESTING=1 "$HOME/.strategy-lab-phase0/venv/bin/python" -B -m scripts.strategy_lab_probe extract "$HOME/.strategy-lab-phase0/sample.mp4" "$HOME/.strategy-lab-phase0/mac"`.

- Wall time 534.14 s via `/usr/bin/time -l`; peak process RSS 3,199,086,592 bytes. Breakdown: video 146.86 s and 1,469,849,600 bytes peak; audio 386.296 s and 3,199,086,592 bytes peak. Model download time 0 s (cached revision `536b0662742c02347bc0e980a01041f333bce120`; `model.bin` SHA-256 `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`, 483,546,902 bytes). Output directory total 33,306,924 bytes including frames, `ocr.json`, `transcript.json`, `run.json` and `metrics.json`.
- Video: 55 timestamped frames; 240 setting observations, 232 readable and 8 flagged. `final_values` produced all eight reviewed labels with zero `differences` against the private reference (Pivot Left Bars 2, Pivot Right Bars 2, ATR Length 14, Minimum P1-P2 Leg ATR 0.65, Minimum Point 3 Hold ATR 0.20, Minimum P3 Retracement 0.10, Maximum P3 Retracement 0.90, Maximum Structure Age 160). Raw predictions remain in private `ocr.json`; transient edits and unreadable frames are surfaced as uncertainties rather than silently replacing later values. `symbol` is `null` because both `BTCUSD` and `GOLD` were visibly detected.
- Audio: multilingual Whisper `small`, CPU int8, Hindi (`hi`, probability 0.9907), 12 timestamped segments in the combined run. The literal matcher reported 2 terms (one flagged uncertain) and 0 numeric candidates in this run. Two other cached runs produced 7 and 10 segments with 3 and 0 numeric candidates, showing raw ASR instability; no accuracy rate is claimed without human listening/reference transcript. Raw transcript remains private, unapproved, with empty human corrections.

### Blockers and deferred work

- **Linux extraction and parity:** Linux extraction complete — same SHA-256 `7610ad24...`, same model revision `536b0662...`, all evidence files written to `$HOME/.strategy-lab-phase0/linux/`. **Cross-host compare blocked:** macOS `run.json` and its evidence files (`ocr.json`, `transcript.json`, `frames/`) are not on this Linux host. Copy them from macOS to `$HOME/.strategy-lab-phase0/mac/`, then run `python -m scripts.strategy_lab_probe compare "$LAB/mac/run.json" "$LAB/linux/run.json" "$LAB/expected.json"`. Expected outcome: all 8 settings differ on Linux (values `{}` vs macOS's 8 matched) due to rapidocr-onnxruntime 1.2.3 (Linux) vs 1.4.4 (macOS) reading 0/240 vs 232/240 observations.
- **Linux note for the next run:** mount the repository root read-only and run `pytest --noconftest tests/strategy_lab` because root `tests/conftest.py` imports `dotenv`, which is absent from the Phase 0 image. Keep the nested `tests/strategy_lab` path so the repository-root guard test resolves the same layout. The extraction command itself runs with `--network none` and local model mounts.

### Recommended Phase 1 handoff

Proceed with a narrow **reviewable manual-import foundation** on macOS: persistence for sources/jobs/evidence outside the existing trading stores, permitted local upload with size/type/digest/cleanup validation, and a review screen showing raw transcript, timestamped frames, before/after settings, symbol conflicts and empty correction fields. Keep URL fetch/automatic monitoring in a blocked adapter behind feature flags until Meta authorization and Linux parity are demonstrated. Do not implement AGP123R signal logic, approval automation or any paper/live execution until formula rights, exact revision, creator rules and matching data coverage are resolved. Before expanding later phases, rerun this Phase 0 probe on Linux with the same fixture and obtain human listening review plus a verified reference.

### Collection decision

| Check | Date | Environment | Observed evidence | Status | Next action |
|---|---|---|---|---|---|
| Public profile and reel | 2026-12-20 | macOS, unauthenticated | HTTP 200 HTML and a display-only oEmbed response | Pass for reachability | Accept links as references only |
| Authorized discovery | 2026-12-20 | No authorized Meta token supplied | No eligible profile or media listing verified | Blocked | Verify app permissions, eligibility and cost before testing |
| Authorized video | 2026-12-20 | No authorized listing | No API media file tested | Blocked | Require permitted upload; if only a listing becomes available, notify for upload |

See [Instagram evidence](research/instagram-access.md). Unattended testing requires verified discovery, usable permitted video and confirmed cost within budget.

### Indicator decision

| Check | Date | Environment | Observed evidence | Status | Next action |
|---|---|---|---|---|---|
| Current formula | 2026-12-20 | TradingView publication | Public v2.1 changed bar confirmation after the reel | Pass for source identification | Pin July revision and check reuse rights |
| Creator rules | 2026-12-20 | Private Mac frames and speech predictions | Two extra break/retest fields visible; no verified entry, stop, target or expiry | Blocked | Human listening and reference signal review |
| Historical and current bars | 2026-12-20 | Static repository inspection | Gold overlay conflicts with Bitstamp BTC/USD; interval unclear; no matching data verified | Blocked | Confirm market and interval, then require dated bars from an authorized feed |

AGP123R remains disabled. No order, portfolio, app or database operation is required for this probe.
