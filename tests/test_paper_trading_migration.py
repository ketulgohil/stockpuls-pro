"""Tests for paper trading JSON to PostgreSQL migration."""
import pytest
import json
import os
import tempfile
from core.paper_trading_migration import migrate_json_to_postgres
from core.intraday.paper_trading import PaperTradingDesk


@pytest.fixture
def sample_json():
    # Create a temporary JSON file
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        data = {
            "initial_capital": 1000000.0,
            "cash": 750000.0,
            "positions": [
                {
                    "id": "pos_1",
                    "symbol": "RELIANCE",
                    "quantity": 100,
                    "entry_price": 2500.0,
                    "stop_loss": 2400.0,
                    "target": 2600.0,
                    "status": "OPEN",
                    "current_price": 2550.0,
                    "unrealized_pnl": 5000.0,
                    "realized_pnl": 0.0,
                    "created_at": "2024-01-15T10:00:00",
                    "notes": "Test position"
                },
                {
                    "id": "pos_2",
                    "symbol": "TCS",
                    "quantity": 50,
                    "entry_price": 3500.0,
                    "stop_loss": 3400.0,
                    "target": 3600.0,
                    "status": "CLOSED",
                    "current_price": 3450.0,
                    "unrealized_pnl": -2500.0,
                    "realized_pnl": -2500.0,
                    "created_at": "2024-01-14T10:00:00",
                    "closed_at": "2024-01-14T14:00:00",
                    "exit_reason": "STOP_LOSS_HIT",
                    "exit_price": 3450.0,
                    "notes": "Test closed position"
                }
            ],
            "updated_at": "2024-01-15T10:00:00"
        }
        json.dump(data, f)
        json_path = f.name

    yield json_path

    # Cleanup
    if os.path.exists(json_path):
        os.remove(json_path)


@pytest.mark.asyncio
async def test_migration_preserves_cash_and_positions(sample_json):
    desk = PaperTradingDesk(initial_capital=1000000.0, storage_file=sample_json)
    result = await migrate_json_to_postgres(desk, sample_json)

    # Migration should succeed
    assert result is True

    # Verify DB has position
    from core.paper_trading_repo import PaperTradingRepo
    repo = PaperTradingRepo()
    positions = await repo.get_positions()
    assert len(positions) == 1  # Only OPEN positions migrated to portfolio
    assert positions[0].symbol == "RELIANCE"
    assert positions[0].quantity == 100
    assert positions[0].avg_price == 2500.0


@pytest.mark.asyncio
async def test_migration_skips_if_db_has_data(sample_json):
    """Second migration should be skipped if DB already has data."""
    desk = PaperTradingDesk(initial_capital=1000000.0, storage_file=sample_json)

    # First migration
    await migrate_json_to_postgres(desk, sample_json)

    # Second migration should return False (skipped)
    result = await migrate_json_to_postgres(desk, sample_json)
    assert result is False


@pytest.mark.asyncio
async def test_migration_handles_missing_json():
    desk = PaperTradingDesk(initial_capital=1000000.0, storage_file="/nonexistent/path.json")
    result = await migrate_json_to_postgres(desk, "/nonexistent/path.json")
    assert result is False