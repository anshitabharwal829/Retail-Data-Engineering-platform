"""Abandoned-cart detection.

A cart is abandoned when it is still active, has items, and neither the cart nor
any of its items changed for `cart_abandon_minutes` (site_settings, default 30).
The sweep is one UPDATE, so running it from two places at once is harmless.

An abandoned cart is not lost: when its owner comes back, carts.find_active
reactivates it. abandoned_at stays set, so a cart that later converts shows up as
"recovered" in the data.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, and_, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import SessionLocal
from app.models import Cart, CartItem, CartStatus
from app.redis_client import redis_client
from app.services import pricing, site_settings

logger = logging.getLogger("uvicorn.error")
DEFAULT_MINUTES = 30
SWEEP_EVERY_SECONDS = 60
# The traffic simulator writes carts with past timestamps; it sets this key while it runs
PAUSE_KEY = "abandoned-carts:paused"


async def mark_abandoned(session: AsyncSession, now: datetime | None = None) -> int:
    """Mark idle carts abandoned. Returns how many. The caller commits."""
    now = now or pricing.utc_now()
    minutes = await site_settings.get_int(session, site_settings.CART_ABANDON_MINUTES, DEFAULT_MINUTES)
    cutoff = now - timedelta(minutes=minutes)
    has_items = exists().where(CartItem.cart_id == Cart.id)
    recent_item = exists().where(and_(CartItem.cart_id == Cart.id, CartItem.updated_at >= cutoff))
    result = await session.execute(
        update(Cart)
        .where(Cart.status == CartStatus.ACTIVE, Cart.updated_at < cutoff, has_items, ~recent_item)
        .values(status=CartStatus.ABANDONED, abandoned_at=now)
        .execution_options(synchronize_session=False)
    )
    return cast(CursorResult[Any], result).rowcount


async def sweep_forever(every: float = SWEEP_EVERY_SECONDS) -> None:
    """Background task started with the API (see app.main)."""
    while True:
        try:
            if not await redis_client.exists(PAUSE_KEY):
                async with SessionLocal() as session:
                    count = await mark_abandoned(session)
                    await session.commit()
                if count:
                    logger.info("marked %d cart(s) abandoned", count)
        except asyncio.CancelledError:
            raise
        except Exception:  # the next sweep tries again
            logger.exception("abandoned-cart sweep failed")
        await asyncio.sleep(every)


async def latest_abandoned(session: AsyncSession, *, user_id=None, token=None) -> Cart | None:
    owner = Cart.user_id == user_id if user_id else Cart.session_id == token
    return await session.scalar(
        select(Cart)
        .where(owner, Cart.status == CartStatus.ABANDONED, exists().where(CartItem.cart_id == Cart.id))
        .order_by(Cart.abandoned_at.desc(), Cart.id.desc())
        .limit(1)
    )
