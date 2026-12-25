import asyncio
from math import isfinite
from typing import List, Optional
from datetime import datetime
from core import upstox_data
from core.data_fetcher import get_stock_data
from core.indicators import add_all_indicators
from core.sentinel.types import SentinelAlert
from core.sentinel.desks.activity_desk import ActivityDesk
from core.sentinel.desks.technical_desk import TechnicalDesk
from core.sentinel.desks.news_desk import NewsDesk
from core.sentinel.desks.fundamentals_desk import FundamentalsDesk
from core.sentinel.synthesizer import GeminiSynthesizer
from core.sentinel.dispatcher import dispatcher
from core.sentinel.scheduler import ISTScheduler
from core.trader_core import IST, get_default_calendar

ROUTINE_SCHEDULE = {"PRE_MARKET": "08:30", "MIDDAY_PULSE": "12:30", "POST_MARKET_WRAP": "15:40"}

DEFAULT_TRACKED = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "SBIN.NS", "BHARTIARTL.NS", "ITC.NS", "KOTAKBANK.NS", "LT.NS",
    "TATAMOTORS.NS", "BAJFINANCE.NS", "AXISBANK.NS", "MARUTI.NS", "SUNPHARMA.NS"
]

class SentinelEngine:
    def __init__(self):
        self.is_running: bool = False
        self.tracked_symbols: List[str] = list(DEFAULT_TRACKED)
        self.worker_task: Optional[asyncio.Task] = None
        self.routine_task: Optional[asyncio.Task] = None
        self.last_routine_check: str = ""

    def scan_symbol(self, symbol: str) -> Optional[SentinelAlert]:
        try:
            df = get_stock_data(symbol, period="1mo", interval="1d")
            if df is not None and not df.empty:
                df = add_all_indicators(df)

            activity_findings = ActivityDesk.scan(symbol, df)
            technical_findings = TechnicalDesk.scan(symbol, df)
            news_findings = NewsDesk.scan(symbol)
            fundamentals_findings = FundamentalsDesk.scan(symbol)

            all_findings = activity_findings + technical_findings + news_findings + fundamentals_findings
            high_sig = [f for f in all_findings if f.significance in ("HIGH", "CRITICAL")]

            if not high_sig:
                return None

            primary_category = high_sig[0].desk
            if dispatcher.is_cooldown_active(symbol, primary_category):
                return None

            latest_price = float(df.iloc[-1]['Close']) if (df is not None and not df.empty) else 0.0
            review = GeminiSynthesizer.synthesize_alert(symbol, latest_price, all_findings)
            now = datetime.now(IST)
            market_session = str(df.index[-1])[:10] if df is not None and not df.empty else None
            dedup_category = f"{primary_category}:{market_session or 'unknown'}"
            if dispatcher.is_cooldown_active(symbol, dedup_category):
                return None

            alert = SentinelAlert(
                id=f"alert_{symbol}_{int(now.timestamp())}",
                symbol=symbol,
                title=f"{symbol.replace('.NS', '')}: {high_sig[0].headline}",
                summary=f"{len(all_findings)} desk findings. {high_sig[0].headline}",
                severity="CRITICAL" if any(f.significance == "CRITICAL" for f in all_findings) else "HIGH",
                findings=all_findings,
                analysis=review,
                created_at=now.isoformat(),
                data_as_of=market_session or "",
                market_data_session=market_session,
            )
            dispatcher.record_alert_time(symbol, dedup_category)
            return alert
        except Exception:
            return None

    async def run_routine(self, routine_type: str):
        quotes = await asyncio.to_thread(upstox_data.get_market_indices)
        now = datetime.now(IST)
        observations = []
        for quote in quotes.values():
            try:
                stamp = datetime.fromisoformat(quote["tradeTimestamp"])
                change = float(quote["changePercent"])
                price = float(quote["price"])
            except (KeyError, TypeError, ValueError):
                continue
            if stamp.tzinfo is None or stamp > now or not isfinite(change) or not isfinite(price) or price <= 0:
                continue
            name = quote.get("name")
            if name:
                observations.append((stamp.astimezone(IST), name, change))
        if not observations:
            return None
        latest = max(stamp for stamp, _, _ in observations)
        cues = [f"{name} {change:+.2f}% ({stamp:%H:%M} IST)" for stamp, name, change in observations
                if stamp.date() == latest.date()]
        digest = GeminiSynthesizer.synthesize_market_digest(
            routine_type=routine_type,
            macro_cues=cues,
            stocks_in_focus=[],
            sector_leaders=[],
        )
        digest.summary = f"{len(cues)} index observations from the {latest:%Y-%m-%d} session."
        digest.timestamp = now.isoformat()
        digest.source = "Upstox"
        digest.data_as_of = latest.isoformat()
        dispatcher.save_digest(digest)
        await dispatcher.broadcast_ws({"type": "SENTINEL_DIGEST", "digest": digest.model_dump()})
        return digest

    async def _routine_loop(self):
        while self.is_running:
            try:
                ist_now = ISTScheduler.get_ist_now()
                time_str = ist_now.strftime("%H:%M")
                for routine, scheduled_time in ROUTINE_SCHEDULE.items():
                    run_key = f"{routine}_{ist_now.date()}"
                    if (time_str == scheduled_time and self.last_routine_check != run_key
                            and get_default_calendar().is_trading_day(ist_now.date())):
                        self.last_routine_check = run_key
                        await self.run_routine(routine)
            except Exception:
                pass
            await asyncio.sleep(15)

    def is_market_open(self, now: Optional[datetime] = None) -> bool:
        """Return True only during active NSE trading session phases."""
        ist_now = now or datetime.now(IST)
        phase = get_default_calendar().get_session_phase(ist_now)
        return phase in {"orb", "active", "pre-close"}

    async def _loop(self):
        while self.is_running:
            try:
                if not self.is_market_open():
                    await asyncio.sleep(60)
                    continue
                for symbol in self.tracked_symbols:
                    if not self.is_running:
                        break
                    alert = await asyncio.to_thread(self.scan_symbol, symbol)
                    if alert:
                        await dispatcher.dispatch_alert(alert)
                    await asyncio.sleep(1)

            except Exception:
                pass
            await asyncio.sleep(15)

    def start(self):
        if not self.is_running:
            self.is_running = True
            self.worker_task = asyncio.create_task(self._loop())
            self.routine_task = asyncio.create_task(self._routine_loop())

    def stop(self):
        self.is_running = False
        if self.worker_task:
            self.worker_task.cancel()
        if self.routine_task:
            self.routine_task.cancel()

sentinel_engine = SentinelEngine()
