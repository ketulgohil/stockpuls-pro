# Operations Runbook (Single-Operator Deployment)

No CI/CD or cloud migration automation is assumed. All schema changes, backups, and restarts are performed explicitly by the operator.

## Runtime Environment Flags

| Variable | Default | Purpose |
| --- | --- | --- |
| `STOCKPULSE_WORKER_LEASE_DB` | `data/runtime/worker_lease.sqlite` | SQLite fencing-token lease file shared by local app instances. |
| `STOCKPULSE_DISABLE_WORKERS` | `0` | Set to `1` to run an API-only instance without background loops. |
| `STOCKPULSE_AUTO_MIGRATE` | `0` | Set to `1` only when you explicitly want the lease owner to run `migrate_json_to_postgres` at startup. |

## Explicit Migration Runbook

Never run Alembic migrations against production without a fresh backup and a disposable rehearsal first.

1. **Back up** the database and paper-trading JSON files (see below).
2. **Rehearse** on a disposable copy:
   ```bash
   alembic -x db_url="$DISPOSABLE_DATABASE_URL" upgrade head
   alembic -x db_url="$DISPOSABLE_DATABASE_URL" current
   ```
3. **Verify parity**: compare row counts, cash balances, open position quantities/cost, and PK/FK/index definitions before and after upgrade.
4. **Apply** to the target database explicitly during a maintenance window with workers stopped (`STOCKPULSE_DISABLE_WORKERS=1` or service stopped).
5. **Do not** run destructive downgrades blindly; `downgrade()` refuses to drop non-empty `app_state_records`, `user_sessions`, or `users` tables.

## Manual Backup & Restore

### Backup
```bash
TS=$(date +%Y%m%d_%H%M%S)
mkdir -p backups/$TS
pg_dump "$DATABASE_URL" -Fc -f "backups/$TS/stockpulse.dump"
cp -a data/ "backups/$TS/data/"
```

### Restore (into a disposable/target DB)
```bash
pg_restore --clean --if-exists -d "$TARGET_DATABASE_URL" "backups/$TS/stockpulse.dump"
```
Verify before restarting the app that restored `paper_portfolio`, `paper_orders`, `paper_cashflows`, and `users` counts match the backup manifest.

## Singleton Worker Lease & Restart Reconciliation

- Background loops (Sentinel, paper discovery/trial/backfill/telegram, Strategy Lab watchers, Upstox live engine) only start when an instance acquires the `app_worker_lease` SQLite lease.
- A second instance pointing at the same `STOCKPULSE_WORKER_LEASE_DB` enters `standby` and starts **no** duplicate background jobs.
- On heartbeat renewal failure (expired lease or takeover), the losing instance immediately cancels its owned background tasks and transitions to `lease_lost` (`/ready` returns HTTP `503`).
- On clean restart, the lease is released on shutdown and re-acquired on startup with a `reconciliation` record exposed under `/ready` (`checks.worker_runtime.reconciliation`).

## Post-Restart Smoke Checklist

1. `GET /health` returns HTTP `200` with `"status": "ok"`.
2. `GET /ready` returns HTTP `200`:
   - `checks.database.ok == true`
   - `checks.worker_runtime.status == "active"` (or `"standby"`/`"disabled"` for secondary instances)
   - `checks.market_data.ok` accurately reflects Upstox auth/running state (`"degraded"` when feed is unavailable, never falsely `"ready"`).
   - `checks.paper_trial.kill_switch_active` matches expected operator state.
3. Verify unauthenticated requests to private experiment/portfolio endpoints return `401`.
4. Confirm only **one** running instance reports `"worker_is_owner": true`.
5. Confirm logs contain no unredacted credentials, Redis URLs, or WS query-string keys.
