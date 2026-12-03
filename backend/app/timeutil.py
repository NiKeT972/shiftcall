"""Time helpers. Everything in ShiftCall runs on India Standard Time, never the machine's clock zone.

`set_now()` lets tests (and the evaluation script) freeze "now" to a fixed IST moment.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from .config import settings

IST = ZoneInfo(settings.timezone)
_frozen: Optional[datetime] = None


def set_now(dt: Optional[datetime]) -> None:
    """Freeze the clock (tests). Naive datetimes are taken as IST. Pass None to unfreeze."""
    global _frozen
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    _frozen = dt


def now_ist() -> datetime:
    if _frozen is not None:
        return _frozen.astimezone(IST)
    return datetime.now(IST)


def today_ist() -> date:
    return now_ist().date()


def at_ist(d: date, t: time) -> datetime:
    """An aware datetime for date `d` at wall-clock time `t` in IST."""
    return datetime.combine(d, t, tzinfo=IST)


def to_ist(dt: datetime) -> datetime:
    """Database values come back naive (SQLite); they are stored as IST wall-clock time."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def naive_ist(dt: datetime) -> datetime:
    """Store datetimes as naive IST wall-clock values, which works the same on SQLite and Postgres."""
    return to_ist(dt).replace(tzinfo=None)


def week_bounds(d: date) -> tuple[date, date]:
    """Monday..Sunday of the week containing d."""
    start = d - timedelta(days=d.weekday())
    return start, start + timedelta(days=6)


def month_bounds(d: date) -> tuple[date, date]:
    start = d.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt - timedelta(days=1)
