"""Isolated, long-only intraday paper trial driven by the existing signal engines."""

import json
import math
from datetime import datetime, timedelta
from pathlib import Path

from core.intraday.confirmations import REWARD_RISK, eligible_adapters, is_watch_only
from core.intraday.daily_discovery import DailyDiscovery, preceding_session
from core.intraday.orb import ORBScanner
from core.intraday.paper_trading import PaperTradingDesk
from core.intraday.review_history import ReviewHistory
from core.intraday.signals import ConfluenceSignalEngine
from core.strategy_lab.indicators import compute_agp123r_approx, compute_atr
from core.trader_core.calendar import IST
from core.upstox.stream import quote_trade_time

STARTING_CAPITAL = 50_000
MAX_ENTRIES = 5
POSITION_CAP = STARTING_CAPITAL * 0.15
BAR = timedelta(minutes=5)

STRATEGY_LABELS = {
    "orb": "Opening range breakout",
    "confluence": "Confluence",
    "breakout_20d": "20-session breakout",
    "reclaim_ma20": "MA20 reclaim",
    "bull_flag": "Bull flag",
    "oversold_bounce": "Oversold bounce",
    "agp123r": "AGP123R 1-2-3 Reversal Map (Approx)",
}
# The baseline rules have a live track record. New daily-confirmation rules stay
# on the watchlist until their replay and review are signed off.
DEFAULT_STRATEGY_MODES = {
    "orb": "live",
    "confluence": "live",
    "breakout_20d": "shadow",
    "reclaim_ma20": "shadow",
    "bull_flag": "shadow",
    "oversold_bounce": "shadow",
    "agp123r": "shadow",
}
STRATEGY_MODES = ("shadow", "live")


def _load_video_watchlist():
    """Return set of NSE symbols mentioned in Strategy Lab videos for next-day review."""
    path = Path("data/video_watchlist.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("symbols"), dict):
            return {sym.upper().removesuffix(".NS") for sym in data["symbols"]}
    except (OSError, ValueError):
        pass
    return set()


def _volume_ratio(bars):
    """Latest completed bar volume divided by recent average (up to 20 bars)."""
    if not bars:
        return 0.0
    recent = bars[-20:]
    volumes = [max(0.0, float(b.get("volume") or 0.0)) for b in recent]
    avg = sum(volumes) / len(volumes) if volumes else 0.0
    if avg <= 0:
        return 0.0
    return volumes[-1] / avg


AGP123R_REWARD_RISK = 3.0
AGP123R_INVALIDATION_BUFFER_ATR = 0.15


def _evaluate_agp123r_bullish_retest(bars):
    """Run approximate AGP123R on completed 5m bars and return a bullish retest on the latest bar."""
    if not bars or len(bars) < 15:
        return None
    formatted = [
        {
            "time": b["timestamp"],
            "open": float(b["open"]),
            "high": float(b["high"]),
            "low": float(b["low"]),
            "close": float(b["close"]),
            "volume": max(0.0, float(b.get("volume") or 0.0)),
        }
        for b in bars
    ]
    latest_time = formatted[-1]["time"]
    try:
        result = compute_agp123r_approx(formatted)
    except Exception:
        return None
    retests = [
        sig for sig in result.get("signals", [])
        if sig.get("signal_kind") == "retest"
        and sig.get("direction") == "bullish"
        and sig.get("confirmed_at") == latest_time
    ]
    if not retests:
        return None
    sig = retests[-1]
    meta = sig.get("metadata") or {}
    structure_id = meta.get("structure_id")
    structure = next((s for s in result.get("structures", []) if s.get("id") == structure_id), None)
    entry = float(sig["price"])
    atrs = compute_atr(formatted, length=14, smoothing="wilder")
    latest_atr = float(atrs[-1]) if atrs and atrs[-1] is not None and math.isfinite(atrs[-1]) else 0.0
    inv_buffer = AGP123R_INVALIDATION_BUFFER_ATR * latest_atr
    stop = None
    if structure:
        p3 = (structure.get("p3") or {}).get("price")
        p1 = (structure.get("p1") or {}).get("price")
        candidate_stop = p3 if p3 and p3 < entry else p1
        if candidate_stop and 0 < float(candidate_stop) - inv_buffer < entry:
            stop = float(candidate_stop) - inv_buffer
    if stop is None:
        stop = entry * 0.985
    target = entry + AGP123R_REWARD_RISK * (entry - stop)
    return {
        "strategy": "agp123r",
        "strategy_version": "agp123r-approx-v1",
        "bar_time": latest_time,
        "entry_price": entry,
        "stop_loss": stop,
        "target_1": target,
        "reward_risk": AGP123R_REWARD_RISK,
        "evidence": {
            "structure_id": structure_id,
            "break_time": meta.get("break_time"),
            "reward_risk": AGP123R_REWARD_RISK,
            "invalidation_buffer_atr": AGP123R_INVALIDATION_BUFFER_ATR,
            "fidelity": "approximate",
        },
    }


def _fresh_quotes(quotes, now, start):
    fresh = {}
    for symbol, quote in quotes.items():
        if ("." in symbol and not symbol.endswith(".NS")) or symbol.startswith("^"):
            continue
        if not symbol or not isinstance(quote, dict):
            continue
        when = quote_trade_time(quote.get("last_trade_time"))
        try:
            price = float(quote.get("last_price") or 0)
            volume = int(quote.get("volume") or 0)
            vwap = float(quote.get("vwap") or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        if when and when >= start and timedelta(0) <= now - when <= timedelta(seconds=90) and math.isfinite(price) and price > 0:
            fresh[symbol.removesuffix(".NS")] = {**quote, "last_price": price, "volume": max(volume, 0),
                                                  "vwap": vwap if math.isfinite(vwap) else 0.0, "when": when}
    return fresh


class SessionTape:
    """Build completed five-minute bars from cumulative exchange volume."""

    def __init__(self, start, end=None):
        self.start = start
        self.end = end
        self.quotes = {}
        self.bars = {}
        self.previous = {}
        self.completed_before = start

    def record(self, quotes, now):
        self.quotes = quotes
        self.completed_before = now
        for symbol, quote in quotes.items():
            when = quote["when"]
            volume = quote["volume"]
            price = quote["last_price"]
            previous = self.previous.get(symbol)
            if previous and when <= previous[0]:
                continue
            self.previous[symbol] = (when, volume)
            bucket = self.start + ((when - self.start) // BAR) * BAR
            rows = self.bars.setdefault(symbol, {})
            bar = rows.get(bucket)
            if bar and bar.get("verified"):
                continue
            if bar is None:
                bar = rows[bucket] = dict(timestamp=bucket.isoformat(), open=price, high=price, low=price,
                                         close=price, volume=0, covered=when - bucket <= timedelta(seconds=30))
            bar["close"] = price
            bar["high"] = max(bar["high"], price)
            bar["low"] = min(bar["low"], price)
            if previous:
                bar["volume"] += max(0, volume - previous[1])

    def get_latest_quotes(self):
        return self.quotes

    def get_5m_candles(self, symbol):
        rows = self.bars.get(symbol, {})
        return [rows[bucket] for bucket in sorted(rows)
                if rows[bucket]["covered"] and bucket + BAR <= self.completed_before]

    def restore_bars(self, symbol, candles, now):
        for candle in candles:
            bucket = candle.timestamp.astimezone(IST)
            if (candle.is_complete and self.start <= bucket and bucket + BAR <= now
                    and (bucket - self.start) % BAR == timedelta(0)):
                self.bars.setdefault(symbol, {})[bucket] = {
                    "timestamp": bucket.isoformat(), "open": float(candle.open),
                    "high": float(candle.high), "low": float(candle.low),
                    "close": float(candle.close), "volume": int(candle.volume),
                    "covered": True, "verified": True,
                }

    def has_candle_gap(self, symbol, now):
        rows = self.bars.get(symbol, {})
        completed = (now - self.start) // BAR
        return any(not rows.get(self.start + index * BAR, {}).get("covered")
                   for index in range(completed))

    def get_opening_range(self, symbol):
        rows = self.bars.get(symbol, {})
        opening = [rows.get(self.start + i * BAR) for i in range(3)]
        if self.completed_before < self.start + 3 * BAR or not all(row and row["covered"] for row in opening):
            return {}
        return {"locked": True, "high": max(row["high"] for row in opening), "low": min(row["low"] for row in opening)}


class PaperTrialDesk(PaperTradingDesk):
    def __init__(self, storage_file):
        self.schedule_available = False
        self.last_scan = None
        self.status = "paused"
        self.candidates = []
        self.tape = None
        self.discovery_session = None
        self.discovery_session_day = None
        self.last_confirmation_bar = {}
        self.strategy_modes = dict(DEFAULT_STRATEGY_MODES)
        self.discovery = DailyDiscovery(Path(storage_file).with_name("paper_trial_discovery.json"))
        self.review_history = ReviewHistory(Path(storage_file).with_name("paper_trial_review.json"))
        super().__init__(initial_capital=STARTING_CAPITAL, storage_file=str(storage_file))

    def _load_state(self):
        super()._load_state()
        try:
            data = json.loads(Path(self.storage_file).read_text())
        except (OSError, ValueError):
            return
        self.auto_trade_enabled = data.get("enabled") is True
        self.last_scan = data.get("last_scan")
        self.status = data.get("status", self.status)
        self.candidates = data.get("candidates", [])
        self.last_confirmation_bar = data.get("last_confirmation_bar", {})
        saved_modes = data.get("strategy_modes") or {}
        self.strategy_modes = {
            **DEFAULT_STRATEGY_MODES,
            **{
                key: mode for key, mode in saved_modes.items()
                if key in STRATEGY_LABELS and mode in STRATEGY_MODES
            },
        }

    def _save_state(self):
        path = Path(self.storage_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps({
            "initial_capital": self.initial_capital, "cash": self.cash, "positions": self.positions,
            "enabled": self.auto_trade_enabled, "last_scan": self.last_scan,
            "status": self.status, "candidates": self.candidates,
            "last_confirmation_bar": self.last_confirmation_bar,
            "strategy_modes": self.strategy_modes,
        }, indent=2))
        temp.replace(path)

    def set_enabled(self, enabled):
        self.auto_trade_enabled = enabled
        self.status = "waiting" if enabled else "paused"
        self._save_state()

    def review(self):
        return {**self.get_summary(), "enabled": self.auto_trade_enabled, "status": self.status,
                "last_scan": self.last_scan, "candidates": self.candidates,
                "max_entries": MAX_ENTRIES, "position_cap": POSITION_CAP,
                "strategies": [
                    {"key": key, "label": label, "mode": self.strategy_modes.get(key, "shadow")}
                    for key, label in STRATEGY_LABELS.items()
                ],
                "review_sessions": self.review_history.available_sessions(),
                "discovery": self.discovery.review()}

    def strategy_mode(self, strategy):
        return self.strategy_modes.get(strategy, "shadow")

    def set_strategy_modes(self, modes):
        """Update per-strategy modes. Unknown keys or values are rejected."""
        unknown = sorted(key for key in modes if key not in STRATEGY_LABELS)
        if unknown:
            raise ValueError("unknown strategies: %s" % ", ".join(unknown))
        invalid = sorted({mode for mode in modes.values() if mode not in STRATEGY_MODES})
        if invalid:
            raise ValueError("mode must be one of %s, not %s" % (
                ", ".join(STRATEGY_MODES), ", ".join(invalid)))
        self.strategy_modes.update(modes)
        self._save_state()
        return self.strategy_modes

    def run_discovery(self, now, **kwargs):
        """Evaluate the last completed session's daily setups in shadow mode."""
        return self.discovery.run(now, **kwargs)

    def scan(self, engine, now, windows):
        self.last_scan = now.isoformat()
        self.candidates = []
        today = now.date().isoformat()
        day_ends = [end for _, end in windows if end.date() == now.date()]
        session_end = max(day_ends, default=None)
        for position in self.positions:
            if position["status"] != "OPEN":
                continue
            entry_day = position.get("session_day") or position["created_at"][:10]
            end = session_end or quote_trade_time(position.get("session_end"))
            if entry_day < today or (entry_day == today and end and now >= end):
                self.close_position(position["id"], reason="SESSION_EXIT_LAST_MARK", exit_time=now.isoformat())
        session = next(((start, end) for start, end in windows if start <= now < end), None)
        if session is None:
            self.status = "market_closed" if self.auto_trade_enabled else "paused"
            self._record_review()
            self._save_state()
            return
        start, end = session
        quotes = _fresh_quotes(engine.get_latest_quotes(), now, start)
        if not quotes:
            self.status = "no_fresh_quotes"
            self._record_review()
            self._save_state()
            return

        if not self.tape or self.tape.start != start:
            self.tape = SessionTape(start, end)
        tape = self.tape
        tape.record(quotes, now)
        if self.positions:
            self.update_mtm(quotes, exit_time=now.isoformat())
        if end - now <= BAR:
            for position in self.positions:
                quote = quotes.get(position["symbol"])
                if position["status"] == "OPEN" and quote:
                    self.close_position(position["id"], exit_price=quote["last_price"], reason="SESSION_EXIT",
                                        exit_time=now.isoformat())
            self.status = "entries_closed" if self.auto_trade_enabled else "paused"
        elif not self.auto_trade_enabled:
            self.status = "paused"
        else:
            self._scan_entries(tape, now)
        self._record_review()
        self._save_state()

    def _record_review(self):
        """Persist fills and exits once per position id, by entry session."""
        for position in self.positions:
            session_date = position.get("session_day") or str(position.get("created_at") or "")[:10]
            if session_date:
                self.review_history.record_position(position, session_date)

    def _scan_entries(self, tape, now):
        orb, confluence = ORBScanner(), ConfluenceSignalEngine()
        candidates = []
        available = False
        watch_only = []
        today = now.date().isoformat()
        # Each confirmation adapter sees a completed bar at most once. Bars are
        # keyed by symbol and strategy and pruned when the session rolls over.
        self.last_confirmation_bar = {
            key: value for key, value in self.last_confirmation_bar.items()
            if str(value).startswith(today)
        }
        if self.discovery_session_day != today:
            try:
                completed = preceding_session(now.date())
            except Exception:
                completed = None
            if completed is not None:
                self.discovery_session = completed.isoformat()
                self.discovery_session_day = today
        expected = self.discovery_session if self.discovery_session_day == today else None
        watchlist = {} if expected is None else {
            row["symbol"]: row for row in self.discovery.review(expected)["setups"]
            if row.get("session_date") == expected
        }

        video_watchlist = _load_video_watchlist()
        for symbol in tape.quotes:
            bars = tape.get_5m_candles(symbol)
            if not bars or now - datetime.fromisoformat(bars[-1]["timestamp"]) >= 2 * BAR:
                continue
            if len(bars) >= 20 or tape.get_opening_range(symbol):
                available = True
            vol_ratio = _volume_ratio(bars)
            is_video_watch = 1 if symbol in video_watchlist else 0
            breakout = orb.scan(symbol, engine=tape)
            signal = confluence.evaluate(symbol, engine=tape)
            agp_signal = _evaluate_agp123r_bullish_retest(bars)
            if signal and signal["qualified"]:
                signal["bar_time"] = bars[-1]["timestamp"]
                candidates.append((signal["confluence_score"], is_video_watch, vol_ratio, symbol, "confluence", "Confluence", signal))
            if breakout:
                breakout["bar_time"] = bars[-1]["timestamp"]
                candidates.append((0, is_video_watch, vol_ratio, symbol, "orb", "Opening range breakout", breakout))
            if agp_signal:
                candidates.append((0, is_video_watch, vol_ratio, symbol, "agp123r", STRATEGY_LABELS["agp123r"], agp_signal))

            record = watchlist.get(symbol)
            if record is None:
                continue
            available = True
            if is_watch_only(record):
                watch_only.append(record)
                continue
            bar = bars[-1]
            if tape.quotes[symbol]["when"] < datetime.fromisoformat(bar["timestamp"]) + BAR:
                continue
            for adapter in eligible_adapters(record):
                key = "%s:%s" % (symbol, adapter.tag)
                if self.last_confirmation_bar.get(key) == bar["timestamp"]:
                    continue
                self.last_confirmation_bar[key] = bar["timestamp"]
                confirmation = adapter.confirm(record, bar)
                if confirmation:
                    candidates.append((0, is_video_watch, vol_ratio, symbol, adapter.tag, adapter.label, confirmation))

        self.status = "scanning" if available else "warming_up"
        entries = [p for p in self.positions if (p.get("session_day") or p["created_at"][:10]) == today]
        seen = {p["symbol"] for p in self.positions if p["status"] == "OPEN"} | {p["symbol"] for p in entries}
        open_count = sum(p["status"] == "OPEN" for p in self.positions)
        for score, is_video_watch, vol_ratio, symbol, strategy, source, signal in sorted(
            candidates, key=lambda row: (-row[0], -row[1], -row[2], row[3])
        ):
            price = tape.quotes[symbol]["last_price"]
            stop = signal.get("stop_loss") or signal.get("invalidation_sl") or price * 0.98
            target = signal.get("target_1") or price * 1.03
            if signal.get("strategy") and signal.get("stop_loss"):
                # Re-base target on the observed fill using the strategy's reward:risk ratio.
                rr = float(signal.get("reward_risk") or REWARD_RISK)
                target = price + rr * (price - stop)
            proposed = int(min(self.cash, POSITION_CAP) / price) if price > 0 else 0
            mode = self.strategy_mode(strategy)
            result, reason, approved = "Opened", None, proposed
            if symbol in seen:
                result, reason, approved = "Already traded or open this session", "duplicate_symbol", 0
            elif mode == "shadow":
                result, reason, approved = "Shadow mode: candidate recorded, not filled", "shadow_mode", 0
            elif len(entries) >= MAX_ENTRIES or open_count >= MAX_ENTRIES:
                result, reason, approved = "Daily or open position limit reached", "daily_limit", 0
            elif proposed < 1:
                result, reason, approved = "Above available position budget", "budget", 0
            elif signal.get("level") and price < signal["level"]:
                result, reason, approved = "Price fell back below the confirmation level", "below_level", 0
            elif not 0 < stop < price < target:
                result, reason, approved = "Price outside the signal’s entry range", "invalid_entry_range", 0
            else:
                position = self.execute_buy(
                    symbol, proposed, stop, target, notes=source, entry_price=price,
                    entry_time=now.isoformat(), metadata=dict(
                        session_day=today, strategy=strategy, signal_source=source,
                        session_end=tape.end.isoformat() if tape.end else None,
                        signal_score=score or None,
                        signal_bar=signal.get("bar_time") or signal.get("timestamp"),
                        signal_entry=signal.get("entry_price"), signal_level=signal.get("level"),
                        strategy_version=signal.get("strategy_version"),
                        proposed_quantity=proposed, approved_quantity=proposed,
                        signal_evidence=signal.get("evidence"),
                    ),
                )
                entries.append(position)
                open_count += 1
                seen.add(symbol)
            self.candidates.append({
                "symbol": symbol, "strategy": strategy, "source": source, "mode": mode,
                "score": score or None, "entry_price": price, "stop_loss": stop, "target": target,
                "proposed_quantity": proposed, "approved_quantity": approved,
                "rejection_reason": reason, "result": result,
                "signal_bar": signal.get("bar_time") or signal.get("timestamp"),
                "strategy_version": signal.get("strategy_version"),
                "fill_id": position["id"] if approved else None,
                "signal_evidence": signal.get("evidence"),
                "video_watch": bool(is_video_watch),
            })

        for record in watch_only:
            self.candidates.append({
                "symbol": record["symbol"], "strategy": "oversold", "source": "Oversold watchlist",
                "mode": "shadow", "score": None, "entry_price": None, "stop_loss": None, "target": None,
                "proposed_quantity": 0, "approved_quantity": 0,
                "rejection_reason": "watchlist_only", "result": "Watchlist only",
                "signal_bar": None, "strategy_version": None,
            })
        self.review_history.record_candidates(today, self.candidates, now.isoformat())
