# Resource Budgets & Policy Thresholds

All limits are configurable via environment variables and represent initial operating targets, not guaranteed provider allowances. Transfer accounting uses **decimal GB** (`1,000,000,000` bytes).

| Resource | Env Allowance Var | Default Allowance | Env Target Var | Default Target | Unit |
|---|---|---:|---|---:|---|
| Neon public transfer | `NEON_MONTHLY_TRANSFER_QUOTA_BYTES` | `5 GB` | `NEON_TARGET_TRANSFER_BYTES` | `3 GB` | bytes |
| Neon compute | `NEON_MONTHLY_COMPUTE_CU_HOURS` | `100` | `NEON_TARGET_COMPUTE_CU_HOURS` | `75` | CU-hours |
| Upstash Redis commands | `UPSTASH_MONTHLY_COMMANDS_LIMIT` | `500,000` | `UPSTASH_TARGET_COMMANDS_LIMIT` | `250,000` | commands |
| Inngest executions | `INNGEST_MONTHLY_EXECUTIONS_LIMIT` | `50,000` | `INNGEST_TARGET_EXECUTIONS_LIMIT` | `25,000` | executions |

## Policy Thresholds & Workload Classes

| Utilization / Projection | State | P0 Safety-Critical | P1 Interactive | P2 Scheduled | P3 Deferrable |
|---|---|---|---|---|---|
| `< 60%` | `healthy` | Allowed | Allowed | Allowed | Allowed |
| `60–80%` or proj `>=100%` | `conservation` | Allowed | Allowed | Throttled | Throttled |
| `80–95%` or proj `>=125%` | `restricted` | Allowed | Allowed | Reduced | Paused |
| `>= 95%` | `critical` | Reserved | Cache preferred | Paused | Paused |
| Provider unreachable | `unavailable` | Fail closed | Blocked | Blocked | Blocked |
| Usage unknown | `unknown` | Allowed | Allowed | Allowed | Paused (conservative) |

Hysteresis (`0.03` default) prevents mode flapping when stepping down from stricter states.

## Safe Defaults

- `DB_USAGE_FLUSH_INTERVAL_SECONDS=120` (skip Redis completely when no pending deltas exist)
- `DB_ASYNC_POOL_SIZE=5`, `DB_ASYNC_MAX_OVERFLOW=10`
- `DB_SYNC_POOL_SIZE=3`, `DB_SYNC_MAX_OVERFLOW=5`
- `DB_POOL_RECYCLE_SECONDS=300`, `DB_POOL_TIMEOUT_SECONDS=10`
