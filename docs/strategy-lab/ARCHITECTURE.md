# Strategy Lab architecture

[Master plan](MASTER_PLAN.md) · [Tracker](IMPLEMENTATION_TRACKER.md) · [Research](INDICATOR_RESEARCH.md)

This is a proposed design. The paths and tables below describe planned additions unless identified as existing.

## Processing boundaries

```text
Authorized profile checks / permitted URL / upload
  → source record → durable processing job
  → transcript + selected frames + caption
  → structured candidate + timestamped evidence
  → human review → direct call or versioned strategy
  → historical validation for strategies → explicit approval
  → market events → risk checks → paper ledger → daily report
```

- **Collection:** Evaluate [Meta Business Discovery](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery) for eligible profiles. Test discovery and [video availability](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media) independently. Store publication, discovery and approval times separately. Deduplicate by platform and media ID; use a content digest for uploads. Never store Instagram passwords.
- **Workers:** Persist job state, attempts, next retry, worker lease and errors. Use bounded retries with backoff, recover expired leases and distinguish restricted access from temporary failure. Run only one scheduled check per creator and time window, even across restarts.
- **Media:** Restrict imports to permitted sources, validate redirects, reject private network destinations and enforce type, duration and size limits. Isolate decoding, expire temporary media and retain only permitted evidence. Keep secrets and signed media URLs out of logs.
- **Analysis:** Benchmark FFmpeg, local Whisper, OpenCV, Tesseract and local language/vision models. Select scene changes and settings edits. Store source timestamps, units, uncertainty and before/after values. Treat all text as untrusted data; validate against a fixed schema and never execute generated code.
- **Review:** Route incomplete or contradictory fields to review. Match updates by creator, instrument and original call. Preserve prior versions. Editing approved logic requires fresh validation and approval.
- **Execution:** Share deterministic signal rules between historical replay and forward monitoring. Use closed bars, delay pivots until confirmed and simulate fills only after information becomes available. Model gaps, fees, slippage and ambiguous same-bar stop/target events explicitly. Reject stale quotes and duplicate signals. Keep an emergency pause for new entries while monitoring open risk.

## Repository integration

| Proposed location | Responsibility and existing integration |
|---|---|
| `core/strategy_lab/collectors/`, `processing/`, `analysis/` | Source adapters, media handling, classification and evidence |
| `core/strategy_lab/indicators/`, `strategies/` | Reviewed indicator registry, rule validation and signal timing; inspect `core/indicators.py` for reuse |
| `core/strategy_lab/execution/` | Adapt `core/intraday/paper_trading.py` and `core/paper_trading_repo.py` for account isolation |
| `core/strategy_lab/workers/`, `reporting/` | Scheduling and reconciliation; reuse `core/paper_trading_analytics.py` and `core/paper_backtest_compare.py` where compatible |
| `api/strategy_lab/` | Register routers in `main.py`; integrate with `api/paper_trading.py` and `api/backtest.py` |
| `frontend/src/features/strategy-lab/` | Review screens, chart overlays and reports linked to existing Paper Trading and Backtest pages |
| `tests/strategy_lab/` | Fixture-based extraction, replay, migration, recovery and isolation checks |

Review `core/backtest.py` and `core/intraday/backtest.py` for fill timing before reuse. Verify historical candle coverage for each symbol and interval; `api/gold.py` alone does not establish suitable intraday data.

## Phase 1 storage boundary

The [manual inbox](MANUAL_IMPORTS.md) uses a dedicated local SQLite store for `sources`, `jobs` and `evidence`. Validation is synchronous and serialized. The API exposes metadata only. Reference submission makes no network request. The existing paper desk, file-backed portfolios, database models and Alembic history remain separate. The wider model below is for later releases.

## Proposed persistence

| Records | Purpose |
|---|---|
| `social_creators`, `social_posts` | Profile configuration, connection health, source identity and timestamps |
| `media_assets`, `media_processing_jobs`, `media_transcripts`, `media_evidence`, `reel_analysis` | Processing lifecycle, retention, evidence and classification |
| `stock_calls`, `stock_call_updates` | Original recommendation, validity and chronological amendments |
| `custom_indicators`, `indicator_versions`, `trading_strategies`, `strategy_versions` | Formula provenance, immutable rules, parameters and approval history |
| `strategy_signals`, `strategy_backtests` | Decision time, input data, version, costs and reproducible results |
| `paper_accounts`, existing order and position records | Independent balances, fills, positions and risk limits |
| `strategy_performance`, `strategy_reports`, `strategy_activity_log` | Daily snapshots, reconciliation and auditable events |

`PaperPortfolio` in `db/models.py` currently uses `symbol` as its primary key. Before migration, trace both database and file-backed state. Backfill existing holdings and orders into a default manual account. Scope positions by account and instrument, and orders by account and unique execution event. Verify cash, quantities, cost basis and P&L before and after migration; test rollback on a copy. Do not reset the manual portfolio.

## Deployment

Use one shared backend and a separately supervised worker. Support native development and headless deployment with configurable paths and persistent storage. Make acceleration optional. Run the same permitted test fixtures on macOS and Linux without a GPU; compare normalized settings and signal timestamps. Record model versions, processing time, memory and disk usage. If both hosts share a database, enforce job and order uniqueness in shared storage.
