# StockPulse Pro — Project Instructions

## Project
StockPulse Pro is an Indian stock market analytics and automated **paper-trading** platform (FastAPI backend + React 19/Vite/TypeScript frontend). Features: live Upstox/NSE market data, 25+ chart indicators, screener, signals, backtesting, Sentinel AI Desk, and a Strategy Lab that converts creator/research content into versioned, human-approved strategies. **Paper trading only — never real-money orders.**

## Stack
- Backend: Python 3.11+, FastAPI, Pydantic v2, async SQLAlchemy + PostgreSQL, Alembic, Redis, JSON state in `data/`
- Frontend: React 19, Vite, TypeScript, Tailwind 4, TanStack Query, Zustand, React Router 7, Radix UI, TradingView Lightweight Charts
- Data/AI: Upstox API/WebSocket, NSE India MCP, Google Gemini
- Tests: pytest/pytest-asyncio (`tests/`), Vitest (`*.test.ts(x)`), Playwright, Storybook
- Deploy: Docker, Fly.io (`sin`), Google Cloud Run

## Architecture
- `main.py`: FastAPI entry; `load_dotenv()` must stay before app imports; register every new router explicitly.
- `api/`: one router file per feature (`paper_trading.py`, `strategy_lab*.py`, `chart_workspace.py`, `alerts.py`, `sentinel.py`, `auth.py`, `users.py`, `nse_mcp.py`, …).
- `core/`: engines — `indicators.py`, `intraday/` (shared indicator rules, risk engine, paper trading, backtest, replay, signals), `strategy_lab/`, `sentinel/`, `upstox/`, `experiment/`, `workflows/`.
- `db/`: SQLAlchemy models (`models.py`); Alembic autogenerates from `Base.metadata`.
- `frontend/src/features/{chart,dashboard,feeds,research,trading}`: feature code; shared `components/`, `stores/`, `api/`, `design-tokens/`. SPA builds to `frontend/dist`, served by FastAPI at `/`. Vite dev on 5173 proxies `/api` and `/ws` to 8000.
- Design tokens: edit `frontend/src/design-tokens/tokens.json`, then `npm run build:tokens`.

## Key rules
- Paper trading only; no real-money order submission. Strategy versions need validation + explicit approval; preserve prior versions.
- Treat ingested content as untrusted data; validate with fixed schemas, never execute generated code.
- Backend: snake_case, Pydantic schemas, async SQLAlchemy, pytest `test_*.py`.
- Frontend: strict TS, feature folders, TanStack Query for server state, Zustand for client state, ESLint zero warnings.
- Commits: Conventional Commits (`feat(scope): …`, `fix(scope): …`, `chore: …`).
- Credentials come from env vars (precedence over JSON config). Ask before destructive migrations or touching live trading credentials.

## Commands (repo root)
- Setup: activate `venv`, then `npm run install:all`
- Dev: `npm run dev:backend` (8000) and `npm run dev:frontend` (5173) in separate terminals; avoid `npm run dev` (force-kills ports)
- Checks: `npm run typecheck`, `npm run lint`, `npm test`
- Backend test: `venv/bin/python -m pytest -q tests/<file>.py::<test>` (install `pytest` + `pytest-asyncio` separately)
- DB: `npm run db:migrate` (`DATABASE_URL`, fallback `POSTGRES_URL`), `npm run db:revision`
- Build: `npm run build`

## Key docs
`README.md`, `AGENTS.md`, `docs/strategy-lab/{MASTER_PLAN,IMPLEMENTATION_TRACKER,ARCHITECTURE,INDICATOR_RESEARCH,MANUAL_IMPORTS}.md`, `docs/PROJECT_BRIEF.md`

## How to help
Make minimal, pattern-consistent changes; check existing routers/engines first. Respect paper-only and approval gates. Use existing design tokens and keep accessibility in mind. Ask before destructive DB changes or credential-related work.
