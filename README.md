# 📈 StockPulse Pro

An **Indian Stock Market Analytics & Automated Paper Trading Platform** built with **FastAPI**, **React 19 + Vite + TypeScript + Tailwind CSS**, and **TradingView Lightweight Charts**.

![Python](https://img.shields.io/badge/Python-3.11+-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-green)
![React](https://img.shields.io/badge/React_19-Vite_+_TS-61dafb)
![License](https://img.shields.io/badge/License-MIT-yellow)

---

## ✨ Key Features

### 🤖 Automated Indicator-Driven Paper Trading
- **Shared Indicator & Rule Engine** (`core/intraday/indicator_rules.py`) powering live auto paper trading, screening, signal generation, and backtesting from a single source of truth.
- **8 Configurable, Versioned Indicator Strategies** (plus `orb`, `confluence`, `agp123r`, and daily confirmation setups):
  - `vwap_ema_trend` — VWAP + EMA 9/21 + RSI + Supertrend + ADX + RVOL + HTF trend
  - `supertrend_trend` — Supertrend + ADX + RVOL + HTF
  - `rsi_macd_momentum` — RSI + MACD + EMA 9/21 + MFI
  - `bb_squeeze_breakout` — Bollinger Band squeeze breakout + RVOL + OBV
  - `mean_reversion_bb` — Mean reversion (Bollinger Bands + RSI + Stochastic)
  - `cpr_breakout` — Central Pivot Range breakout + VWAP + RVOL + Supertrend
  - `volume_breakout` — High-volume breakout + trend confirmation
  - `mtf_trend` — Multi-timeframe (5m / 15m) trend alignment
- **Market-Regime Strategy Selection** (`multi`, `fixed`, `regime_auto`) detecting trending, sideways, consolidation, breakout, high-volatility, and conflicting regimes.
- **Indicator-Based Exits & Trailing Stops**: Supertrend reversal, EMA 9/21 crossover, VWAP breakdown/breakout, RSI deterioration, MACD reversal, HTF trend reversal, regime shift, alignment decay, max holding period, and strictly tightening ATR trailing stops.
- **Risk Management & Kill Switch** (`core/intraday/risk_engine.py`): dynamic risk-based position sizing, daily loss limit, max drawdown, consecutive losing streak, max open/daily positions, min R:R, min stop distance, slippage simulation, Indian statutory intraday charges, and emergency kill switch.
- **Trade Decision Transparency**: every generated, rejected, filled, and closed trade records alignment score, market regime, passed/failed indicator conditions, risk checklist, indicator snapshot, and human-readable explanation.
- **Multi-Lot Weighted-Average Cost Basis** & atomic JSON persistence (`.tmp` + `os.replace`) with UUID-based journal order IDs.
- **No real-money orders are submitted** — paper trading is strictly simulated.

### 📊 Interactive React Chart (`/chart`)
- **TradingView Lightweight Charts** with live Upstox WebSocket candles, stale-quote detection, and IST timestamps.
- **25 Built-In Indicators**:
  - Overlays: `VWAP`, `EMA`, `SMA`, `Bands`, `Supertrend`, `Pivot Points`, `CPR`, `ORB`, `Fibonacci Retracement`, `Ichimoku Cloud`, `Volume Profile`, `Volume`, `AGP123R 1-2-3`
  - Separate oscillator panes: `RSI`, `MACD`, `ATR`, `ADX`, `Relative Volume` (with 1.5× surge line), `OBV`, `MFI`, `Stochastic`, `Stochastic RSI`, `BB Width`, `Open Interest`, `MSFG Bubble V1`
- **Indian Session Navigator** in the chart footer: one-click zoom to **Pre-open** (`09:00–09:15`), **First 15m** (`09:15–09:30`), **Morning** (`09:15–11:30`), **Lunch** (`11:30–13:30`), **Last hr** (`14:30–15:30`), and **Full day** (`09:00–15:30 IST`).
- **Drawings, Replay, Comparison Panes & Paper Risk Overlays** with responsive bottom-sheet drawing tools on narrow screens.
- **Authenticated Server-Side Workspace Persistence & Unified Audit History** (`/api/chart/workspace`, `/api/chart/audit`) tracking alerts, drawings, layouts, and trading actions.
- **Light & Dark Theme Toggle** in the Topbar that syncs cleanly with the chart canvas (`Follow terminal`, plus manual `Dark chart` / `Light chart` overrides).

### 🔍 Market Analysis, AI & Monitoring
- **Live Market Data**: Upstox WebSocket streaming, market session schedule, pulse gauge, volume alerts, depth, and option chain.
- **Sentinel AI Desk**: multi-desk market intelligence and alerts.
- **Strategy Lab**: indicator registry, video/document ingestion, analysis, reporting, and shadow-mode strategy testing.
- **Screener, Signals, Backtest, Heatmap, Compare, Watchlist, Portfolio & Tools (incl. IPO scorecard)**.
- **Telegram & Browser Alerts**: opt-in paper trade notifications and price alerts with env-var credential precedence.
- **PWA**: network-first navigation with offline fallback (API responses are never cached by the service worker).

---

## 🚀 Quick Start

Optional Redis cache configuration, Upstash TLS setup, key TTLs and rollback: [Redis operations](docs/redis-operations.md).

### Backend (FastAPI)

```bash
# 1. Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables in .env
#    APP_API_KEY=...          # Required for protected routes
#    UPSTOX_ACCESS_TOKEN=...  # For live quotes & candles
#    TELEGRAM_BOT_TOKEN=...   # Optional, takes precedence over data/telegram_config.json
#    GEMINI_API_KEY=...       # Optional, for AI analysis & chat

# 4. Run the API server
python3 -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### Frontend (React 19 + Vite)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` (dev) or `http://localhost:8000` (backend API / docs at `/docs`).

---

## 📁 Project Structure

```text
stockpuls-pro/
├── api/                         # FastAPI route handlers
│   ├── paper_trading.py         # Auto paper trial, strategies, risk, decisions, backtest
│   ├── chart_workspace.py       # Authenticated chart workspace persistence & audit history
│   ├── alerts.py                # Price/indicator alerts & Telegram delivery
│   ├── export.py                # Authenticated CSV exports
│   ├── gemini.py                # Protected & bounded Gemini AI endpoints
│   └── ...
├── core/                        # Core engines
│   ├── indicators.py            # Unified indicators (EMA, RSI, MACD, Supertrend, ADX, CPR, RVOL, BB squeeze, etc.)
│   ├── intraday/
│   │   ├── indicator_rules.py   # Shared strategy rules, regime detector, exits, trailing stop
│   │   ├── risk_engine.py       # Dynamic sizing, risk checks, slippage, kill switch
│   │   ├── paper_trial.py       # Automated intraday paper trading engine
│   │   ├── paper_trading.py     # Base paper trading desk (atomic persistence)
│   │   └── replay.py            # Strategy replay & statutory Indian intraday costs
│   ├── strategy_lab/            # Strategy Lab modules & isolated SQLite DB
│   ├── upstox/                  # Upstox REST client & WebSocket stream
│   ├── auth.py                  # API key authentication
│   └── telegram.py              # Telegram Bot API (env vars take precedence)
├── frontend/                    # React 19 + Vite + TypeScript + Tailwind CSS app
│   ├── public/sw.js             # PWA service worker (never caches /api/*)
│   └── src/
│       ├── components/layout/   # AppShell, Sidebar, Topbar (with light/dark theme toggle)
│       ├── components/paper-trading/  # AutoTradeConfig (Control Panel, Risk, Decision Log)
│       ├── features/chart/      # Indicators, overlays, Indian session navigator, workspace sync
│       └── pages/               # Dashboard, Chart, PaperTrading, Backtest, Sentinel, etc.
├── tests/                       # Backend pytest suites
├── docs/                        # Feature specs, Strategy Lab docs, architecture notes
├── main.py                      # FastAPI entry point & background loops
├── Dockerfile
├── fly.toml                     # Fly.io config with /health HTTP check
└── requirements.txt
```

---

## 🔌 Key API Endpoints

### Auto Paper Trading (`/api/paper/auto-trial`)
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/paper/auto-trial` | GET / PUT | Review status / enable or pause new entries |
| `/api/paper/auto-trial/strategies` | PUT | Switch strategies between `shadow` and `live` |
| `/api/paper/auto-trial/indicators/catalog` | GET | Entry/exit conditions, market regimes & selection modes |
| `/api/paper/auto-trial/strategies/configs` | GET | All configurable indicator strategy definitions |
| `/api/paper/auto-trial/strategies/{id}` | PUT | Update & version an indicator strategy |
| `/api/paper/auto-trial/risk-config` | GET / PUT | Risk limits, slippage & regime selection mode |
| `/api/paper/auto-trial/kill-switch` | POST | Trigger or reset emergency kill switch |
| `/api/paper/auto-trial/decisions` | GET | Filterable trade decision transparency log |
| `/api/paper/auto-trial/analytics/strategies` | GET | Strategy-wise performance & regime breakdown |
| `/api/paper/auto-trial/backtest` | POST | Backtest using the shared indicator rule engine |

### Chart Persistence & Health
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/chart/workspace` | GET / PUT | Authenticated server-side chart workspace storage |
| `/api/chart/audit` | GET / POST | Unified audit history (`alert`, `drawing`, `layout`, `trading`) |
| `/health` | GET | Dependency-aware health check (`upstox_engine_running`, `paper_trial_status`) |
| `/metrics` | GET | Prometheus metrics |

---

## 🔐 Security Notes

- Set `APP_API_KEY` in `.env` before deployment. In `ENVIRONMENT=production`, public `/api/auth/setup` is disabled.
- Secrets (`data/telegram_config.json`, `data/gemini_config.json`, `data/auth_config.json`, `.env`) are gitignored; `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and `GEMINI_API_KEY` env vars take precedence over local config files.
- Ephemeral generated API keys are never logged in plaintext.
- Protected endpoints (including `/api/export/portfolio/csv`, `/api/experiment/export`, `/api/gemini/analyze`, `/api/gemini/chat`, `/api/chart/workspace`, `/api/chart/audit`, and `/api/paper/auto-trial/*`) require `X-API-Key` or `Authorization: Bearer <key>`.

---

## 🧪 Testing

```bash
# Backend tests (paper trading, indicators, Telegram, chart workspace)
./venv/bin/python -m pytest tests/test_paper_trading.py tests/test_paper_trial.py tests/test_paper_trading_analytics.py tests/test_indicator_paper_trading.py tests/test_paper_telegram.py tests/test_chart_workspace.py -v

# Frontend type check & unit tests
cd frontend
npx tsc --noEmit
npx vitest run
```

---

## ⚠️ Important Notes

- **Market Hours**: NSE regular session runs `09:15–15:30 IST` (Mon–Fri).
- **Educational Use Only**: Not financial advice. All automated trading runs in simulated paper trading mode only.
- **License**: MIT — see [LICENSE](LICENSE) if included.
