from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_current_user
from app.models import Address, Coupon, CouponUsage, Order, OrderStatus, Product, ProductImage, ProductVariant, User
from app.schemas.account import AddressOut
from app.schemas.order import (
    CancelRequest,
    OrderItemOut,
    OrderList,
    OrderOut,
    OrderSummary,
    PlaceOrder,
    ReturnRequest,
    StatusChange,
)
from app.services import order_flow, orders, rate_limit
from app.services.orders import CheckoutError, CheckoutRequest

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]


async def order_out(session: AsyncSession, order: Order) -> OrderOut:
    variant_ids = [i.variant_id for i in order.items]
    rows = (await session.execute(
        select(ProductVariant.id, Product.id, Product.slug)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(ProductVariant.id.in_(variant_ids))
    )).all() if variant_ids else []
    products = {vid: (pid, slug) for vid, pid, slug in rows}
    images: dict[int, str] = {}
    if products:
        image_rows = await session.execute(
            select(ProductImage.product_id, ProductImage.image_url)
            .where(ProductImage.product_id.in_({pid for pid, _ in products.values()}))
            .order_by(ProductImage.is_primary.desc(), ProductImage.display_order)
        )
        for pid, url in image_rows:
            images.setdefault(pid, url)
    coupon_code = await session.scalar(
        select(Coupon.code).join(CouponUsage, CouponUsage.coupon_id == Coupon.id).where(CouponUsage.order_id == order.id)
    )
    shipping = await session.get(Address, order.shipping_address_id)
    billing = await session.get(Address, order.billing_address_id)
    return OrderOut(
        order_number=order.order_number,
        status=order.status,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        subtotal=order.subtotal,
        discount_amount=order.discount_amount,
        tax_amount=order.tax_amount,
        shipping_amount=order.shipping_amount,
        total_amount=order.total_amount,
        currency=order.currency,
        coupon_code=coupon_code,
        cancel_reason=order.cancel_reason,
        notes=order.notes,
        created_at=order.created_at,
        items=[
            OrderItemOut(
                variant_id=i.variant_id,
                product_slug=products.get(i.variant_id, (None, None))[1],
                image_url=images.get(products[i.variant_id][0]) if i.variant_id in products else None,
                product_name=i.product_name_snapshot,
                variant_name=i.variant_name_snapshot,
                quantity=i.quantity,
                unit_price=i.unit_price,
                discount_per_unit=i.discount_per_unit,
                tax_per_unit=i.tax_per_unit,
                line_total=i.line_total,
            )
            for i in order.items
        ],
        history=[
            StatusChange(from_status=h.from_status, to_status=h.to_status, notes=h.notes, created_at=h.created_at)
            for h in order.history
        ],
        shipping_address=AddressOut.model_validate(shipping),
        billing_address=AddressOut.model_validate(billing),
        can_cancel=order_flow.can_cancel(order),
        can_return=order_flow.can_return(order),
    )


@router.post("", response_model=OrderOut, status_code=201)
async def place_order(
    body: PlaceOrder,
    response: Response,
    session: Session,
    user: CurrentUser,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=64)],
):
    await rate_limit.hit(rate_limit.CHECKOUT_PER_USER, str(user.id))
    order, created = await orders.place_order(
        session,
        user,
        CheckoutRequest(
            shipping_address_id=body.shipping_address_id,
            billing_address_id=body.billing_address_id,
            payment_method=body.payment_method,
            card_number=body.card_number,
            notes=body.notes,
            expected_total=body.expected_total,
            idempotency_key=idempotency_key,
        ),
    )
    if not created:
        response.status_code = 200  # the same request again: same order, nothing charged twice
    await session.refresh(order)  # load the columns MySQL filled in (created_at, currency...)
    return await order_out(session, order)


@router.get("", response_model=OrderList)
async def my_orders(
    session: Session,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    total = await session.scalar(select(func.count()).select_from(Order).where(Order.user_id == user.id))
    found = await session.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc(), Order.id.desc()).limit(limit).offset(offset)
    )
    return OrderList(
        total=total,
        items=[
            OrderSummary(
                order_number=o.order_number,
                status=o.status,
                payment_status=o.payment_status,
                total_amount=o.total_amount,
                item_count=sum(i.quantity for i in o.items),
                first_item=o.items[0].product_name_snapshot if o.items else "",
                created_at=o.created_at,
            )
            for o in found
        ],
    )


@router.get("/{order_number}", response_model=OrderOut)
async def order_detail(order_number: str, session: Session, user: CurrentUser):
    order = await session.scalar(select(Order).where(Order.order_number == order_number))
    if order is None or order.user_id != user.id:  # someone else's order looks the same as a missing one
        raise HTTPException(404, "Order not found")
    return await order_out(session, order)


@router.post("/{order_number}/cancel", response_model=OrderOut)
async def cancel_order(order_number: str, body: CancelRequest, session: Session, user: CurrentUser):
    order = await order_flow.change_status(
        session, order_number, OrderStatus.CANCELLED, user, body.reason or "cancelled by customer", as_customer=True
    )
    await session.commit()
    await session.refresh(order)
    return await order_out(session, order)


@router.post("/{order_number}/return", response_model=OrderOut)
async def request_return(order_number: str, body: ReturnRequest, session: Session, user: CurrentUser):
    order = await order_flow.change_status(
        session, order_number, OrderStatus.REFUND_REQUESTED, user, body.reason, as_customer=True
    )
    await session.commit()
    await session.refresh(order)
    return await order_out(session, order)


def checkout_error_handler(_: Request, error: CheckoutError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content={"detail": error.message, **error.extra})


