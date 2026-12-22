"""The database stores naive UTC; people in India think in IST calendar days."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, text

IST = timedelta(hours=5, minutes=30)

# The traffic simulator replays past days: while it runs, "now" is the simulated time.
# MySQL's own clock is moved with SET @@session.timestamp (see commands/simulator).
_simulated_now: ContextVar[datetime | None] = ContextVar("simulated_now", default=None)


def utc_now() -> datetime:
    """Naive UTC, matching how DATETIME columns are stored. The only clock the app reads."""
    return _simulated_now.get() or datetime.now(UTC).replace(tzinfo=None)


@contextmanager
def clock_at(moment: datetime) -> Iterator[None]:
    """Make utc_now() return `moment` (naive UTC) inside the block."""
    token = _simulated_now.set(moment)
    try:
        yield
    finally:
        _simulated_now.reset(token)


def ist_day_start_utc(day: date) -> datetime:
    """Midnight IST on that day, as naive UTC."""
    return datetime(day.year, day.month, day.day) - IST


def ist_today(now_utc: datetime) -> date:
    return (now_utc + IST).date()


def ist_range(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    """[start, end) in UTC covering both IST days in full."""
    return ist_day_start_utc(date_from), ist_day_start_utc(date_to + timedelta(days=1))


def ist_date_sql(column):
    """SQL: the IST calendar day of a UTC column (no time-zone tables needed)."""
    return func.date(func.date_add(column, text("INTERVAL 330 MINUTE")))
