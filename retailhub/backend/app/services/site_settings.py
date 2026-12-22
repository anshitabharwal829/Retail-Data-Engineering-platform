"""Shop-wide settings stored in site_settings (key/value text)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SiteSetting

CART_ABANDON_MINUTES = "cart_abandon_minutes"


async def get_int(session: AsyncSession, key: str, default: int) -> int:
    value = await session.scalar(select(SiteSetting.value).where(SiteSetting.key == key))
    try:
        return int(value) if value is not None else default
    except ValueError:
        return default


async def put(session: AsyncSession, key: str, value: str, description: str | None = None, updated_by: int | None = None) -> None:
    setting = await session.scalar(select(SiteSetting).where(SiteSetting.key == key))
    if setting is None:
        session.add(SiteSetting(key=key, value=value, description=description, updated_by=updated_by))
    else:
        setting.value, setting.updated_by = value, updated_by
        if description is not None:
            setting.description = description
    await session.flush()
