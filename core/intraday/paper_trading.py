import os
import json
import math
import uuid
import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any

from core.execution_policy import (
    DEFAULT_FEE_BPS,
    DEFAULT_SLIPPAGE_BPS,
    ExecutionPolicyError,
    calculate_execution_size,
    calculate_fill_price,
    calculate_transaction_costs,
    validate_quote,
)

logger = logging.getLogger("paper_trading")

class PaperTradingDesk:
    """
    Paper Trading & Active Risk Management Desk supporting virtual capital,
    live MTM P&L tracking, and automated stop-loss / target breach monitoring.
    """
    def __init__(self, initial_capital: float = 10000000.0, storage_file: str = "data/paper_trading_portfolio.json"):
        self.initial_capital = initial_capital
        self.storage_file = storage_file
        self.cash = initial_capital
        self.positions: List[dict] = []
        self.reset_generation: int = 0
        self.last_reset_key: Optional[str] = None
        self.equity_high_water_mark = float(initial_capital)
        self.equity_high_water_mark_at: Optional[str] = datetime.now(timezone.utc).isoformat()
        self.equity_high_water_mark_persisted = False
        self.equity_high_water_mark_legacy_initialized = False
        self._hwm_needs_persist = True
        # Auto-trade configuration
        self.auto_trade_enabled = False
        self.auto_trade_config = {
            "signal_sources": ["orb", "confluence"],
            "min_confluence_score": 7,
            "max_positions": 5,
            "position_size_pct": 0.15,
        }
        self._load_state()
        if self._hwm_needs_persist:
            self._save_state()

    def _load_state(self):
        if os.path.exists(self.storage_file):
            try:
                with open(self.storage_file, "r") as f:
                    data = json.load(f)
                    self.initial_capital = data.get("initial_capital", self.initial_capital)
                    self.cash = data.get("cash", self.cash)
                    self.positions = data.get("positions", [])
                    saved_hwm = data.get("equity_high_water_mark")
                    try:
                        saved_hwm_valid = saved_hwm is not None and math.isfinite(float(saved_hwm))
                    except (TypeError, ValueError):
                        saved_hwm_valid = False
                    if saved_hwm_valid:
                        self.equity_high_water_mark_persisted = True
                        self.equity_high_water_mark_legacy_initialized = bool(
                            data.get("equity_high_water_mark_legacy_initialized", False)
                        )
                        saved_hwm_value = float(saved_hwm)
                        self.equity_high_water_mark = max(
                            saved_hwm_value, float(self.initial_capital)
                        )
                        self.equity_high_water_mark_at = data.get("equity_high_water_mark_at")
                        if (
                            not self.equity_high_water_mark_at
                            or self.equity_high_water_mark > saved_hwm_value
                        ):
                            self.equity_high_water_mark_at = datetime.now(timezone.utc).isoformat()
                            self._hwm_needs_persist = True
                        else:
                            self._hwm_needs_persist = False
                    else:
                        self.equity_high_water_mark_legacy_initialized = True
                        self.equity_high_water_mark = float(self.initial_capital)
                        current_equity = self._snapshot_equity()
                        self.equity_high_water_mark = max(
                            self.equity_high_water_mark,
                            float(self.initial_capital),
                            current_equity,
                        )
                        self.equity_high_water_mark_at = (
                            data.get("equity_high_water_mark_at")
                            or datetime.now(timezone.utc).isoformat()
                        )
                    self.reset_generation = int(data.get("reset_generation", 0) or 0)
                    self.last_reset_key = data.get("last_reset_key")
                    self.auto_trade_enabled = bool(data.get("auto_trade_enabled", self.auto_trade_enabled))
                    if isinstance(data.get("auto_trade_config"), dict):
                        self.auto_trade_config = {**self.auto_trade_config, **data["auto_trade_config"]}
            except Exception as e:
                logger.error(f"Failed to load paper trading state from {self.storage_file}: {e}")

    def _save_state(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.storage_file)), exist_ok=True)
        tmp_file = f"{self.storage_file}.tmp"
        try:
            data = {
                "initial_capital": self.initial_capital,
                "cash": self.cash,
                "positions": self.positions,
                "reset_generation": self.reset_generation,
                "last_reset_key": self.last_reset_key,
                "equity_high_water_mark": self.equity_high_water_mark,
                "equity_high_water_mark_at": self.equity_high_water_mark_at,
                "equity_high_water_mark_legacy_initialized": (
                    self.equity_high_water_mark_legacy_initialized
                ),
                "auto_trade_enabled": self.auto_trade_enabled,
                "auto_trade_config": self.auto_trade_config,
                "updated_at": datetime.now().isoformat()
            }
            with open(tmp_file, "w") as f:
                json.dump(data, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_file, self.storage_file)
            self.equity_high_water_mark_persisted = True
        except Exception as e:
            logger.error(f"Failed to save paper trading state to {self.storage_file}: {e}")
            try:
                if os.path.exists(tmp_file):
                    os.remove(tmp_file)
            except OSError:
                pass
            raise

    def _execution_config(self) -> dict:
        config = getattr(self, "risk_config", {})
        return {
            "fee_bps": float(config.get("fee_bps", DEFAULT_FEE_BPS)),
            "slippage_bps": float(config.get(
                "slippage_bps",
                float(config.get("slippage_rate", DEFAULT_SLIPPAGE_BPS / 10_000.0)) * 10_000.0,
            )),
            "risk_per_trade_pct": float(config.get("risk_per_trade_pct", 1.0)),
            "max_exposure_per_instrument_pct": float(
                config.get("max_exposure_per_instrument_pct", 15.0)
            ),
            "max_capital_utilization_pct": float(
                config.get("max_capital_utilization_pct", 80.0)
            ),
            "lot_size": config.get("lot_size", 1),
        }

    def _validated_engine_quote(self, symbol: str, engine: Any, execution_time: Optional[str] = None) -> dict:
        quotes = engine.get_latest_quotes()
        clean_symbol = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
        quote = quotes.get(clean_symbol) or quotes.get(clean_symbol + ".NS") or quotes.get(clean_symbol + ".BO")
        if not quote:
            raise ExecutionPolicyError("missing_quote")
        quote = dict(quote)
        quote.setdefault("symbol", clean_symbol)
        if execution_time:
            now = datetime.fromisoformat(execution_time.replace("Z", "+00:00"))
        else:
            now = datetime.now(timezone.utc)
        return validate_quote(quote, now, 90.0)

    def _validated_quote(self, symbol: str, quote: Any, execution_time: Optional[str] = None) -> Optional[dict]:
        if not isinstance(quote, dict):
            return None
        candidate = dict(quote)
        candidate.setdefault("symbol", symbol)
        if execution_time:
            now = datetime.fromisoformat(execution_time.replace("Z", "+00:00"))
        else:
            now = datetime.now(timezone.utc)
        try:
            return validate_quote(candidate, now, 90.0)
        except (ExecutionPolicyError, TypeError, ValueError, OverflowError):
            return None

    def sync_authoritative_account_state(
        self,
        cash: float,
        initial_capital: Optional[float] = None,
        *,
        current_equity: Optional[float] = None,
    ) -> None:
        """Refresh this JSON snapshot from the authoritative account record."""
        self.cash = float(cash)
        if initial_capital is not None:
            self.initial_capital = float(initial_capital)
        equity = float(current_equity) if current_equity is not None else float(self.initial_capital)
        if not math.isfinite(equity):
            raise ValueError("current_equity must be finite")
        if current_equity is not None or initial_capital is not None:
            previous_hwm = float(self.equity_high_water_mark)
            next_hwm = max(
                previous_hwm,
                equity,
                float(self.initial_capital),
            )
            if next_hwm > previous_hwm or not self.equity_high_water_mark_at:
                self.equity_high_water_mark = next_hwm
                self.equity_high_water_mark_at = datetime.now(timezone.utc).isoformat()
            self._hwm_needs_persist = False
        self._save_state()

    def _snapshot_equity(self) -> float:
        """Return the best numeric equity snapshot available in persisted state."""
        value = float(self.cash)
        for position in self.positions:
            if str(position.get("status") or "OPEN").upper() != "OPEN":
                continue
            price = position.get("current_price")
            if price is None:
                price = position.get("entry_price")
            try:
                value += float(price) * float(position.get("quantity") or 0.0)
            except (TypeError, ValueError):
                continue
        return value

    def archive_and_reset(
        self,
        initial_capital: float = 1000000.0,
        *,
        idempotency_key: Optional[str] = None,
    ) -> Optional[str]:
        """Archive current state non-destructively before resetting capital and positions.

        Increments ``reset_generation`` so equity epochs remain separated. If
        ``idempotency_key`` matches the previous reset key, returns ``None``
        without archiving or erasing state.
        """
        new_cap = float(initial_capital)
        if not math.isfinite(new_cap) or new_cap <= 0:
            raise ValueError("initial_capital must be a finite positive number")
        if idempotency_key and self.last_reset_key == idempotency_key:
            logger.info("Duplicate reset request ignored for key=%s", idempotency_key)
            return None
        archive_path: Optional[str] = None
        if os.path.exists(self.storage_file):
            base_dir = os.path.dirname(os.path.abspath(self.storage_file))
            stem = os.path.splitext(os.path.basename(self.storage_file))[0]
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%f")
            archive_path = os.path.join(base_dir, f"{stem}.gen{self.reset_generation}.archive.{stamp}.json")
            with open(self.storage_file, "r", encoding="utf-8") as src:
                existing_data = src.read()
            tmp_archive = f"{archive_path}.tmp"
            with open(tmp_archive, "w", encoding="utf-8") as dst:
                dst.write(existing_data)
                dst.flush()
                os.fsync(dst.fileno())
            os.replace(tmp_archive, archive_path)
        prev = (
            self.cash,
            self.initial_capital,
            list(self.positions),
            self.reset_generation,
            self.last_reset_key,
            self.equity_high_water_mark,
            self.equity_high_water_mark_at,
            self.equity_high_water_mark_legacy_initialized,
        )
        self.cash = new_cap
        self.initial_capital = new_cap
        self.positions = []
        self.reset_generation += 1
        self.equity_high_water_mark = new_cap
        self.equity_high_water_mark_at = datetime.now(timezone.utc).isoformat()
        self.equity_high_water_mark_legacy_initialized = False
        if idempotency_key:
            self.last_reset_key = idempotency_key
        try:
            self._save_state()
        except Exception:
            (
                self.cash,
                self.initial_capital,
                self.positions,
                self.reset_generation,
                self.last_reset_key,
                self.equity_high_water_mark,
                self.equity_high_water_mark_at,
                self.equity_high_water_mark_legacy_initialized,
            ) = prev
            raise
        return archive_path

    def execute_buy(
        self,
        symbol: str,
        quantity: int,
        stop_loss: float,
        target: float,
        notes: str = "",
        entry_price: Optional[float] = None,
        engine: Optional[Any] = None,
        *,
        entry_time: Optional[str] = None,
        price_source: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> dict:
        clean_symbol = symbol.upper().replace(".NS", "").replace(".BO", "").strip()

        price = entry_price
        resolved_source = price_source
        entry_fee = 0.0
        if engine is not None:
            quote = self._validated_engine_quote(clean_symbol, engine, entry_time)
            server_price = quote["last_price"]
            if entry_price is not None and float(entry_price) != server_price:
                raise ValueError("client price disagrees with validated engine quote")
            cfg = self._execution_config()
            price = calculate_fill_price(server_price, "BUY", cfg["slippage_bps"])
            entry_fee = price * int(quantity) * cfg["fee_bps"] / 10_000.0
            resolved_source = resolved_source or "market_quote"
        elif price is not None and resolved_source is None:
            resolved_source = "manual_custom" if engine is None else "market_quote"

        if price is None or not math.isfinite(float(price)) or float(price) <= 0:
            raise ValueError(f"Valid entry price required to execute buy for {clean_symbol}")
        if not math.isfinite(float(quantity)) or int(quantity) <= 0:
            raise ValueError(f"Valid positive quantity required to execute buy for {clean_symbol}")

        total_cost = float(price) * int(quantity) + entry_fee
        if self.cash < total_cost:
            raise ValueError(f"Insufficient cash: have {self.cash}, need {total_cost}")

        prev_cash = self.cash
        self.cash -= total_cost
        position_id = str(uuid.uuid4())[:8]

        position = {
            "id": position_id,
            "symbol": clean_symbol,
            "quantity": quantity,
            "entry_price": price,
            "entry_fee": entry_fee,
            "price_source": resolved_source or "manual_custom",
            "stop_loss": stop_loss,
            "target": target,
            "notes": notes,
            "status": "OPEN",
            "current_price": price,
            "unrealized_pnl": 0.0,
            "realized_pnl": 0.0,
            "created_at": entry_time or datetime.now().isoformat(),
            "closed_at": None,
            "exit_reason": None,
            "exit_price": None
        }
        if metadata:
            position.update(metadata)

        self.positions.append(position)
        try:
            self._save_state()
        except Exception:
            self.positions.pop()
            self.cash = prev_cash
            raise
        logger.info(f"Executed BUY paper trade for {quantity} {clean_symbol} @ {price} (SL: {stop_loss}, Target: {target})")
        return position

    def update_mtm(
        self, current_quotes: Dict[str, dict], engine: Optional[Any] = None, *, exit_time: Optional[str] = None
    ) -> List[dict]:
        events = []
        engine_quotes = engine.get_latest_quotes() if engine else {}

        for pos in self.positions:
            if pos["status"] != "OPEN":
                continue

            symbol = pos["symbol"]
            # Lookup quote
            q = current_quotes.get(symbol) or current_quotes.get(symbol + ".NS") or current_quotes.get(symbol.replace(".NS", ""))
            if not q:
                q = engine_quotes.get(symbol) or engine_quotes.get(symbol + ".NS") or engine_quotes.get(symbol.replace(".NS", ""))

            ltp = None
            execution_quote = self._validated_quote(symbol, q, exit_time) if q else None
            if q:
                ltp = q.get("last_price") or q.get("ltp") or q.get("price") or q.get("close")

            if ltp is not None and ltp > 0:
                pos["current_price"] = ltp
                entry = pos["entry_price"]
                qty = pos["quantity"]
                pos["unrealized_pnl"] = (ltp - entry) * qty

                stop_loss = pos["stop_loss"]
                target = pos["target"]

                # Check stop loss hit
                if execution_quote and ltp <= stop_loss:
                    fill = calculate_fill_price(ltp, "SELL", self._execution_config()["slippage_bps"])
                    self.close_position(pos["id"], exit_price=fill, reason="STOP_LOSS_HIT", exit_time=exit_time)

                    events.append({
                        "event": "STOP_LOSS_HIT",
                        "position_id": pos["id"],
                        "symbol": symbol,
                        "exit_price": pos["exit_price"],
                        "realized_pnl": pos["realized_pnl"],
                        "timestamp": pos["closed_at"]
                    })
                    logger.warning(f"Stop loss hit for {symbol} (ID: {pos['id']}) at LTP {ltp} <= SL {stop_loss}")

                # Check target hit
                elif execution_quote and ltp >= target:
                    fill = calculate_fill_price(ltp, "SELL", self._execution_config()["slippage_bps"])
                    self.close_position(pos["id"], exit_price=fill, reason="TARGET_HIT", exit_time=exit_time)

                    events.append({
                        "event": "TARGET_HIT",
                        "position_id": pos["id"],
                        "symbol": symbol,
                        "exit_price": pos["exit_price"],
                        "realized_pnl": pos["realized_pnl"],
                        "timestamp": pos["closed_at"]
                    })
                    logger.info(f"Target hit for {symbol} (ID: {pos['id']}) at LTP {ltp} >= Target {target}")

        self._save_state()
        return events

    def close_position(
        self,
        position_id: str,
        exit_price: Optional[float] = None,
        reason: str = "MANUAL",
        engine: Optional[Any] = None,
        *,
        exit_time: Optional[str] = None,
    ) -> dict:
        target_pos = None
        for pos in self.positions:
            if pos["id"] == position_id and pos["status"] == "OPEN":
                target_pos = pos
                break

        if not target_pos:
            raise ValueError(f"Open position with ID {position_id} not found")

        symbol = target_pos["symbol"]
        price = exit_price
        if engine is not None:
            quote = self._validated_engine_quote(symbol, engine, exit_time)
            price = calculate_fill_price(
                quote["last_price"], "SELL", self._execution_config()["slippage_bps"]
            )
        elif price is None:
            if price is None:
                price = target_pos["current_price"]

        target_pos["status"] = "CLOSED"
        target_pos["exit_price"] = price
        target_pos["closed_at"] = exit_time or datetime.now().isoformat()
        target_pos["exit_reason"] = reason

        entry = target_pos["entry_price"]
        qty = target_pos["quantity"]
        cfg = self._execution_config()
        exit_fee = float(price) * qty * cfg["fee_bps"] / 10_000.0
        target_pos["exit_fee"] = exit_fee
        target_pos["realized_pnl"] = (price - entry) * qty - float(target_pos.get("entry_fee", 0.0)) - exit_fee
        target_pos["unrealized_pnl"] = 0.0

        self.cash += (qty * price) - exit_fee
        self._save_state()
        logger.info(f"Closed paper position {position_id} ({symbol}) at exit price {price} (Reason: {reason})")
        return target_pos

    def get_summary(self) -> dict:
        invested = 0.0
        current_value = 0.0
        unrealized_pnl = 0.0
        realized_pnl = 0.0
        open_count = 0
        closed_count = 0

        for pos in self.positions:
            if pos["status"] == "OPEN":
                open_count += 1
                invested += pos["entry_price"] * pos["quantity"]
                current_value += pos["current_price"] * pos["quantity"]
                unrealized_pnl += pos.get("unrealized_pnl", 0.0)
            elif pos["status"] == "CLOSED":
                closed_count += 1
                realized_pnl += pos.get("realized_pnl", 0.0)

        total_portfolio_value = self.cash + current_value

        # Add aliases for frontend compatibility
        for pos in self.positions:
            pos["last_price"] = pos.get("current_price")
            pos["mtm"] = pos.get("unrealized_pnl", 0.0)
            pos["position_id"] = pos.get("id")

        return {
            "initial_capital": self.initial_capital,
            "cash": self.cash,
            "invested": invested,
            "current_value": current_value,
            "total_portfolio_value": total_portfolio_value,
            "realized_pnl": realized_pnl,
            "unrealized_pnl": unrealized_pnl,
            "mtm": unrealized_pnl,  # Frontend expects 'mtm'
            "open_positions_count": open_count,
            "closed_positions_count": closed_count,
            "positions": self.positions
        }

    async def auto_trade_scan(self, engine) -> List[Dict]:
        """Scan signals and auto-execute paper trades based on config."""
        executed = []
        if not self.auto_trade_enabled:
            return executed

        config = self.auto_trade_config
        quotes = engine.get_latest_quotes()

        # Check current open positions count
        open_positions = [p for p in self.positions if p["status"] == "OPEN"]
        if len(open_positions) >= config["max_positions"]:
            logger.info(f"Auto-trade: max positions ({config['max_positions']}) reached")
            return executed

        # Get ORB breakouts
        if "orb" in config["signal_sources"]:
            from core.intraday.orb import ORBScanner
            orb = ORBScanner()
            breakouts = orb.scan_all(engine=engine)
            for b in breakouts:
                if len([p for p in self.positions if p["status"] == "OPEN"]) >= config["max_positions"]:
                    break
                if b.get("direction") == "UP" or b.get("status") == "BULLISH_ORB_BREAKOUT":
                    result = await self._execute_auto_buy(b["symbol"], b, config, quotes, engine)
                    if result:
                        executed.append(result)

        # Get Confluence signals
        if "confluence" in config["signal_sources"]:
            from core.intraday.signals import ConfluenceSignalEngine
            signals = ConfluenceSignalEngine().scan_all(engine=engine)
            for s in signals:
                if len([p for p in self.positions if p["status"] == "OPEN"]) >= config["max_positions"]:
                    break
                if s["confluence_score"] >= config["min_confluence_score"]:
                    result = await self._execute_auto_buy(s["symbol"], s, config, quotes, engine)
                    if result:
                        executed.append(result)

        return executed

    async def _execute_auto_buy(self, symbol, signal, config, quotes, engine=None) -> Optional[Dict]:
        try:
            if engine is not None:
                quote = self._validated_engine_quote(symbol, engine)
                ltp = quote["last_price"]
            else:
                q = quotes.get(symbol) or quotes.get(symbol + ".NS")
                ltp = q.get("last_price") or q.get("ltp") if q else None
        except (ExecutionPolicyError, ValueError):
            return None
        if not ltp:
            return None

        # Calculate position size
        sl = signal.get("stop_loss") or ltp * 0.98
        target = signal.get("target") or ltp * 1.03
        sizing = calculate_execution_size(
            available_cash=self.cash,
            total_capital=self.initial_capital,
            entry_price=ltp,
            stop_loss=sl,
            risk_config=self._execution_config(),
            current_invested=sum(
                p["entry_price"] * p["quantity"] for p in self.positions if p["status"] == "OPEN"
            ),
        )
        qty = sizing["quantity"]
        if qty < 1:
            return None

        try:
            self.execute_buy(
                symbol=symbol,
                quantity=qty,
                stop_loss=sl,
                target=target,
                notes=f"AUTO: {signal.get('type', 'signal')} score={signal.get('confluence_score', 'N/A')}",
                entry_price=ltp,
                engine=engine
            )
            return {"symbol": symbol, "qty": qty, "sl": sl, "target": target, "entry": ltp}
        except Exception as e:
            logger.warning(f"Auto-trade failed for {symbol}: {e}")
            return None
