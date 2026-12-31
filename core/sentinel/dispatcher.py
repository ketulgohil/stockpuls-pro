import json
import os
import time
import urllib.request
import urllib.parse
from typing import List, Dict, Any, Optional
from datetime import datetime
from core import telegram
from core.sentinel.types import SentinelAlert, MarketDigest

def _short(text: str, limit: int = 140) -> str:
    clean = " ".join(str(text or "").split())
    if not clean:
        return ""
    for ch in ("*", "_", "`", "["):
        clean = clean.replace(ch, "")
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def format_sentinel_telegram(alert: SentinelAlert) -> str:
    """Format a concise, readable Telegram alert without repeating walls of text."""
    sym = str(alert.symbol or "").upper().removesuffix(".NS").removesuffix(".BO")
    sev = str(alert.severity or "INFO").upper()
    icon = "🚨" if sev == "CRITICAL" else "⚡"

    # Strip redundant "SYMBOL: " prefix from title if present
    raw_title = str(alert.title or "")
    prefix = f"{sym}:"
    headline = raw_title[len(prefix):].strip() if raw_title.upper().startswith(prefix) else raw_title
    headline = _short(headline, 120) or "Market alert"

    bias_label = str(alert.analysis.consensus_bias or "NEUTRAL").replace("_", " ").title()
    score = int(alert.analysis.confidence_score or 0)
    as_of = str(alert.market_data_session or alert.data_as_of or "").strip()

    lines = [
        f"{icon} *{sym}* · {sev}",
        headline,
        "",
        f"*Bias:* {bias_label} · {score}% _(heuristic)_",
    ]
    if as_of:
        lines.append(f"*Data:* {as_of} session")

    bull = _short(alert.analysis.bull_case, 140)
    bear = _short(alert.analysis.bear_case, 140)
    if bull and bull.lower() != "no bullish evidence available":
        lines.append(f"\n🐂 *Bull:* {bull}")
    if bear and bear.lower() != "no bearish evidence available":
        lines.append(f"🐻 *Bear:* {bear}")

    target = alert.analysis.target_resistance
    sl = alert.analysis.invalidation_level
    if target is not None or sl is not None:
        parts = []
        if target is not None:
            parts.append(f"🎯 Target: ₹{float(target):,.2f}")
        if sl is not None:
            parts.append(f"🛑 SL: ₹{float(sl):,.2f}")
        lines.append("\n" + "  |  ".join(parts))

    lines.append("\n_Research only · not an order_")
    return "\n".join(lines)


def format_digest_telegram(digest: MarketDigest) -> str:
    """Format a concise Sentinel market digest for Telegram."""
    label = str(digest.routine_type or "DIGEST").replace("_", " ").title()
    lines = [f"📰 *{label}*", _short(digest.title, 120) or "Market Digest"]
    summary = _short(digest.summary, 300)
    if summary:
        lines.append(f"\n{summary}")
    if digest.macro_cues:
        lines.append("\n*Macro:* " + "; ".join(_short(c, 80) for c in digest.macro_cues[:3]))
    if digest.top_stocks_in_focus:
        lines.append("*Focus:* " + ", ".join(_short(s, 30) for s in digest.top_stocks_in_focus[:6]))
    if digest.sector_leaders:
        lines.append("🟢 *Leaders:* " + ", ".join(_short(s, 30) for s in digest.sector_leaders[:3]))
    if digest.sector_laggards:
        lines.append("🔴 *Laggards:* " + ", ".join(_short(s, 30) for s in digest.sector_laggards[:3]))
    if digest.data_as_of:
        lines.append(f"\n_As of {digest.data_as_of}_")
    return "\n".join(lines)


class SentinelDispatcher:
    def __init__(self, storage_file: str = "data/sentinel_alerts.json", digest_file: str = "data/sentinel_digests.json"):
        self.storage_file = storage_file
        self.digest_file = digest_file
        self.cooldown_tracker: Dict[str, float] = {}  # key: "symbol:category" -> timestamp
        self.cooldown_seconds = 900  # 15 minutes default cooldown
        self.telegram_alerts_enabled: bool = False
        self.ws_subscribers: list = []

    def register_ws(self, ws):
        if ws not in self.ws_subscribers:
            self.ws_subscribers.append(ws)

    def unregister_ws(self, ws):
        if ws in self.ws_subscribers:
            self.ws_subscribers.remove(ws)

    def is_cooldown_active(self, symbol: str, category: str) -> bool:
        key = f"{symbol}:{category}"
        last_time = self.cooldown_tracker.get(key, 0.0)
        return (time.time() - last_time) < self.cooldown_seconds

    def record_alert_time(self, symbol: str, category: str):
        key = f"{symbol}:{category}"
        self.cooldown_tracker[key] = time.time()

    def _db_key_for(self, filepath: str) -> Optional[str]:
        norm = os.path.normpath(filepath)
        if norm == os.path.normpath("data/sentinel_alerts.json"):
            return "sentinel_alerts"
        if norm == os.path.normpath("data/sentinel_digests.json"):
            return "sentinel_digests"
        return None

    def save_alert(self, alert: SentinelAlert):
        from core.state_store import save_state
        alerts = self.get_alerts()
        alerts.insert(0, alert.model_dump())
        alerts = alerts[:100]  # Keep latest 100
        save_state(self._db_key_for(self.storage_file), {"alerts": alerts}, cache_path=self.storage_file)

    def get_alerts(self) -> List[Dict[str, Any]]:
        from core.state_store import load_state
        data = load_state(self._db_key_for(self.storage_file), fallback_path=self.storage_file, default=dict)
        return data.get("alerts", []) if isinstance(data, dict) else []

    def get_active_alerts(self) -> List[Dict[str, Any]]:
        """Returns the current list of alerts saved in storage."""
        return self.get_alerts()

    def save_digest(self, digest: MarketDigest):
        from core.state_store import save_state
        digests = self.get_digests()
        digests.insert(0, digest.model_dump())
        digests = digests[:30]  # Keep latest 30
        save_state(self._db_key_for(self.digest_file), {"digests": digests}, cache_path=self.digest_file)

    def get_digests(self) -> List[Dict[str, Any]]:
        from core.state_store import load_state
        data = load_state(self._db_key_for(self.digest_file), fallback_path=self.digest_file, default=dict)
        return data.get("digests", []) if isinstance(data, dict) else []

    async def broadcast_ws(self, message: dict):
        dead_conns = []
        for ws in self.ws_subscribers:
            try:
                await ws.send_json(message)
            except Exception:
                dead_conns.append(ws)
        for dead in dead_conns:
            self.unregister_ws(dead)

    def send_telegram(self, alert: SentinelAlert):
        if not self.telegram_alerts_enabled:
            return
        config = telegram.read_json(telegram.CONFIG_PATH)
        creds = telegram.telegram_credentials(config)
        if not creds:
            return
        try:
            telegram.send_telegram(
                creds,
                format_sentinel_telegram(alert),
                parse_mode="Markdown",
                disable_web_page_preview=True,
                message_thread_id=telegram.topic_id(config, "sentinel"),
            )
        except Exception:
            pass

    def send_digest_telegram(self, digest: MarketDigest):
        if not self.telegram_alerts_enabled:
            return
        config = telegram.read_json(telegram.CONFIG_PATH)
        creds = telegram.telegram_credentials(config)
        if not creds:
            return
        try:
            telegram.send_telegram(
                creds,
                format_digest_telegram(digest),
                parse_mode="Markdown",
                disable_web_page_preview=True,
                message_thread_id=telegram.topic_id(config, "digests"),
            )
        except Exception:
            pass

    async def dispatch_alert(self, alert: SentinelAlert):
        self.save_alert(alert)
        await self.broadcast_ws({"type": "SENTINEL_ALERT", "alert": alert.model_dump()})
        self.send_telegram(alert)

    async def dispatch_digest(self, digest: MarketDigest):
        self.save_digest(digest)
        await self.broadcast_ws({"type": "SENTINEL_DIGEST", "digest": digest.model_dump()})
        self.send_digest_telegram(digest)

dispatcher = SentinelDispatcher()
