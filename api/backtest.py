from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from core.backtest import backtest_rsi, backtest_macd, backtest_sma_crossover
from core.cache import Cache, cached

router = APIRouter(prefix="/api/backtest", tags=["backtest"])

# Cache instances - backtest results can be cached longer since they're based on historical data
_backtest_cache = Cache(ttl_seconds=3600, namespace="backtest-results")  # 1 hour


class BacktestRequest(BaseModel):
    symbol: str
    strategy: str = "rsi"
    period: str = "1y"
    rsi_buy: float = 30
    rsi_sell: float = 70
    fast_period: int = 20
    slow_period: int = 50
    initial_capital: float = Field(100000, gt=0, allow_inf_nan=False)


@cached(_backtest_cache)
def _run_backtest_cached(request: BacktestRequest):
    if request.strategy == "rsi" and not 0 <= request.rsi_buy < request.rsi_sell <= 100:
        raise HTTPException(400, "RSI thresholds must be ordered between 0 and 100")
    if request.strategy == "sma" and not 1 <= request.fast_period < request.slow_period:
        raise HTTPException(400, "The fast SMA period must be positive and shorter than the slow period")
    if request.strategy == "rsi":
        result = backtest_rsi(
            request.symbol,
            request.period,
            request.rsi_buy,
            request.rsi_sell,
            request.initial_capital
        )
    elif request.strategy == "macd":
        result = backtest_macd(
            request.symbol,
            request.period,
            request.initial_capital
        )
    elif request.strategy == "sma":
        result = backtest_sma_crossover(
            request.symbol,
            request.period,
            request.fast_period,
            request.slow_period,
            request.initial_capital
        )
    else:
        result = {"error": "Unknown strategy. Use: rsi, macd, or sma"}
    
    return result


@router.post("")
def run_backtest(request: BacktestRequest):
    return _run_backtest_cached(request)
