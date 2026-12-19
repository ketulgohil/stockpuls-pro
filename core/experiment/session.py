"""Session gating for the paper experiment.

The experiment may only evaluate entries during 09:30–14:55 IST on a regular
NSE trading day. Special sessions (for example Muhurat trading) and dates
outside the validated calendar window disable entries entirely until a
validated schedule is supplied. Exits and square-off remain possible whenever
the session is open.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Optional, Tuple

from core.trader_core.calendar import (
    CalendarError,
    ExchangeCalendar,
    IST,
    get_default_calendar,
)

WARMUP_BARS = 200
SESSION_START = time(9, 15)
SESSION_END = time(15, 30)
ENTRY_START = time(9, 30)
ENTRY_END = time(14, 55)  # inclusive
NO_ENTRY_AFTER = time(15, 0)
SQUARE_OFF = time(15, 15)


def _to_ist(value: datetime) -> datetime:
    """Return an IST-aware datetime, treating naive values as IST."""
    if value.tzinfo is None:
        return value.replace(tzinfo=IST)
    return value.astimezone(IST)


def _at(day: date, clock: time) -> datetime:
    return datetime(day.year, day.month, day.day, clock.hour, clock.minute, clock.second, tzinfo=IST)


@dataclass(frozen=True)
class SessionPlan:
    """Everything the worker needs to know about one trading date."""

    trading_date: date
    is_trading_day: bool
    is_special_session: bool
    entries_allowed: bool
    reason: str
    session_start: Optional[datetime]
    session_end: Optional[datetime]
    entry_start: Optional[datetime]
    entry_end: Optional[datetime]
    square_off_at: Optional[datetime]
    warmup_bars_required: int = WARMUP_BARS

    def allows_entries_at(self, at: datetime, *, warmed_up: bool = True) -> Tuple[bool, str]:
        """Time-of-day entry check for this plan."""
        if not self.entries_allowed:
            return False, self.reason
        if not warmed_up:
            return False, "warm-up incomplete"
        current = _to_ist(at)
        if current.date() != self.trading_date:
            return False, "not the planned trading date"
        if self.entry_start is None or self.entry_end is None:
            return False, self.reason
        if current < self.entry_start:
            return False, "entry window not open"
        if current > self.entry_end:
            return False, "entry window closed"
        return True, "entry window open"


def build_session_plan(
    now: Optional[datetime] = None,
    calendar: Optional[ExchangeCalendar] = None,
) -> SessionPlan:
    """Build the session plan for the IST date containing ``now``."""
    current = _to_ist(now or datetime.now(IST))
    cal = calendar or get_default_calendar()
    day = current.date()

    try:
        cal.check_valid_for_date(day)
    except CalendarError as exc:
        return SessionPlan(
            trading_date=day,
            is_trading_day=False,
            is_special_session=False,
            entries_allowed=False,
            reason="calendar invalid for date: %s" % exc,
            session_start=None,
            session_end=None,
            entry_start=None,
            entry_end=None,
            square_off_at=None,
        )

    is_trading = cal.is_trading_day(day)
    is_special = day.isoformat() in getattr(cal, "special_sessions", {})
    if not is_trading:
        return SessionPlan(
            trading_date=day,
            is_trading_day=False,
            is_special_session=is_special,
            entries_allowed=False,
            reason="exchange closed",
            session_start=None,
            session_end=None,
            entry_start=None,
            entry_end=None,
            square_off_at=None,
        )

    if is_special:
        return SessionPlan(
            trading_date=day,
            is_trading_day=True,
            is_special_session=True,
            entries_allowed=False,
            reason="special session requires a validated schedule",
            session_start=None,
            session_end=None,
            entry_start=None,
            entry_end=None,
            square_off_at=None,
        )

    return SessionPlan(
        trading_date=day,
        is_trading_day=True,
        is_special_session=False,
        entries_allowed=True,
        reason="regular session",
        session_start=_at(day, SESSION_START),
        session_end=_at(day, SESSION_END),
        entry_start=_at(day, ENTRY_START),
        entry_end=_at(day, ENTRY_END),
        square_off_at=_at(day, SQUARE_OFF),
    )


def can_enter(plan: SessionPlan, at: datetime, *, warmed_up: bool = True) -> Tuple[bool, str]:
    """Convenience wrapper around :meth:`SessionPlan.allows_entries_at`."""
    return plan.allows_entries_at(at, warmed_up=warmed_up)


def can_square_off(plan: SessionPlan, at: datetime) -> Tuple[bool, str]:
    """Square-off is allowed from 15:15 until the session close."""
    if not plan.is_trading_day:
        return False, plan.reason
    if plan.square_off_at is None or plan.session_end is None:
        return False, plan.reason
    current = _to_ist(at)
    if current < plan.square_off_at:
        return False, "before square-off time"
    if current > plan.session_end:
        return False, "session closed"
    return True, "square-off window"
