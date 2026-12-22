"""Carts for guests (cookie token) and signed-in users, and merging the two."""

import secrets
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from app.models import (
    Cart,
    CartItem,
    CartStatus,
    Category,
    Coupon,
    CouponUsage,
    Order,
    OrderStatus,
    Product,
    ProductVariant,
    User,
)
from app.services import abandoned_carts, pricing
from app.services.catalog import active_categories
from app.services.quote import Line, Quote, build_quote

MAX_PER_ITEM = 10
REVIVE_WITHIN = timedelta(days=30)  # older abandoned carts stay abandoned


class CartError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


# ---------- finding and creating carts ----------


async def find_active(session: AsyncSession, *, user_id=None, token=None, revive: bool = True) -> Cart | None:
    """The owner's active cart. If they have none but recently abandoned one, it comes back."""
    query = select(Cart).where(Cart.status == CartStatus.ACTIVE)
    query = query.where(Cart.user_id == user_id) if user_id else query.where(Cart.session_id == token)
    cart = await session.scalar(query)
    if cart is not None or not revive or not (user_id or token):
        return cart
    old = await abandoned_carts.latest_abandoned(session, user_id=user_id, token=token)
    if old is None or old.abandoned_at is None or old.abandoned_at < pricing.utc_now() - REVIVE_WITHIN:
        return None
    try:
        async with session.begin_nested():
            old.status = CartStatus.ACTIVE  # abandoned_at stays: this is now a recovered cart
        return old
    except IntegrityError:  # a parallel request created an active cart first
        return await session.scalar(query)


async def _create(session: AsyncSession, **owner) -> Cart:
    """The unique index allows one active cart per owner; if a parallel request won, use its cart."""
    try:
        async with session.begin_nested():
            cart = Cart(**owner, items=[])  # a new cart has no items to load
            session.add(cart)
        return cart
    except IntegrityError:
        existing = await find_active(session, user_id=owner.get("user_id"), token=owner.get("session_id"))
        if existing is None:
            raise
        return existing


@dataclass
class Resolved:
    cart: Cart | None
    new_token: str | None = None  # set the guest cookie
    clear_token: bool = False  # the guest cart was merged; drop the cookie


async def resolve(session: AsyncSession, user: User | None, token: str | None, create: bool) -> Resolved:
    if user is None:
        cart = await find_active(session, token=token) if token else None
        if cart is None and create:
            new_token = secrets.token_urlsafe(32)
            return Resolved(await _create(session, session_id=new_token), new_token=new_token)
        return Resolved(cart)

    guest = await find_active(session, token=token) if token else None
    cart = await find_active(session, user_id=user.id)
    if guest is not None and guest.user_id is None:
        if cart is None:  # the guest cart simply becomes the user's cart
            guest.user_id, guest.session_id = user.id, None
            await session.flush()
            return Resolved(guest, clear_token=True)
        await merge(session, guest, cart)
        return Resolved(cart, clear_token=True)
    if cart is None and create:
        cart = await _create(session, user_id=user.id)
    return Resolved(cart, clear_token=token is not None)


async def merge(session: AsyncSession, guest: Cart, target: Cart) -> None:
    """Add the guest's items to the user's cart, capped at what is in stock."""
    for item in guest.items:
        await add_quantity(session, target, item.variant_id, item.quantity, cap=True)
    if target.coupon_id is None:
        target.coupon_id = guest.coupon_id
    guest.status = CartStatus.MERGED
    await session.flush()


# ---------- items ----------


async def _sellable_variant(session: AsyncSession, variant_id: int) -> tuple[ProductVariant, Product]:
    row = (
        await session.execute(
            select(ProductVariant, Product)
            .join(Product, Product.id == ProductVariant.product_id)
            .options(raiseload(Product.images), raiseload(Product.variants))
            .where(ProductVariant.id == variant_id)
        )
    ).first()
    if row is None or not row[0].is_active or not row[1].is_active or not row[1].category.is_active:
        raise CartError(404, "This product is not available.")
    return row[0], row[1]


async def add_quantity(
    session: AsyncSession, cart: Cart, variant_id: int, quantity: int, *, cap: bool = False
) -> CartItem | None:
    """Add to the existing line or start one. With cap=True, trim instead of failing."""
    variant, product = await _sellable_variant(session, variant_id)
    item = next((i for i in cart.items if i.variant_id == variant_id), None)
    wanted = (item.quantity if item else 0) + quantity
    limit = min(MAX_PER_ITEM, variant.stock_quantity)
    if wanted > limit:
        if not cap:
            if variant.stock_quantity < MAX_PER_ITEM or wanted > variant.stock_quantity:
                available = max(0, variant.stock_quantity - (item.quantity if item else 0))
                raise CartError(
                    409,
                    f"Only {variant.stock_quantity} in stock." if variant.stock_quantity else "This item is out of stock.",
                    available=available,
                )
            raise CartError(422, f"You can buy at most {MAX_PER_ITEM} of one item.")
        wanted = limit
    if wanted <= 0:
        return item
    price = pricing.current_price(product, variant, pricing.utc_now())
    if item:
        item.quantity = wanted
    else:
        item = CartItem(cart_id=cart.id, variant_id=variant_id, quantity=wanted, unit_price_snapshot=price)
        session.add(item)
        cart.items.append(item)
    await session.flush()
    return item


async def set_quantity(session: AsyncSession, cart: Cart, item_id: int, quantity: int) -> None:
    item = next((i for i in cart.items if i.id == item_id), None)
    if item is None:
        raise CartError(404, "That item is not in your cart.")
    variant, _ = await _sellable_variant(session, item.variant_id)
    if quantity > MAX_PER_ITEM:
        raise CartError(422, f"You can buy at most {MAX_PER_ITEM} of one item.")
    if quantity > variant.stock_quantity:
        raise CartError(409, f"Only {variant.stock_quantity} in stock.", available=variant.stock_quantity)
    item.quantity = quantity
    await session.flush()


async def remove(session: AsyncSession, cart: Cart, item_id: int) -> None:
    item = next((i for i in cart.items if i.id == item_id), None)
    if item is None:
        raise CartError(404, "That item is not in your cart.")
    cart.items.remove(item)
    await session.delete(item)  # a cart line is working state, not business history
    await session.flush()


# ---------- coupons ----------


async def find_coupon(session: AsyncSession, code: str) -> Coupon | None:
    return await session.scalar(select(Coupon).where(Coupon.code == code.strip().upper()))


async def per_user_problem(session: AsyncSession, coupon: Coupon, user: User | None) -> str | None:
    if coupon.per_user_limit is None:
        return None
    if user is None:
        return None  # checked again at checkout, where a login is required
    used = await session.scalar(
        select(func.count())
        .select_from(CouponUsage)
        .join(Order, Order.id == CouponUsage.order_id)
        .where(
            CouponUsage.coupon_id == coupon.id,
            CouponUsage.user_id == user.id,
            Order.status != OrderStatus.CANCELLED,
        )
    )
    if (used or 0) >= coupon.per_user_limit:  # COUNT(*) is never NULL
        return "You have already used this coupon."
    return None


# ---------- pricing a cart ----------


@dataclass
class CartLines:
    sellable: list[Line]
    problems: dict[int, str]  # cart item id -> what is wrong with it
    items: dict[int, tuple[CartItem, ProductVariant, Product]]


async def load_lines(session: AsyncSession, cart: Cart) -> CartLines:
    ids = [i.variant_id for i in cart.items]
    rows = (
        await session.execute(
            select(ProductVariant, Product)
            .join(Product, Product.id == ProductVariant.product_id)
            .options(raiseload(Product.images), raiseload(Product.variants))
            .where(ProductVariant.id.in_(ids))
        )
    ).all() if ids else []
    by_variant = {v.id: (v, p) for v, p in rows}
    result = CartLines([], {}, {})
    for item in cart.items:
        variant, product = by_variant[item.variant_id]
        result.items[item.id] = (item, variant, product)
        if not (variant.is_active and product.is_active and product.category.is_active):
            result.problems[item.id] = "No longer available. Please remove it."
        elif variant.stock_quantity == 0:
            result.problems[item.id] = "Out of stock. Please remove it."
        elif item.quantity > variant.stock_quantity:
            result.problems[item.id] = f"Only {variant.stock_quantity} left. Please lower the quantity."
        if item.id not in result.problems or "Only" in result.problems[item.id]:
            result.sellable.append(Line(variant=variant, product=product, quantity=item.quantity))
    return result


async def quote_cart(
    session: AsyncSession, cart: Cart, user: User | None, categories: list[Category] | None = None
) -> tuple[Quote, CartLines]:
    lines = await load_lines(session, cart)
    coupon = await session.get(Coupon, cart.coupon_id) if cart.coupon_id else None
    extra = await per_user_problem(session, coupon, user) if coupon else None
    categories = categories if categories is not None else await active_categories(session)
    return build_quote(lines.sellable, coupon, categories, pricing.utc_now(), extra), lines
