from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


def locked(query):
    """SELECT ... FOR UPDATE that also replaces any copy already in the session.

    Without populate_existing, SQLAlchemy returns the object it loaded earlier in the
    transaction, with its old values, so two checkouts could both sell the last unit.
    """
    return query.with_for_update().execution_options(populate_existing=True)
