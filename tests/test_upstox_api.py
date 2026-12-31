from fastapi.testclient import TestClient
from datetime import datetime, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from main import app
from core.auth import get_api_key

client = TestClient(app)

def test_upstox_status_endpoint():
    response = client.get("/api/upstox/status")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "token_configured" in data

def test_paper_portfolio_endpoint():
    response = client.get("/api/upstox/paper/portfolio", headers={"X-API-Key": get_api_key()})
    assert response.status_code == 200
    data = response.json()
    assert "virtual_cash" in data or "cash" in data
    assert "positions" in data

def test_upstox_quotes_endpoint():
    response = client.get("/api/upstox/quotes")
    assert response.status_code == 200
    data = response.json()
    assert "quotes" in data

def test_upstox_quote_symbol_endpoint():
    response = client.get("/api/upstox/quote/RELIANCE")
    assert response.status_code == 200
    data = response.json()
    assert "symbol" in data
    assert "buy" in data
    assert "sell" in data

def test_upstox_scanners_endpoints():
    r1 = client.get("/api/upstox/scanner/orb")
    assert r1.status_code == 200
    assert "breakouts" in r1.json()

    r2 = client.get("/api/upstox/scanner/signals")
    assert r2.status_code == 200
    assert "signals" in r2.json()

def test_paper_trading_order_flow(monkeypatch):
    from api.upstox_trading import upstox_engine

    market_price = [2500.0]

    def quotes():
        price = market_price[0]
        return {"RELIANCE": {
            "symbol": "RELIANCE", "last_price": price, "bid": price - 0.5,
            "ask": price + 0.5, "volume": 1000,
            "last_trade_time": datetime.now(timezone.utc).isoformat(),
        }}

    monkeypatch.setattr(upstox_engine, "get_latest_quotes", quotes)
    # Reset portfolio first
    reset_resp = client.post("/api/upstox/paper/reset?initial_capital=500000.0", headers={"X-API-Key": get_api_key()})
    assert reset_resp.status_code == 200

    # Place order
    order_payload = {
        "symbol": "RELIANCE",
        "quantity": 10,
        "stop_loss": 2400.0,
        "target": 2600.0,
        "notes": "Test order",
        "entry_price": 2500.0,
        "idempotency_key": f"test-buy-{uuid4()}",
    }
    order_resp = client.post("/api/upstox/paper/order", json=order_payload, headers={"X-API-Key": get_api_key()})
    assert order_resp.status_code == 200
    pos = order_resp.json().get("position", {})
    assert pos.get("status") == "OPEN"
    pos_id = pos.get("id")

    # Close position
    market_price[0] = 2550.0
    close_resp = client.post(f"/api/upstox/paper/close/{pos_id}", json={"exit_price": 2550.0, "reason": "MANUAL", "idempotency_key": f"test-close-{uuid4()}"}, headers={"X-API-Key": get_api_key()})
    assert close_resp.status_code == 200
    closed_pos = close_resp.json().get("position", {})
    assert closed_pos.get("status") == "CLOSED"
    assert closed_pos.get("realized_pnl") > 0


@pytest.mark.asyncio
async def test_paper_order_rejects_missing_quote_without_committing_cash(monkeypatch, tmp_path):
    from api import upstox_trading
    from core.intraday.paper_trading import PaperTradingDesk
    from fastapi import HTTPException

    monkeypatch.setattr(upstox_trading, "paper_desk", PaperTradingDesk(storage_file=str(tmp_path / "desk.json")))
    monkeypatch.setattr(upstox_trading.upstox_engine, "get_latest_quotes", lambda: {})
    movement = AsyncMock()
    monkeypatch.setattr(upstox_trading.paper_repo, "apply_trade_cash_movement", movement)

    with pytest.raises(HTTPException, match="missing_quote"):
        await upstox_trading.execute_paper_order(
            upstox_trading.PaperOrderRequest(
                symbol="RELIANCE", quantity=10, stop_loss=2400, target=2600, entry_price=2500,
                idempotency_key="test-missing-quote-buy",
            )
        )
    movement.assert_not_awaited()


@pytest.mark.asyncio
async def test_paper_order_ledger_uses_validated_fill_price(monkeypatch, tmp_path):
    from api import upstox_trading
    from core.intraday.paper_trading import PaperTradingDesk

    desk = PaperTradingDesk(initial_capital=500_000, storage_file=str(tmp_path / "desk.json"))
    desk.risk_config = {"slippage_bps": 5}
    monkeypatch.setattr(upstox_trading, "paper_desk", desk)
    monkeypatch.setattr(upstox_trading.upstox_engine, "get_latest_quotes", lambda: {
        "RELIANCE": {
            "last_price": 2500, "bid": 2499.5, "ask": 2500.5, "volume": 1000,
            "last_trade_time": datetime.now(timezone.utc).isoformat(),
        },
    })
    movement = AsyncMock(return_value=(None, True, 474_987.5))
    monkeypatch.setattr(upstox_trading.paper_repo, "apply_trade_cash_movement", movement)

    result = await upstox_trading.execute_paper_order(
        upstox_trading.PaperOrderRequest(
            symbol="RELIANCE", quantity=10, stop_loss=2400, target=2600, entry_price=2500,
            idempotency_key="test-ledger-fill-buy",
        )
    )
    assert movement.await_args.kwargs["price"] == 2501.25
    assert result["position"]["entry_price"] == 2501.25
    assert desk.cash == 474_987.5


@pytest.mark.asyncio
async def test_paper_close_rejects_missing_quote_without_committing_cash(monkeypatch, tmp_path):
    from api import upstox_trading
    from core.intraday.paper_trading import PaperTradingDesk
    from fastapi import HTTPException

    desk = PaperTradingDesk(storage_file=str(tmp_path / "desk.json"))
    position = desk.execute_buy("RELIANCE", 1, 2400, 2600, entry_price=2500)
    monkeypatch.setattr(upstox_trading, "paper_desk", desk)
    monkeypatch.setattr(upstox_trading.upstox_engine, "get_latest_quotes", lambda: {})
    movement = AsyncMock()
    monkeypatch.setattr(upstox_trading.paper_repo, "apply_trade_cash_movement", movement)

    with pytest.raises(HTTPException, match="missing_quote"):
        await upstox_trading.close_paper_position(position["id"], upstox_trading.PaperCloseRequest(exit_price=2500, idempotency_key="test-close-missing-quote"))
    movement.assert_not_awaited()
    assert position["status"] == "OPEN"


@pytest.mark.asyncio
async def test_paper_close_ledger_uses_validated_fill_price(monkeypatch, tmp_path):
    from api import upstox_trading
    from core.intraday.paper_trading import PaperTradingDesk

    desk = PaperTradingDesk(initial_capital=500_000, storage_file=str(tmp_path / "desk.json"))
    desk.risk_config = {"slippage_bps": 5}
    position = desk.execute_buy("RELIANCE", 1, 2400, 2600, entry_price=2500)
    monkeypatch.setattr(upstox_trading, "paper_desk", desk)
    monkeypatch.setattr(upstox_trading.upstox_engine, "get_latest_quotes", lambda: {
        "RELIANCE": {
            "last_price": 2550, "bid": 2549.5, "ask": 2550.5, "volume": 1000,
            "last_trade_time": datetime.now(timezone.utc).isoformat(),
        },
    })
    movement = AsyncMock(return_value=(None, True, 500_048.725))
    monkeypatch.setattr(upstox_trading.paper_repo, "apply_trade_cash_movement", movement)

    result = await upstox_trading.close_paper_position(position["id"], upstox_trading.PaperCloseRequest(exit_price=2550, idempotency_key="test-close-ledger-fill"))
    assert movement.await_args.kwargs["price"] == pytest.approx(2548.725)
    assert result["position"]["exit_price"] == pytest.approx(2548.725)
    assert desk.cash == pytest.approx(500_048.725)

def test_backtest_endpoint():
    resp = client.post("/api/upstox/backtest", json={"symbol": "RELIANCE", "period": "1d"})
    assert resp.status_code == 200
    data = resp.json()
    assert "total_trades" in data
    assert "win_rate" in data

def test_market_depth_endpoint():
    resp = client.get("/api/market/depth/RELIANCE")
    assert resp.status_code == 200
    data = resp.json()
    assert "symbol" in data
    if "error" in data:
        assert data["error"] == "No market depth available"
    else:
        assert "bids" in data or "buy" in data
        assert "asks" in data or "sell" in data
