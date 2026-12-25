"""Tests for SP-05 transactional paper ledger, fee accounting, archival resets, and equity curve."""

import json
import os
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.intraday.paper_trading import PaperTradingDesk
from core.paper_trading_repo import PaperTradingRepo


def _order(symbol, side, qty, price, day, fees=0.0, order_id="o", order_type=None):
    return SimpleNamespace(
        id=order_id,
        symbol=symbol,
        side=side,
        order_type=order_type or side,
        quantity=float(qty),
        price=float(price),
        fees=float(fees),
        filled_at=datetime(day.year, day.month, day.day, 10, 0, 0),
    )


def test_failed_save_rolls_back_and_raises(tmp_path: Path, monkeypatch):
    storage = tmp_path / "desk.json"
    desk = PaperTradingDesk(initial_capital=100_000.0, storage_file=str(storage))

    def boom(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        desk.execute_buy("RELIANCE", 10, 2400.0, 2600.0, entry_price=2500.0)

    # Cash and positions rolled back cleanly on failed write
    assert desk.cash == 100_000.0
    assert desk.positions == []


def test_manual_custom_price_explicitly_labelled(tmp_path: Path):
    storage = tmp_path / "manual.json"
    desk = PaperTradingDesk(initial_capital=100_000.0, storage_file=str(storage))
    pos = desk.execute_buy("TCS", 5, 3900.0, 4200.0, entry_price=4000.0)
    assert pos["price_source"] == "manual_custom"


def test_archive_and_reset_preserves_prior_state(tmp_path: Path):
    storage = tmp_path / "desk_reset.json"
    desk = PaperTradingDesk(initial_capital=100_000.0, storage_file=str(storage))
    desk.execute_buy("INFY", 10, 1400.0, 1600.0, entry_price=1500.0)

    archive_path = desk.archive_and_reset(200_000.0)
    assert archive_path is not None
    assert Path(archive_path).is_file()
    archived = json.loads(Path(archive_path).read_text(encoding="utf-8"))
    assert archived["cash"] == 85_000.0
    assert len(archived["positions"]) == 1
    assert archived["positions"][0]["symbol"] == "INFY"

    assert desk.cash == 200_000.0
    assert desk.initial_capital == 200_000.0
    assert desk.positions == []


def test_closed_trades_subtract_prorated_fees_on_partial_fills():
    orders = [
        _order("RELIANCE", "BUY", 10, 100.0, date(2026, 12, 1), fees=10.0, order_id="b1"),
        _order("RELIANCE", "SELL", 4, 110.0, date(2026, 12, 2), fees=4.0, order_id="s1"),
        _order("RELIANCE", "SELL", 6, 120.0, date(2026, 12, 3), fees=6.0, order_id="s2"),
    ]
    trades = PaperTradingRepo.reconstruct_closed_trades(orders)
    assert len(trades) == 2

    # First partial exit: gross = (110-100)*4 = 40; buy fee alloc = 4.0; sell fee = 4.0 -> net = 32.0
    assert trades[0]["quantity"] == 4.0
    assert trades[0]["gross_pnl"] == pytest.approx(40.0)
    assert trades[0]["fees"] == pytest.approx(8.0)
    assert trades[0]["realized_pnl"] == pytest.approx(32.0)

    # Second partial exit: gross = (120-100)*6 = 120; buy fee alloc = 6.0; sell fee = 6.0 -> net = 108.0
    assert trades[1]["quantity"] == 6.0
    assert trades[1]["gross_pnl"] == pytest.approx(120.0)
    assert trades[1]["fees"] == pytest.approx(12.0)
    assert trades[1]["realized_pnl"] == pytest.approx(108.0)


def test_equity_curve_uses_actual_dates_and_separates_cash_flows():
    orders = [
        _order("CASH", "DEPOSIT", 50_000.0, 1.0, date(2026, 12, 10), order_id="d1"),
        _order("TCS", "BUY", 10, 100.0, date(2026, 12, 11), fees=5.0, order_id="b1"),
        _order("TCS", "SELL", 10, 120.0, date(2026, 12, 12), fees=5.0, order_id="s1"),
        _order("CASH", "WITHDRAWAL", 10_000.0, 1.0, date(2026, 12, 13), order_id="w1"),
    ]
    curve = PaperTradingRepo.compute_equity_curve(
        orders,
        initial_capital=140_000.0,  # 100k start + 50k dep - 10k wdr
        total_portfolio_value=140_190.0,
        days=10,
        today=date(2026, 12, 15),
    )
    dates = [pt["date"] for pt in curve]
    assert "2024-01-01" not in dates
    assert dates == ["2026-12-10", "2026-12-12", "2026-12-13", "2026-12-15"]
    by_date = {pt["date"]: pt for pt in curve}
    assert by_date["2026-12-10"]["cash_flow"] == 50_000.0
    assert by_date["2026-12-10"]["realized_pnl"] == 0.0
    assert by_date["2026-12-12"]["realized_pnl"] == 190.0
    assert by_date["2026-12-13"]["cash_flow"] == -10_000.0
    assert by_date["2026-12-15"]["value"] == 140_190.0


def test_add_order_idempotent_handles_concurrent_integrity_error():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from sqlalchemy.exc import IntegrityError

    existing_order = _order("CASH", "DEPOSIT", 1000.0, 1.0, date(2026, 12, 20), order_id="dup-key")

    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    # First get returns None (simulating race window), commit raises IntegrityError,
    # re-fetch after rollback returns the winning row.
    session.get = AsyncMock(side_effect=[None, existing_order])
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock(side_effect=IntegrityError("dup", {}, Exception("unique")))
    session.rollback = AsyncMock()

    repo = PaperTradingRepo(session=session)
    order, created = asyncio.run(
        repo.add_order_idempotent("dup-key", "CASH", "DEPOSIT", 1000.0, 1.0, order_type="DEPOSIT")
    )
    assert created is False
    assert order.id == "dup-key"
    assert session.rollback.await_count == 1


def test_failed_before_commit_rolls_back_db_transaction():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    session.get = AsyncMock(return_value=None)
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()

    repo = PaperTradingRepo(session=session)

    def fail_json_write():
        raise OSError("disk full before commit")

    with pytest.raises(OSError, match="disk full before commit"):
        asyncio.run(
            repo.add_order_idempotent(
                "dep-fail-1",
                "CASH",
                "DEPOSIT",
                5000.0,
                1.0,
                order_type="DEPOSIT",
                on_before_commit=fail_json_write,
            )
        )
    assert session.flush.await_count == 1
    assert session.commit.await_count == 0
    assert session.rollback.await_count == 1


def test_idempotency_key_conflict_rejected_with_409(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from fastapi import HTTPException
    from core.paper_trading_repo import IdempotencyConflictError
    from api import paper_trading

    existing_dep = _order("CASH", "DEPOSIT", 1000.0, 1.0, date(2026, 12, 20), order_id="idem-1", order_type="DEPOSIT")
    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    session.get = AsyncMock(return_value=existing_dep)
    repo = PaperTradingRepo(session=session)

    # Same key with different amount must raise IdempotencyConflictError
    with pytest.raises(IdempotencyConflictError):
        asyncio.run(
            repo.add_order_idempotent("idem-1", "CASH", "DEPOSIT", 5000.0, 1.0, order_type="DEPOSIT")
        )

    # Withdraw endpoint with same key reused for different amount returns 409
    existing_wdr = _order("CASH", "WITHDRAWAL", 1000.0, 1.0, date(2026, 12, 20), order_id="w-idem-1", order_type="WITHDRAWAL")
    monkeypatch.setattr(paper_trading.repo, "get_order", AsyncMock(return_value=existing_wdr))
    req = paper_trading.CapitalRequest(amount=2500.0, idempotency_key="w-idem-1")
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(paper_trading.withdraw_capital(req, auth=True))
    assert exc_info.value.status_code == 409


def test_apply_capital_movement_authoritative_db_and_reconcile():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    session.get = AsyncMock(return_value=None)
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()

    repo = PaperTradingRepo(session=session)
    events = []

    # Insufficient balance rejected BEFORE add/flush/commit
    with pytest.raises(ValueError, match="Insufficient cash"):
        asyncio.run(
            repo.apply_capital_movement(
                order_id="w-too-big",
                side="WITHDRAWAL",
                amount=5000.0,
                available_cash=1000.0,
                on_after_commit=lambda bal: events.append(bal),
            )
        )
    assert session.commit.await_count == 0
    assert events == []

    # Valid deposit commits DB first, then updates derived snapshot
    order, created, new_bal = asyncio.run(
        repo.apply_capital_movement(
            order_id="d-auth-1",
            side="DEPOSIT",
            amount=2500.0,
            available_cash=1000.0,
            on_after_commit=lambda bal: events.append(bal),
        )
    )
    assert created is True
    assert order.id == "d-auth-1"
    assert new_bal == 3500.0
    assert session.commit.await_count == 1
    assert events == [3500.0]

    # Reconciliation heals lagging snapshot from committed paper_orders rows
    reconciled = PaperTradingRepo.reconcile_cash_from_orders(
        base_cash=1000.0,
        orders=[
            _order("CASH", "DEPOSIT", 2500.0, 1.0, date(2026, 12, 25), order_id="d-auth-1"),
            _order("CASH", "WITHDRAWAL", 500.0, 1.0, date(2026, 12, 25), order_id="w-auth-1"),
        ],
    )
    assert reconciled == 3000.0


def test_withdraw_replay_checked_before_balance_validation(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    from api import paper_trading

    existing = _order("CASH", "WITHDRAWAL", 60_000.0, 1.0, date(2026, 12, 20), order_id="w-replay-1")
    monkeypatch.setattr(paper_trading.paper_desk, "cash", 40_000.0)
    monkeypatch.setattr(paper_trading.repo, "get_order", AsyncMock(return_value=existing))

    req = paper_trading.CapitalRequest(amount=60_000.0, idempotency_key="w-replay-1")
    res = asyncio.run(paper_trading.withdraw_capital(req, auth=True))
    assert res["status"] == "success"
    assert res["data"]["duplicate"] is True
    assert res["data"]["cash"] == 40_000.0
