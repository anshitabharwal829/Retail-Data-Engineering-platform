"""Wishlists. Removing an item stamps removed_at instead of deleting the row."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from app.models import Product, ProductVariant, User, WishlistItem
from app.services import pricing


class WishlistError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


MAX_ITEMS = 200


async def active(session: AsyncSession, user_id: int) -> list[tuple[WishlistItem, ProductVariant, Product]]:
    rows = await session.execute(
        select(WishlistItem, ProductVariant, Product)
        .join(ProductVariant, ProductVariant.id == WishlistItem.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .options(raiseload(Product.images), raiseload(Product.variants))
        .where(WishlistItem.user_id == user_id, WishlistItem.removed_at.is_(None))
        .order_by(WishlistItem.created_at.desc(), WishlistItem.id.desc())
    )
    return [(item, variant, product) for item, variant, product in rows]


async def add(session: AsyncSession, user: User, variant_id: int) -> tuple[WishlistItem, bool]:
    """Returns (item, created). Adding something already on the list is not an error."""
    existing = await session.scalar(
        select(WishlistItem).where(
            WishlistItem.user_id == user.id,
            WishlistItem.variant_id == variant_id,
            WishlistItem.removed_at.is_(None),
        )
    )
    if existing:
        return existing, False
    variant = await session.scalar(select(ProductVariant).where(ProductVariant.id == variant_id))
    product = variant and await session.scalar(
        select(Product).options(raiseload(Product.images), raiseload(Product.variants)).where(Product.id == variant.product_id)
    )
    if not variant or not variant.is_active or not product or not product.is_active:
        raise WishlistError(404, "This product is not available.")
    if len(await active(session, user.id)) >= MAX_ITEMS:
        raise WishlistError(422, f"Your wishlist is full ({MAX_ITEMS} items). Remove something first.")
    item = WishlistItem(user_id=user.id, variant_id=variant_id)
    try:
        async with session.begin_nested():  # leaving the block flushes the insert
            session.add(item)
    except IntegrityError:  # a parallel request added it first: use that row
        winner = await session.scalar(
            select(WishlistItem).where(
                WishlistItem.user_id == user.id,
                WishlistItem.variant_id == variant_id,
                WishlistItem.removed_at.is_(None),
            )
        )
        if winner is None:
            raise
        return winner, False
    return item, True


async def own(session: AsyncSession, user: User, item_id: int) -> WishlistItem:
    item = await session.get(WishlistItem, item_id)
    if item is None or item.user_id != user.id or item.removed_at is not None:
        raise WishlistError(404, "That item is not on your wishlist.")
    return item


def remove(item: WishlistItem, reason: str = "removed") -> None:
    item.removed_at = pricing.utc_now()
    item.removed_reason = reason
