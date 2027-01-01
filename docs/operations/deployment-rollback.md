# Deployment & Rollback Runbook (Production Foundation v3)

Each phase on `feat/production-foundation-v3` is committed independently so changes can be rolled back surgically without reverting unrelated work.

## Commits & Rollback Commands

| Phase | Scope | Rollback |
|---|---|---|
| Phase 1 & 3 | `core/resources/` observability, budgets, policy engine | `git revert bfa66d6` |
| Phase 2 | Shared sync Redis pool, circuit breaker, idle usage flush skip | `git revert 2e4dbf3` |
| Phase 4/5 | Async `/health`, bounded DB pools & `_live_price_cache`, offloaded routes | `git revert 95699f6` |
| Phase 9 (API) | Operator-only `GET /api/resources/status` | Revert latest API commit |

## Pre-Deploy Checklist

- Verify `REDIS_URL` uses `rediss://` for Upstash (`validate_redis_url`).
- Verify `DB_USAGE_FLUSH_INTERVAL_SECONDS` is set in `60–300` (default `120`).
- Verify `/health` returns `200` promptly and `/ready` accurately reports dependency readiness.
- Never run database migrations, flush Redis, clear `.execution-block`, or reset virtual paper accounts during rollout.

## Strict Safety Reminders

- Paper-only execution must remain enforced.
- Human approval gates for strategy versions must remain intact.
- Execution suspension persists across restarts and reconnects until explicit reconciliation and resume.
