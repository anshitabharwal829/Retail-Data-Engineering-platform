"""Running code "in the past".

Two clocks must agree for a backdated write to look real:
- Python: app.utils.time.utc_now(), read by every service (sale prices, coupon
  validity, return windows, order numbers). clock_at() moves it.
- MySQL: CURRENT_TIMESTAMP(6) fills created_at/updated_at. SET @@session.timestamp
  moves it, but only for one connection, so each simulated action runs on a single
  connection held for the whole block (a pooled session could switch connections
  after a commit and lose the setting).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import engine
from app.utils.time import clock_at


def epoch(moment: datetime) -> float:
    return moment.replace(tzinfo=UTC).timestamp()


@asynccontextmanager
async def at(moment: datetime) -> AsyncIterator[AsyncSession]:
    """A session whose "now" is `moment` (naive UTC), in Python and in MySQL."""
    with clock_at(moment):
        async with engine.connect() as connection:
            await connection.execute(text("SET @@session.timestamp = :t"), {"t": epoch(moment)})
            await connection.commit()
            try:
                async with AsyncSession(bind=connection, expire_on_commit=False) as session:
                    yield session
            finally:
                await connection.rollback()
                await connection.execute(text("SET @@session.timestamp = DEFAULT"))
                await connection.commit()
