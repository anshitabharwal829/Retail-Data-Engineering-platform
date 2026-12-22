from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.dependencies import get_optional_user
from app.models import Cart, ProductImage, User
from app.schemas.cart import AddItem, ApplyCoupon, CartItemOut, CartOut, Totals, UpdateItem
from app.services import carts, wishlist
from app.services.quote import SHIPPING_FREE_FROM

router = APIRouter(prefix="/api/v1/cart", tags=["cart"])

COOKIE = "cart_session"
Session = Annotated[AsyncSession, Depends(get_session)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]
GuestToken = Annotated[str | None, Cookie(alias=COOKIE)]


def _cookies(response: Response, resolved: carts.Resolved) -> None:
    if resolved.new_token:
        response.set_cookie(
            COOKIE,
            resolved.new_token,
            max_age=30 * 24 * 60 * 60,
            path="/api/v1",
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
        )
    elif resolved.clear_token:
        response.delete_cookie(COOKIE, path="/api/v1")


async def _primary_images(session: AsyncSession, product_ids: set[int]) -> dict[int, str]:
    if not product_ids:
        return {}
    rows = await session.execute(
        select(ProductImage.product_id, ProductImage.image_url)
        .where(ProductImage.product_id.in_(product_ids))
        .order_by(ProductImage.is_primary.desc(), ProductImage.display_order)
    )
    images: dict[int, str] = {}
    for product_id, url in rows:
        images.setdefault(product_id, url)
    return images


async def render(session: AsyncSession, cart, user: User | None) -> CartOut:
    zero = Decimal("0.00")
    empty = Totals(subtotal=zero, discount=zero, tax=zero, shipping=zero, total=zero, free_shipping_remaining=SHIPPING_FREE_FROM)
    if cart is None or not cart.items:
        return CartOut(items=[], item_count=0, coupon_code=None, coupon_error=None, totals=empty, can_checkout=False)
    quote, lines = await carts.quote_cart(session, cart, user)
    priced = {line.variant.id: line for line in quote.lines}
    images = await _primary_images(session, {p.id for _, _, p in lines.items.values()})
    items = []
    for item_id, (item, variant, product) in lines.items.items():
        line = priced.get(variant.id)
        items.append(
            CartItemOut(
                id=item_id,
                variant_id=variant.id,
                product_slug=product.slug,
                product_name=product.name,
                variant_name=variant.name,
                attributes=variant.attributes or {},
                image_url=images.get(product.id),
                quantity=item.quantity,
                unit_price=line.unit_price if line else item.unit_price_snapshot,
                price_when_added=item.unit_price_snapshot,
                line_total=line.subtotal if line else Decimal("0.00"),
                stock_quantity=variant.stock_quantity if variant.is_active else 0,
                problem=lines.problems.get(item_id),
            )
        )
    after_discount = quote.subtotal - quote.discount
    return CartOut(
        items=items,
        item_count=sum(i.quantity for i in items),
        coupon_code=quote.coupon.code if quote.coupon else None,
        coupon_error=quote.coupon_error,
        totals=Totals(
            subtotal=quote.subtotal,
            discount=quote.discount,
            tax=quote.tax,
            shipping=quote.shipping,
            total=quote.total,
            free_shipping_remaining=max(SHIPPING_FREE_FROM - after_discount, Decimal("0.00")),
        ),
        can_checkout=bool(items) and not lines.problems and quote.coupon_error is None,
    )


async def _respond(session: AsyncSession, response: Response, resolved: carts.Resolved, user) -> CartOut:
    await session.commit()
    _cookies(response, resolved)
    return await render(session, resolved.cart, user)


@router.get("", response_model=CartOut)
async def get_cart(response: Response, session: Session, user: OptionalUser, token: GuestToken = None):
    resolved = await carts.resolve(session, user, token, create=False)
    return await _respond(session, response, resolved, user)


@router.post("/items", response_model=CartOut, status_code=201)
async def add_item(body: AddItem, response: Response, session: Session, user: OptionalUser, token: GuestToken = None):
    resolved = await carts.resolve(session, user, token, create=True)
    assert resolved.cart is not None  # create=True always gives a cart
    await carts.add_quantity(session, resolved.cart, body.variant_id, body.quantity)
    return await _respond(session, response, resolved, user)


@router.patch("/items/{item_id}", response_model=CartOut)
async def update_item(item_id: int, body: UpdateItem, response: Response, session: Session, user: OptionalUser, token: GuestToken = None):
    resolved, cart = await _existing(session, user, token)
    await carts.set_quantity(session, cart, item_id, body.quantity)
    return await _respond(session, response, resolved, user)


@router.delete("/items/{item_id}", response_model=CartOut)
async def remove_item(item_id: int, response: Response, session: Session, user: OptionalUser, token: GuestToken = None):
    resolved, cart = await _existing(session, user, token)
    await carts.remove(session, cart, item_id)
    return await _respond(session, response, resolved, user)


@router.post("/items/{item_id}/save-for-later", response_model=CartOut)
async def save_for_later(item_id: int, response: Response, session: Session, user: OptionalUser, token: GuestToken = None):
    """Move a cart line to the wishlist (needs an account: a wishlist belongs to a person)."""
    if user is None:
        raise HTTPException(401, "Log in to save items for later.")
    resolved, cart = await _existing(session, user, token)
    item = next((i for i in cart.items if i.id == item_id), None)
    if item is None:
        raise carts.CartError(404, "That item is not in your cart.")
    try:
        await wishlist.add(session, user, item.variant_id)
    except wishlist.WishlistError as error:
        raise carts.CartError(error.status, error.message) from None
    await carts.remove(session, cart, item_id)
    return await _respond(session, response, resolved, user)


@router.post("/apply-coupon", response_model=CartOut)
async def apply_coupon(body: ApplyCoupon, response: Response, session: Session, user: OptionalUser, token: GuestToken = None):
    resolved, cart = await _existing(session, user, token)
    coupon = await carts.find_coupon(session, body.code)
    if coupon is None:
        raise carts.CartError(404, "That coupon code does not exist.")
    previous = cart.coupon_id
    cart.coupon_id = coupon.id
    quote, _ = await carts.quote_cart(session, cart, user)
    if quote.coupon_error:
        cart.coupon_id = previous
        await session.rollback()
        raise carts.CartError(422, quote.coupon_error)
    return await _respond(session, response, resolved, user)


@router.delete("/remove-coupon", response_model=CartOut)
async def remove_coupon(response: Response, session: Session, user: OptionalUser, token: GuestToken = None):
    resolved, cart = await _existing(session, user, token)
    cart.coupon_id = None
    return await _respond(session, response, resolved, user)


async def _existing(session, user, token) -> tuple[carts.Resolved, Cart]:
    resolved = await carts.resolve(session, user, token, create=False)
    if resolved.cart is None:
        raise HTTPException(404, "Your cart is empty.")
    return resolved, resolved.cart


def cart_error_handler(_: Request, error: carts.CartError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content={"detail": error.message, **error.extra})
