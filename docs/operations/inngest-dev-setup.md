# Inngest Development Setup Guide

Inngest is **disabled by default** (`INNGEST_ENABLED=false`). Existing legacy workers remain active until you explicitly flip both the workflow flag and scheduler ownership.

## Local Development Steps

1. Set environment variables locally (never commit keys):
   ```bash
   export INNGEST_ENABLED=true
   export INNGEST_WORKFLOW_MAINTENANCE_ENABLED=true
   export SCHEDULER_OWNER_MAINTENANCE=inngest
   export INNGEST_EVENT_KEY=<dev-event-key>
   export INNGEST_SIGNING_KEY=<dev-signing-key>
   ```
2. Verify active registered functions from Python:
   ```bash
   venv/bin/python -c "from core.workflows.registry import build_registered_functions; print([f.id for f in build_registered_functions()])"
   ```
3. Run the Inngest Dev Server alongside FastAPI (`uvicorn main:app --port 8000`) when testing events locally.

## Excluded Workloads (Never Migrate)

- `websocket_feed`
- `tick_processing`
- `realtime_stop_loss`
- `paper_order_execution`
- `db_transactions`
- `execution_suspension`
- `worker_fencing`
