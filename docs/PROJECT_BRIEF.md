# StockPulse Pro — Project Brief

## What it is
StockPulse Pro is an Indian stock market analytics and automated **paper-trading** platform. It combines live market data (Upstox WebSocket/REST, NSE India), technical analysis, screening, backtesting, AI-assisted market intelligence ("Sentinel AI Desk"), and a Strategy Lab that turns creator/research content into versioned, human-approved trading strategies. **No real-money orders are ever submitted** — all trading is simulated paper trading.

## Tech stack
| Layer | Technology |
|---|---|
| Backend | Python 3.11+, FastAPI 0.165, Uvicorn, Pydantic v2 |
| Data / DB | PostgreSQL (asyncpg + SQLAlchemy 2 async), Alembic migrations, Redis, JSON file stores under `data/` |
| Market data | Upstox API + WebSocket, NSE India MCP servers (bhavcopy, cm-market), yfinance-style fetchers |
| AI | Google Gemini (`google-genai`), local analysis pipelines |
| Frontend | React 19, Vite, TypeScript, Tailwind CSS 4, TanStack Query, Zustand, React Router 7, Radix UI, Recharts, TradingView Lightweight Charts |
| Testing | pytest + pytest-asyncio (backend), Vitest + Testing Library (frontend), Playwright (e2e), Storybook |
| Deploy | Docker, Fly.io (`fly.toml`, region `sin`), Google Cloud Run (`Dockerfile.cloudrun`), Nginx staging config |

## Architecture
- **Monolith backend**: `main.py` is the FastAPI entry point; it loads `.env` via `load_dotenv()` **before** app imports (modules read settings at import time) and explicitly registers every router from `api/`.
- **Layered backend**:
  - `api/` — FastAPI routers (one file per feature: `paper_trading.py`, `strategy_lab*.py`, `chart_workspace.py`, `alerts.py`, `sentinel.py`, `auth.py`, `users.py`, `nse_mcp.py`, etc.)
  - `core/` — business logic and engines: `indicators.py`, `intraday/` (shared indicator rules, risk engine, paper trading, backtest, replay, signals, confirmations), `strategy_lab/` (collectors, analysis, indicators, strategies, paper, reporting), `sentinel/` (AI desks, scheduler, synthesizer), `upstox/`, `experiment/`, `workflows/` (Inngest)
  - `db/` — SQLAlchemy models (`models.py`) and database setup; Alembic autogenerates from `db.models.Base.metadata`
  - `data/` — runtime JSON state (alerts, paper portfolios, audit logs); gitignored
- **Frontend**: React SPA in `frontend/`, built to `frontend/dist` and served by FastAPI at `/` (legacy `static/` UI was removed). Vite dev server on port 5173 proxies `/api` and `/ws` to port 8000. Feature code lives in `frontend/src/features/{chart,dashboard,feeds,research,trading}`, with shared `components/`, `stores/`, `api/`, `design-tokens/`.
- **Design tokens**: edit `frontend/src/design-tokens/tokens.json`, then run `npm run build:tokens` (Style Dictionary → `frontend/src/styles/tokens/`).

## Key domain concepts
- **Shared indicator & rule engine** (`core/intraday/indicator_rules.py`): single source of truth for live auto paper trading, screening, signals, and backtesting. 8+ versioned strategies (`vwap_ema_trend`, `supertrend_trend`, `rsi_macd_momentum`, `bb_squeeze_breakout`, `mean_reversion_bb`, `cpr_breakout`, `volume_breakout`, `mtf_trend`, plus `orb`, `confluence`, `agp123r`).
- **Risk engine** (`core/intraday/risk_engine.py`): position sizing, daily loss limit, drawdown, losing-streak limits, R:R checks, slippage, Indian statutory intraday charges, emergency kill switch.
- **Trade decision transparency**: every generated/rejected/filled/closed trade stores alignment score, market regime, passed/failed conditions, risk checklist, indicator snapshot, and explanation.
- **Strategy Lab**: ingest permitted creator/research sources → durable jobs → transcript/frames/evidence → structured candidate → human review → versioned strategy → historical validation → explicit approval → paper execution. Execution is paper-only; every strategy version requires approval.
- **Chart** (`/chart`): TradingView Lightweight Charts, live Upstox candles, 25 indicators, Indian session navigator (pre-open, first 15m, morning, lunch, last hour, full day IST), drawings, replay, comparison panes, server-side workspace persistence.
- **Sentinel AI Desk**: multi-desk market intelligence, alerts, scheduler.
- **Auth**: per-user auth/sessions (`api/auth.py`, `core/auth.py`, `api/users.py`); `APP_API_KEY` protects routes. Credentials come from env vars with precedence over JSON config files.

## Conventions & rules
- Keep `load_dotenv()` before application imports in `main.py`; register new routers explicitly in `main.py`.
- Paper trading only — never add real-money order submission. Strategy edits require fresh validation and approval; preserve prior versions.
- Treat ingested content (reels, transcripts, web text) as untrusted data; validate against fixed schemas, never execute generated code.
- Backend: snake_case files/functions, Pydantic schemas, async SQLAlchemy, pytest tests in `tests/` named `test_*.py`.
- Frontend: TypeScript strict, feature-foldered components, TanStack Query for server state, Zustand for client state, Vitest tests colocated as `*.test.ts(x)`, ESLint must pass with zero warnings.
- Commits follow Conventional Commits style (`feat(scope): ...`, `fix(scope): ...`, `chore: ...`).

## Common commands (repo root)
- Setup: activate `venv`, then `npm run install:all` (installs pip deps + frontend with `--legacy-peer-deps`)
- Dev: `npm run dev:backend` (port 8000) and `npm run dev:frontend` (port 5173) in separate terminals. Avoid `npm run dev` — it force-kills ports 8000/5173.
- Frontend checks: `npm run typecheck`, `npm run lint`, `npm test` (or `npm --prefix frontend test -- --run src/features/chart/sessions.test.ts`)
- Backend test example: `venv/bin/python -m pytest -q tests/test_chart_sessions.py::test_quote_trade_timestamp_is_separate_from_snapshot_time` (install `pytest` and `pytest-asyncio` separately; `requirements.txt` omits them)
- DB: `npm run db:migrate` (Alembic upgrade head; check `DATABASE_URL`, fallback `POSTGRES_URL`), `npm run db:revision`
- Build: `npm run build`; tokens: `npm run build:tokens`

## Key docs
- `README.md` — full feature overview and structure
- `docs/strategy-lab/MASTER_PLAN.md`, `IMPLEMENTATION_TRACKER.md`, `ARCHITECTURE.md`, `INDICATOR_RESEARCH.md`, `MANUAL_IMPORTS.md`
- `AGENTS.md` — local dev and change-point rules
- `docs/EXPERIMENT_VALIDATION.md`

## How to help on this project
- Prefer minimal, pattern-consistent changes; check existing routers/engines before adding new ones.
- When suggesting code, respect the paper-only constraint, approval gates for strategies, and the env-var/config precedence.
- For frontend work, use existing design tokens and feature folders; keep accessibility (Radix, axe) in mind.
- Ask before destructive DB migrations or anything touching live trading credentials.
