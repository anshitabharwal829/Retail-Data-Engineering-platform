from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_current_user
from app.models import User
from app.routers.cart import COOKIE, _cookies, _primary_images, render
from app.schemas.cart import CartOut
from app.schemas.engagement import WishlistAdd, WishlistItemOut
from app.services import carts, pricing, wishlist
from app.services.catalog import stock_status

router = APIRouter(prefix="/api/v1/me/wishlist", tags=["wishlist"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
GuestToken = Annotated[str | None, Cookie(alias=COOKIE)]


async def _list(session: AsyncSession, user: User) -> list[WishlistItemOut]:
    rows = await wishlist.active(session, user.id)
    images = await _primary_images(session, {p.id for _, _, p in rows})
    now = pricing.utc_now()
    out = []
    for item, variant, product in rows:
        price = pricing.current_price(product, variant, now)
        regular = pricing.regular_price(product, variant)
        status, _ = stock_status(variant)
        out.append(
            WishlistItemOut(
                id=item.id,
                variant_id=variant.id,
                product_slug=product.slug,
                product_name=product.name,
                brand=product.brand,
                variant_name=variant.name,
                image_url=images.get(product.id),
                price=price,
                regular_price=regular,
                discount_percent=pricing.discount_percent(regular, price),
                stock_status=status if product.is_active else "out_of_stock",
                added_at=item.created_at,
            )
        )
    return out


@router.get("", response_model=list[WishlistItemOut])
async def get_wishlist(session: Session, user: CurrentUser):
    return await _list(session, user)


@router.post("", response_model=list[WishlistItemOut])
async def add_to_wishlist(body: WishlistAdd, response: Response, session: Session, user: CurrentUser):
    _, created = await wishlist.add(session, user, body.variant_id)
    await session.commit()
    response.status_code = 201 if created else 200
    return await _list(session, user)


@router.delete("/{item_id}", response_model=list[WishlistItemOut])
async def remove_from_wishlist(item_id: int, session: Session, user: CurrentUser):
    wishlist.remove(await wishlist.own(session, user, item_id))
    await session.commit()
    return await _list(session, user)


@router.post("/{item_id}/move-to-cart", response_model=CartOut)
async def move_to_cart(item_id: int, response: Response, session: Session, user: CurrentUser, token: GuestToken = None):
    """One unit goes into the cart and the item leaves the wishlist, together or not at all."""
    item = await wishlist.own(session, user, item_id)
    resolved = await carts.resolve(session, user, token, create=True)
    assert resolved.cart is not None  # create=True always gives a cart
    await carts.add_quantity(session, resolved.cart, item.variant_id, 1)  # CartError if out of stock
    wishlist.remove(item, "moved_to_cart")
    await session.commit()
    _cookies(response, resolved)
    return await render(session, resolved.cart, user)
