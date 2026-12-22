"""The database stores naive UTC; people in India think in IST calendar days."""

from datetime import date, datetime, timedelta

from sqlalchemy import func, text

IST = timedelta(hours=5, minutes=30)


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
