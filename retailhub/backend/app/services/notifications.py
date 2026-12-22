"""In-app notifications. Created in the same transaction as the change they describe."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.money import inr

from app.models import (
    Notification,
    NotificationType,
    Order,
    OrderStatus,
    Product,
    ProductVariant,
    WishlistItem,
)

S = OrderStatus

# Title and message for each status an order can move to. {n} is the order number.
ORDER_MESSAGES: dict[OrderStatus, tuple[str, str]] = {
    S.CONFIRMED: ("Order confirmed", "Your order {n} is confirmed. We will let you know when it ships."),
    S.PROCESSING: ("Packing your order", "We are packing order {n}."),
    S.SHIPPED: ("Order shipped", "Order {n} is on its way."),
    S.DELIVERED: ("Order delivered", "Order {n} was delivered. Tell others what you think: write a review."),
    S.CANCELLED: ("Order cancelled", "Order {n} was cancelled. If you paid, the money is on its way back."),
    S.REFUND_REQUESTED: ("Return requested", "We have your return request for order {n}."),
    S.RETURNED: ("Return received", "We received the items you returned from order {n}."),
    S.REFUNDED: ("Refund issued", "The refund for order {n} has been issued."),
}


def add(
    session: AsyncSession,
    user_id: int,
    type_: NotificationType,
    title: str,
    message: str,
    reference: tuple[str, str] | None = None,
) -> Notification:
    notification = Notification(
        user_id=user_id,
        type=type_,
        title=title,
        message=message[:500],
        reference_type=reference[0] if reference else None,
        reference_id=reference[1] if reference else None,
    )
    session.add(notification)
    return notification


def order_status_changed(
    session: AsyncSession, order: Order, previous: OrderStatus | None, to: OrderStatus, notes: str | None
) -> None:
    """Called by orders.set_status for every move; "pending" (placing the order) is silent."""
    if to == S.DELIVERED and previous == S.REFUND_REQUESTED:
        title = "Return not accepted"
        message = f"Your return request for order {order.order_number} was not accepted."
        if notes:
            message += f" Reason: {notes}"
    elif to == S.CANCELLED and order.payment_status.value == "failed":
        title, message = "Payment failed", f"Payment for order {order.order_number} did not go through, so it was cancelled."
    elif to in ORDER_MESSAGES:
        title, template = ORDER_MESSAGES[to]
        message = template.format(n=order.order_number)
    else:
        return
    add(session, order.user_id, NotificationType.ORDER_UPDATE, title, message, ("order", order.order_number))


async def back_in_stock(session: AsyncSession, variant: ProductVariant) -> None:
    """Tell everyone with this variant on their wishlist, once per restock (no unread repeats)."""
    user_ids = list(
        await session.scalars(
            select(WishlistItem.user_id).where(
                WishlistItem.variant_id == variant.id, WishlistItem.removed_at.is_(None)
            )
        )
    )
    if not user_ids:
        return
    product = await session.scalar(select(Product).where(Product.id == variant.product_id))
    if product is None or not product.is_active:
        return
    already = set(
        await session.scalars(
            select(Notification.user_id).where(
                Notification.user_id.in_(user_ids),
                Notification.type == NotificationType.BACK_IN_STOCK,
                Notification.reference_id == product.slug,
                Notification.is_read.is_(False),
            )
        )
    )
    label = product.name if variant.name == "Standard" else f"{product.name} ({variant.name})"
    for user_id in user_ids:
        if user_id not in already:
            add(
                session, user_id, NotificationType.BACK_IN_STOCK, "Back in stock",
                f"{label} from your wishlist is back in stock.", ("product", product.slug),
            )


def link(notification: Notification) -> str | None:
    if notification.reference_type == "order":
        return f"/orders/{notification.reference_id}"
    if notification.reference_type == "product":
        return f"/product/{notification.reference_id}"
    return None


async def price_drops(session: AsyncSession, product: Product, before: dict[int, Decimal], after: dict[int, Decimal]) -> None:
    """Tell wishlisters when the price of a variant they saved goes down."""
    dropped = {vid: (before[vid], after[vid]) for vid in after if vid in before and after[vid] < before[vid]}
    if not dropped or not product.is_active:
        return
    rows = await session.execute(
        select(WishlistItem.user_id, WishlistItem.variant_id).where(
            WishlistItem.variant_id.in_(dropped), WishlistItem.removed_at.is_(None)
        )
    )
    told: set[int] = set()
    for user_id, variant_id in rows:
        if user_id in told:  # one message per product, even with two variants saved
            continue
        told.add(user_id)
        old, new = dropped[variant_id]
        add(
            session, user_id, NotificationType.PRICE_DROP, "Price drop",
            f"{product.name} from your wishlist is now {inr(new)} (was {inr(old)}).", ("product", product.slug),
        )
