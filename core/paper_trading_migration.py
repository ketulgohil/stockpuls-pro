"""Paper trading JSON to PostgreSQL migration."""
import logging
import os
import json
from core.intraday.paper_trading import PaperTradingDesk
from core.paper_trading_repo import PaperTradingRepo

logger = logging.getLogger("paper_trading_migration")

DEFAULT_JSON_PATH = "data/paper_trading_portfolio.json"


async def migrate_json_to_postgres(desk: PaperTradingDesk, json_path: str = DEFAULT_JSON_PATH) -> bool:
    """One-time migration from JSON file to PostgreSQL.
    Returns True if migration occurred, False if already migrated or no data."""
    repo = PaperTradingRepo()

    # Check if already migrated (has positions in DB)
    existing = await repo.get_positions()
    if existing:
        logger.info("Paper trading data already exists in PostgreSQL, skipping migration")
        return False

    # Check if JSON file exists
    if not os.path.exists(json_path):
        logger.info(f"No paper trading JSON file at {json_path}, skipping migration")
        return False

    # Load JSON data
    try:
        with open(json_path, "r") as f:
            data = json.load(f)
    except Exception as e:
        logger.error(f"Failed to load paper trading JSON: {e}")
        return False

    positions = data.get("positions", [])
    if not positions:
        logger.info("No positions in JSON file, skipping migration")
        return False

    # Migrate open positions
    for pos in positions:
        if pos.get("status") == "OPEN":
            await repo.upsert_position(
                symbol=pos["symbol"],
                qty=pos["quantity"],
                avg_price=pos["entry_price"],
                current_price=pos.get("current_price"),
                unrealized_pnl=pos.get("unrealized_pnl", 0),
                realized_pnl=pos.get("realized_pnl", 0)
            )
            logger.info(f"Migrated open position: {pos['symbol']} x{pos['quantity']}")

    # Migrate closed positions as order history
    for pos in positions:
        if pos.get("status") == "CLOSED" and pos.get("exit_price"):
            # Add BUY order
            await repo.add_order(
                order_id=f"MIG_BUY_{pos['id']}",
                symbol=pos["symbol"],
                side="BUY",
                qty=pos["quantity"],
                price=pos["entry_price"],
                order_type="MARKET"
            )
            # Add SELL order
            await repo.add_order(
                order_id=f"MIG_SELL_{pos['id']}",
                symbol=pos["symbol"],
                side="SELL",
                qty=pos["quantity"],
                price=pos["exit_price"],
                order_type="MARKET"
            )
            logger.info(f"Migrated closed trade: {pos['symbol']} P&L={pos.get('realized_pnl', 0)}")

    logger.info("Paper trading JSON → PostgreSQL migration complete")
    return True