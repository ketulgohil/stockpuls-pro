# Paper portfolio outage visibility — hotfix design

## Intent and boundaries

Prevent a Railway restart during Neon quota exhaustion from turning a failed
paper-account load into a successful empty portfolio. The user approved the
strict snapshot policy: an unverified legacy file must **not** be displayed as
the current account. PostgreSQL remains authoritative; Redis is optional and
never authorizes a mutation. This hotfix does not migrate, restore, reset,
resume, merge, deploy, or change production data/configuration.

## Approaches

1. **Strict verified read-only snapshot (chosen):** preserve the last
   post-commit account view with account identity, revision/version, reset
   generation, timestamp and integrity information. Display it only when its
   provenance and consistency can be verified. Otherwise return
   `unavailable`, never `fresh` with empty positions.
2. Best-effort legacy JSON fallback (rejected): shows older accounts sooner,
   but cannot prove a file predates neither a reset nor an uncommitted write.
3. PostgreSQL-only failure response (rejected): safely blocks execution but
   loses visibility even when a verified committed view exists.

## Data and execution contract

- A **fresh** portfolio comes only from PostgreSQL; a genuinely empty
  authoritative account may show zero positions.
- A **stale** portfolio is a validated, account-scoped, post-commit local
  snapshot on `/app/data` (or the configured equivalent). Verify payload
  structure, account identity, revision/version, reset generation, and
  snapshot integrity. Never silently promote the existing bare
  `paper_auto_trial.json` or `paper_trading_portfolio.json`: retain them
  untouched for owner-led recovery if provenance is missing.
- An **unavailable** portfolio has neither a successful authoritative read
  nor a verified snapshot. It must not be rendered as an empty portfolio.
- Keep manual and auto-trial identities and snapshot files distinct. A
  read-only recovery object may contain cash, positions (open and closed),
  historical data already present in the committed snapshot, P&L and strategy
  settings. Where history cannot be verified, show it as unavailable rather
  than inventing entries.
- Only write a snapshot after a successful PostgreSQL commit/read. Use an
  atomic replacement with revision/generation checks; never overwrite a
  newer valid snapshot with an older or uninitialized account. File/Redis
  failures must not change the authoritative write result.
- Preserve execution-control deny markers and existing approval/idempotency
  gates. Stale/unavailable reads authorize **no** orders, closes, resets,
  capital changes or automated execution. Reconnect refreshes the display
  but never clears suspension; explicit owner reconciliation is required.

## Response and UI

Account reads include `data_status`, `data_source`, snapshot/sync time and
execution suspension/reconciliation information without changing existing
position payloads on healthy responses. On outage, return a verified stale
view with a prominent warning and disabled mutations, or a documented
unavailable response. The dashboard, auto-trading screens and manual paper
portfolio distinguish empty/fresh from stale/unavailable; cached previous
data is retained only as explicitly stale, never presented as fresh.

## Recovery and efficiency

Use a single bounded, jittered retry/backoff per account for health probes;
avoid per-request retry storms, repeated snapshot writes and Redis dependency
for account reads. On reconnect reload PostgreSQL (including revision zero),
compare identity, generation, positions, cash and receipts with the snapshot,
report discrepancies, and retain suspension until authorized resume. Redis
configuration diagnosis remains read-only: check URL scheme/TLS,
sync/async initialization, namespace and observed errors without exposing
secrets or changing production settings.

## Verification and handoff

Reproduce the 200/empty failure first, then regress healthy/outage/restart,
snapshot corruption and generation mismatch, isolation, persistence failure,
reconnect and execution gates, plus UI status/controls. Run complete backend
and frontend suites in isolated environments. Provide a read-only production
inventory/checklist and a separate owner-approved recovery plan for records
that exist only in legacy files. No automated test connects to production.

## Implementation calls to validate against `main`

Use the existing state-store and repository commit boundaries, not Redis or a
new execution ledger. A self-contained verified snapshot artifact avoids
changing the shape of legacy JSON caches. If an account has no durable
reset-generation/identity marker that can be verified offline, fail
unavailable until PostgreSQL connectivity permits validation; this is the
intentional cost of the chosen strict policy.
