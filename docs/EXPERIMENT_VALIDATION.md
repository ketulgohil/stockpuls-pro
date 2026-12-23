# Paper experiment: validation operations

The two per-user LaunchAgents installed by `venv/bin/python scripts/install_experiment_validation.py`
are `local.stockpulse.validation.worker` and `local.stockpulse.validation.watchdog`.
Install once on a Mac set to IST. The installer refuses to overwrite existing agents.
The worker runs daily at 08:55 local time, checks the exchange calendar, and exits
after reconciliation. It also starts on login during the session. Unsuccessful
exits trigger a retry with a 120-second launch throttle. The watchdog runs
independently while logged in. Both jobs use the project venv and checkout.

Keep the Mac plugged in, logged in, awake at 08:55 and connected to the internet.
The validation worker requests protection from idle sleep while running. This
cannot prevent lid closure, shutdown or loss of connectivity. Ensure the
Upstox token in `.env` is current before preflight. Desktop notification
visibility depends on macOS notification settings. There is no remote monitor
for a sleeping or disconnected Mac.

## StockPulse Pro

Open [Paper Trading → Experiment](http://stockpulse.local/paper-trading/experiment)
in StockPulse Pro. The tab uses the main StockPulse API. The experiment ledger
remains separate from manual paper trading. Closing the browser does not stop
the worker or watchdog.

Exports stream the full selected CSV dataset or the complete JSON journal and
require API-key authentication (`X-API-Key` or `Authorization: Bearer <key>`).
`date=YYYY-MM-DD` selects an IST date. Positions use their entry session;
orders use creation time, fills execution time and controls the change time.

## Review

`venv/bin/python -m core.experiment review` shows validation dates with
post-close reports. For a forward trial use `review --db-path data/experiment/experiment.db`.
The dashboard reports dates separately from clean dates. A clean date requires
3,750 symbol-intervals with fresh depth, 3,300 entry decisions, no heartbeat
gap over 20 seconds, a complete benchmark and 3,750 reconciled bars without
discrepancies. Inspect the daily logs for failed starts and missing dates.
These checks do not authorize trading.

### Verify fees

The NSE transaction rate follows [Upstox pricing](https://upstox.com/pricing/)
from March 2026. The account's read-only brokerage calculator returned 0.06%
capped at ₹20 on 19 December 2026. The same brokerage assumption applies to
the March schedule for simulation. Verify it for the actual account and period.
Charges accrue per order across partial fills.

For redacted NSE equity intraday notes, prepare one row per executed order,
using the weighted average fill price. Use this CSV header:

```csv
date,side,quantity,price,brokerage,exchange,sebi,gst,stt,stamp_duty,total
```

Use ISO dates, BUY/SELL and plain rupee amounts. Keep the file outside the
repository. Run `venv/bin/python -m core.experiment check-costs /path/to/fees.csv`.
It reports differences by component and requires both sides. If only daily
aggregate taxes are supplied, reconcile them separately; do not invent per-order
allocations. The command never enables the forward worker.

### Operational review

- Inspect `data/experiment/validation.jsonl`, `worker.log`, `watchdog.log` and
  their `-errors.log` files. The worker log contains the daily JSON report.
- `data/experiment/validation.db` holds validation evidence only. The API
  uses it when no forward database or explicit `EXPERIMENT_DB_PATH` exists.
  Use Paper Trading → Experiment with the updated backend and frontend.
- Each five-minute interval records the number of symbols with at least one
  fresh distinct two-sided quote. Check all 75 buckets per regular session,
  heartbeat interruptions, rejects, and provider OHLCV differences. Polling
  can miss intrabar moves even with complete interval coverage.
- The benchmark compounds NIFTY 50 regular-session open-to-close ratios across
  recorded dates. Missing index bars make the comparison unavailable.
- After five market sessions, review coverage and reconciliation manually.
  No automatic promotion occurs. Verify brokerage and statutory charges against
  redacted contract notes before a separately approved forward trial.

## Stop validation

Unload both jobs before switching environments:

```sh
launchctl bootout "gui/$(id -u)/local.stockpulse.validation.worker"
launchctl bootout "gui/$(id -u)/local.stockpulse.validation.watchdog"
```

Move the corresponding `local.stockpulse.validation.*.plist` files out of
`~/Library/LaunchAgents/` to keep them unloaded after the next login. Preserve
the validation database and reports separately from replay and forward results.
