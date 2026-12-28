# R11 Portfolio Risk Intelligence Design

## Intent

Complete the existing Portfolio Risk Intelligence feature without creating a
second execution or risk system. The dashboard and `/risk-summary` endpoint
must use server-authoritative account state, expose explicit data-quality
limits, and make validated portfolio breaches available to the existing
pre-trade gate.

## Goals

- Persist a per-account equity high-water mark and use it for drawdown.
- Supply explicit sector mappings from server configuration/state.
- Refresh or identify stale/missing current marks without substituting them
  silently.
- Compute pairwise correlation only from synchronized, valid return series and
  expose its availability and observations.
- Apply validated portfolio-level breaches to automated-trial pre-trade checks.
- Keep manual and automated paper accounts isolated.
- Extend the dashboard to show data-quality, sector, and correlation status.

## Non-goals

- Replacing `core.intraday.risk_engine` or the existing risk API.
- Treating planned stop risk as a guaranteed loss cap.
- Inferring sectors from symbols or market prices.
- Computing correlation from unsynchronized or fabricated returns.
- Adding live brokerage enforcement or changing paper order persistence.

## Constraints

- Existing desk JSON persistence and execution workflows remain the storage
  boundary.
- Risk calculations remain server-authoritative.
- Missing/stale marks, missing sectors, and insufficient correlation samples
  are explicit flags; they do not become synthetic values.
- A risk breach blocks new automated entries only through the existing
  `validate_risk_checks()` path. Risk-reducing exits remain executable.
- Existing account selection and API authentication behavior remain intact.

## Approaches

1. **Shared risk snapshot (selected):** persist HWM in each desk's existing
   state, provide explicit server-side sector and synchronized-return inputs,
   enrich the existing summary, and add one portfolio-breach check to the
   current pre-trade gate. This is the smallest safe change and preserves
   current execution paths.
2. **Dedicated risk-state repository:** create a new history store for marks,
   sectors, returns, and HWM. This would improve auditability but introduces
   migration and lifecycle complexity not required for the current gap.
3. **Dashboard-only enrichment:** derive risk data in React. Rejected because
   client-side calculations cannot safely enforce pre-trade risk.

## Design

### Authoritative risk state

Each paper account persists `equity_high_water_mark` alongside its existing
state. On every authoritative account update, the mark is:

```text
max(previous_high_water_mark, current_equity, initial_capital)
```

The summary reports whether the HWM is persisted and the timestamp of the
latest equity mark. Legacy state without a HWM is initialized from
`max(initial_capital, current_equity)` and flagged as initialized rather than
treated as historical truth.

### Marks and data quality

Current prices are accepted only when finite and positive and when their
timestamp is within the configured freshness window. Missing or stale marks
remain unavailable in the summary; exposure and equity calculations use the
existing conservative fallback only where the current contract requires a
numeric snapshot, while returning explicit `missing_marks`,
`stale_marks`, and `data_quality` fields.

### Sectors and correlation

Sector mappings are supplied by server-owned configuration, never inferred in
the browser. Unknown symbols are retained under `UNKNOWN` and listed
explicitly. Correlation input is a mapping of symbol to synchronized return
observations. The server calculates only valid equal-length pairs meeting the
minimum observation threshold and returns pair values plus observation counts;
otherwise it returns an unavailable status and reason.

### Pre-trade integration

Before an automated trial entry is approved, the server computes the current
portfolio risk summary from the same account state used for execution. Any
validated breach relevant to new exposure is added to the existing risk-check
result as a failed portfolio check with a machine-readable reason. Missing
data alone is not silently treated as safe; configured policy determines
whether an unavailable required input blocks the entry. Exit and risk-reducing
paths are unchanged.

### Dashboard

The existing panel keeps account selection and adds:

- HWM and drawdown data-quality state.
- Sector exposure and unknown-sector warning.
- Current-mark freshness/unavailable warning.
- Correlation availability, observation count, and pair values when present.
- Portfolio breach badges distinct from data-quality warnings.

## Acceptance criteria

- Restarting either paper desk preserves its equity HWM.
- HWM never decreases and drawdown is calculated from the persisted peak.
- `/risk-summary` includes explicit stale/missing mark, sector, and
  correlation status.
- Correlations are absent/flagged when returns are unsynchronized or
  insufficient, and deterministic when valid.
- Automated entries are blocked by validated portfolio breaches through the
  existing risk-check result.
- Risk-reducing exits still execute when a portfolio breach exists.
- Manual and automated account summaries remain isolated.
- Existing risk and dashboard tests continue to pass.
