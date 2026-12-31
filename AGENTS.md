# StockPulse Pro

## Local development

- From the repo root, activate `venv` before `npm run install:all`. It runs `pip` in the active environment and installs `frontend/` dependencies with `--legacy-peer-deps`.
- Run `npm run dev:backend` and `npm run dev:frontend` in separate terminals. Combined `npm run dev` force-kills processes using ports 8000 and 5173 on startup and exit.
- FastAPI (`main:app`, port 8000) serves the built React SPA from `frontend/dist` at `/`. For React changes, open Vite on port 5173. It proxies `/api` and `/ws` to port 8000 by default; check `VITE_API_URL` and `VITE_WS_URL` for overrides.

## Change points

- Keep `load_dotenv()` before application imports in `main.py`; modules read settings at import time. Register new `api/` routers explicitly there. Some endpoints are defined directly in `main.py`.
- Alembic autogenerates from `db.models.Base.metadata`. Check `DATABASE_URL` (fallback `POSTGRES_URL`) before running `npm run db:migrate`.
- Edit `frontend/src/design-tokens/tokens.json`, then run `npm run build:tokens`. The `.mjs` Style Dictionary config generates `frontend/src/styles/tokens/`.

## Strategy Lab

- Start with the [implementation tracker](docs/strategy-lab/IMPLEMENTATION_TRACKER.md) and [architecture](docs/strategy-lab/ARCHITECTURE.md); see [manual imports](docs/strategy-lab/MANUAL_IMPORTS.md) for inbox operations. Update the tracker with verification results as work progresses.
- See [indicator research](docs/strategy-lab/INDICATOR_RESEARCH.md) for reel evidence. Keep execution paper-only and require approval for each strategy version.

## Focused checks from the repo root

- Python: `venv/bin/python -m pytest -q tests/test_chart_sessions.py::test_quote_trade_timestamp_is_separate_from_snapshot_time`. Install `pytest` and `pytest-asyncio` separately; `requirements.txt` omits both. `tests/conftest.py` loads `.env` before defaulting `TESTING` to `1`.
- Root `npm test` runs only Vitest. For a single run: `npm --prefix frontend test -- --run src/features/chart/sessions.test.ts`. Omit the path for all `src/**/*.test.{ts,tsx}` files. `frontend/e2e/` is outside this suite.
- `tests/test_frontend_markup.py` checks the React frontend shell. For React, root `npm run typecheck` and `npm run lint` target `frontend/`; lint allows zero warnings.
