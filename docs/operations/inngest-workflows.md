# Inngest Workflows Audit (Phase 7)

## Current Repository State

- SDK: `inngest==0.5.20` (already installed in `requirements.txt`).
- Serving mount: `inngest.fast_api.serve(app, inngest_client, inngest_functions)` in `main.py`.
- Transactional outbox: `core/postgres_outbox.py` + `core/workflows/outbox.py` (`OutboxDispatcher` with claim tokens, retry backoff, and advisory Redis wake-ups).

### Existing Functions (`core/workflows/functions.py`)

| Function ID | Event Trigger | Current Implementation | Recommendation |
|---|---|---|---|
| `dispatch-alert` | `upstox/alert.dispatch` | Formats Telegram message and logs only (stub) | Replace/wire only with idempotency key from PostgreSQL outbox |
| `orb-check` | `upstox/orb.check` | Instantiates `ORBScanner()` and returns static dict (stub) | Keep out of Inngest until ORB scanning is event-driven and budget-gated |
| `paper-eod-square-off` | `upstox/paper.eod` | Instantiates `PaperTradingDesk()` and returns static dict (stub) | **Do not execute paper trading mutations via Inngest** without separate architecture approval |

## Excluded Workloads (Keep In-Process)

- Live market WebSocket ingestion.
- Real-time risk checks and stop-loss/target monitoring.
- Authoritative paper order execution and cash settlement.
- Execution suspension and reconciliation logic.

## Migration Decision

Because the existing PostgreSQL outbox + `OutboxDispatcher` + `WorkerRuntimeManager` singleton lease already provide durable delivery and retry semantics without consuming Inngest executions, **do not migrate background loops to Inngest** until a specific low-frequency job (e.g., daily portfolio report or on-demand backtest) demonstrates measurable Neon/Redis/Railway savings within the 25,000-execution monthly target.
