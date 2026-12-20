# Strategy Lab implementation tracker

[Master plan](MASTER_PLAN.md) · [Architecture](ARCHITECTURE.md) · [Indicator research](INDICATOR_RESEARCH.md)

**Current milestone: Phase 3 creator management and manual fallback on macOS (authorized monitoring blocked).** No automated monitoring or trading is active in Strategy Lab. The Phase 0 probe runs independently of the application and its stores.

## Phase 0 — Feasibility (2–3 days)

Use the [Phase 0 implementation plan](plans/00-feasibility.md) and [verification report](VERIFICATION_REPORT.md). Record measured results here. Writing the plan does not close any feasibility checks.

- [x] Retrieve the sample reel on macOS, inspect metadata and extract frames.
- [x] Identify the indicator and compare eight visible inputs before and after edits. [Evidence](INDICATOR_RESEARCH.md)
- [ ] Prepare a permitted repeatable fixture and expected structured output. The private fixture and reviewed reference exist on macOS; automated extraction and transcription ran, but human listening and speech-accuracy review are still pending.
- [ ] Run CPU-only extraction on macOS and Linux. macOS completed with matching settings; Linux extraction and cross-host comparison are deferred pending work on a Linux host.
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

- [ ] Implement an indicator registry, versions and chart overlays.
- [ ] Resolve the [first candidate's open questions](INDICATOR_RESEARCH.md). Label approximations explicitly.
- [ ] Compare reference charts and confirmed signal times, including pivots and invalidated structures.

## Phase 5 — Strategies and historical replay (5–7 days)

- [ ] Add rule composition, session constraints, exits, position sizing and approval per version.
- [ ] Test costs, gaps, same-bar ambiguity, pivot delays and absence of future data.
- [ ] Record out-of-sample results and compare replay with forward signals on identical input bars.

## Phase 6 — Paper portfolios (4–6 days)

- [ ] Migrate a copy of the manual account, reconcile balances and test rollback.
- [ ] Test two portfolios trading the same symbol without affecting one another or the manual account.
- [ ] Handle call updates, cancellation, expiry and late discovery without retrospective fills.
- [ ] Verify approval gates, stale data rejection, risk limits, pause, restart safety and duplicate order prevention.
- [ ] Trace each order to its source and approved version. Confirm no live broker execution path.

## Phase 7 — Reports (3–5 days)

- [ ] Reconcile daily P&L and fees to fills, positions and cash. Separate backtests from forward results.
- [ ] Report monitoring failures, pending reviews and skipped signals alongside performance.
- [ ] Test market-close scheduling, duplicate delivery prevention and small-sample warnings.

## Phase 8 — Deployment and recovery (3–5 days)

- [ ] Document native and headless setup, dependency checks, storage limits, backups and recovery.
- [ ] Run backend and frontend regression checks plus an end-to-end fixture on both platforms.
- [ ] Simulate network failure, unavailable models, worker restarts and simultaneous workers. Verify no duplicate trades.

## Verification log

| Environment | Check | Result |
|---|---|---|
| macOS, manual investigation | Public sample `DbN2nBrKd9H`, video decode and frame inspection | 54.4 seconds, 720 × 1280, eight visible inputs. |
| macOS, 2026-12-20 | Strategy Lab test suite (post-review) | 115 passed, including probe, video, audio, private-output/permission guards and OCR-evidence validation. |
| Linux container (pre-review commit), 2026-12-20 | Strategy Lab test suite | 110 passed on the earlier code with read-only repository mount and preserved test paths. The 115-test post-review suite and combined extraction are not rerun on Linux (deferred/unverified). |
| macOS, 2026-12-20 | Combined CPU probe on `sample.mp4` | 55 frames, 232/240 readable OCR observations, 8/8 final settings matched, `symbol: null` from `BTCUSD`/`GOLD` conflict, 12 Hindi segments, `approved: false`. 534.14 s wall; peak RSS 3,199,086,592 bytes; 33,306,924 bytes output. No Linux report yet. |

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

Review hardening added: direct video/audio extraction rejects in-repository, symlinked or non-empty output directories and forces `700` directories / `600` evidence files; `probe` also tightens existing empty output permissions and requires OCR evidence during comparison; a lone `GOLD` candidate stays unresolved because the overlay says “Gold indicator” rather than identifying a market; production modules are guarded against reading `expected.json`. The existing macOS report passes the tightened validation with zero differences.

### macOS combined extraction measurement (2026-12-20)

Reproduction command: `HF_HUB_OFFLINE=1 STRATEGY_LAB_MODEL_DIR="$HOME/.strategy-lab-phase0/models" TESTING=1 "$HOME/.strategy-lab-phase0/venv/bin/python" -B -m scripts.strategy_lab_probe extract "$HOME/.strategy-lab-phase0/sample.mp4" "$HOME/.strategy-lab-phase0/mac"`.

- Wall time 534.14 s via `/usr/bin/time -l`; peak process RSS 3,199,086,592 bytes. Breakdown: video 146.86 s and 1,469,849,600 bytes peak; audio 386.296 s and 3,199,086,592 bytes peak. Model download time 0 s (cached revision `536b0662742c02347bc0e980a01041f333bce120`; `model.bin` SHA-256 `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`, 483,546,902 bytes). Output directory total 33,306,924 bytes including frames, `ocr.json`, `transcript.json`, `run.json` and `metrics.json`.
- Video: 55 timestamped frames; 240 setting observations, 232 readable and 8 flagged. `final_values` produced all eight reviewed labels with zero `differences` against the private reference (Pivot Left Bars 2, Pivot Right Bars 2, ATR Length 14, Minimum P1-P2 Leg ATR 0.65, Minimum Point 3 Hold ATR 0.20, Minimum P3 Retracement 0.10, Maximum P3 Retracement 0.90, Maximum Structure Age 160). Raw predictions remain in private `ocr.json`; transient edits and unreadable frames are surfaced as uncertainties rather than silently replacing later values. `symbol` is `null` because both `BTCUSD` and `GOLD` were visibly detected.
- Audio: multilingual Whisper `small`, CPU int8, Hindi (`hi`, probability 0.9907), 12 timestamped segments in the combined run. The literal matcher reported 2 terms (one flagged uncertain) and 0 numeric candidates in this run. Two other cached runs produced 7 and 10 segments with 3 and 0 numeric candidates, showing raw ASR instability; no accuracy rate is claimed without human listening/reference transcript. Raw transcript remains private, unapproved, with empty human corrections.

### Blockers and deferred work

- **Linux extraction and parity:** unverified by user deferral. Execute the same probe with the same sample and model files on Linux, then run `python -m scripts.strategy_lab_probe compare ...` against the macOS report and private `expected.json`; preserve the report and evidence privately before claiming parity.
- **Human review:** the narration and extracted terms/numbers have not been listened to against timestamps. A verified reference transcript and manual corrections are still missing.
- **Instagram:** authorized profile discovery, video retrieval and cost confirmation remain blocked; no unattended monitoring is enabled.
- **AGP123R:** exact July formula revision/rights, remaining Breakout/Retest rules, signal timing, intended instrument/timeframe and matching data coverage remain unresolved; indicator and paper trading stay disabled.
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
