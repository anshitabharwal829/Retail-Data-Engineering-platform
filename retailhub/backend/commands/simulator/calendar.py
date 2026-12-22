"""When people shop: weekdays vs weekends, festivals, and the hour of the day (IST)."""

import random
from datetime import date, datetime, time, timedelta

from app.utils.time import IST

# Festival days and the window around them that sells 3x a normal day
FESTIVALS: dict[date, str] = {
    date(2025, 3, 14): "Holi", date(2026, 3, 4): "Holi", date(2027, 3, 22): "Holi",
    date(2025, 10, 20): "Diwali", date(2026, 11, 8): "Diwali", date(2027, 10, 29): "Diwali",
}
WINDOW = {"Diwali": (-4, 1), "Holi": (-2, 0)}  # Dhanteras to the day after; Holi week-end
WEEKEND_BOOST = 1.4
FESTIVAL_BOOST = 3.0

# Relative traffic per IST hour: quiet nights, a lunch bump and a long evening peak
HOUR_WEIGHTS = [3, 2, 1, 1, 1, 1, 2, 4, 6, 8, 9, 10, 12, 12, 10, 9, 9, 10, 12, 15, 17, 18, 14, 8]


def festival(day: date) -> str | None:
    for when, name in FESTIVALS.items():
        before, after = WINDOW[name]
        if when + timedelta(days=before) <= day <= when + timedelta(days=after):
            return name
    return None


def multiplier(day: date) -> float:
    """3x in a festival window, 1.4x on Saturday and Sunday, else 1."""
    if festival(day):
        return FESTIVAL_BOOST
    return WEEKEND_BOOST if day.weekday() >= 5 else 1.0


def ist_midnight_utc(day: date) -> datetime:
    return datetime.combine(day, time()) - IST


def random_moment(rng: random.Random, day: date, not_before: datetime | None = None) -> datetime:
    """A naive-UTC moment on that IST day, following HOUR_WEIGHTS."""
    for _ in range(20):
        hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
        moment = ist_midnight_utc(day) + timedelta(hours=hour, seconds=rng.uniform(0, 3600))
        if not_before is None or moment > not_before:
            return moment
    assert not_before is not None  # with no lower bound the first draw always returns
    return max(not_before, ist_midnight_utc(day)) + timedelta(minutes=rng.uniform(1, 30))
