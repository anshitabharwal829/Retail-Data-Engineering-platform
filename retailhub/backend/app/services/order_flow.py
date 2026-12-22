"""What can happen to an order after it is placed: the order state machine.

Every move goes through change_status(), which checks the move is allowed,
writes order_status_history (through set_status) and applies its side effects,
all in one transaction with the order row locked.
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import locked
from app.models import (
    ChangeType,
    Order,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    ReferenceType,
    User,
    UserRole,
    Wallet,
)
from app.services import pricing
from app.services.inventory import adjust_stock
from app.services.orders import CheckoutError, release_coupon, return_stock, set_status

S = OrderStatus
RETURN_WINDOW = timedelta(days=7)

# Moves an admin may make. "pending" is confirmed only by a successful payment.
ADMIN_MOVES: dict[OrderStatus, set[OrderStatus]] = {
    S.PENDING: {S.CANCELLED},
    S.CONFIRMED: {S.PROCESSING, S.CANCELLED},
    S.PROCESSING: {S.SHIPPED, S.CANCELLED},
    S.SHIPPED: {S.DELIVERED},
    S.DELIVERED: {S.REFUND_REQUESTED},
    S.REFUND_REQUESTED: {S.RETURNED, S.DELIVERED},  # back to delivered = return rejected
    S.RETURNED: {S.REFUNDED},
    S.CANCELLED: set(),
    S.REFUNDED: set(),
}
CUSTOMER_CANCELLABLE = {S.CONFIRMED, S.PROCESSING}


class OrderFlowError(CheckoutError):
    pass


def allowed_for_admin(order: Order) -> list[OrderStatus]:
    return sorted(ADMIN_MOVES[order.status], key=list(S).index)


def can_cancel(order: Order) -> bool:
    return order.status in CUSTOMER_CANCELLABLE


def can_return(order: Order) -> bool:
    return (
        order.status == S.DELIVERED
        and order.delivered_at is not None
        and pricing.utc_now() - order.delivered_at <= RETURN_WINDOW
    )


async def lock_order(session: AsyncSession, order_number: str) -> Order | None:
    return await session.scalar(locked(select(Order).where(Order.order_number == order_number)))


async def _refund(session: AsyncSession, order: Order) -> None:
    """Mock refund of the full amount. Wallet money goes back to the wallet."""
    if order.payment_method == PaymentMethod.WALLET_MOCK:
        wallet = await session.scalar(locked(select(Wallet).where(Wallet.user_id == order.user_id)))
        if wallet is None:
            wallet = Wallet(user_id=order.user_id, balance=0)
            session.add(wallet)
        wallet.balance += order.total_amount
    order.payment_status = PaymentStatus.REFUNDED


async def change_status(
    session: AsyncSession,
    order_number: str,
    to: OrderStatus,
    actor: User,
    notes: str | None = None,
    *,
    as_customer: bool = False,
) -> Order:
    """Caller commits. Raises OrderFlowError (404/409) without changing anything."""
    order = await lock_order(session, order_number)
    if order is None or (as_customer and order.user_id != actor.id):
        raise OrderFlowError(404, "Order not found")
    if as_customer:
        if to == S.CANCELLED and not can_cancel(order):
            raise OrderFlowError(409, "This order can no longer be cancelled. It may already have shipped.")
        if to == S.REFUND_REQUESTED and not can_return(order):
            raise OrderFlowError(409, "Returns are possible within 7 days of delivery.")
        if to not in (S.CANCELLED, S.REFUND_REQUESTED):
            raise OrderFlowError(403, "Only the store can make that change.")
    elif actor.role != UserRole.ADMIN:
        raise OrderFlowError(403, "You do not have access to this")
    if to not in ADMIN_MOVES[order.status]:
        raise OrderFlowError(409, f"An order that is {order.status.replace('_', ' ')} cannot become {to.replace('_', ' ')}.")
    if to == S.DELIVERED and order.status == S.REFUND_REQUESTED and not notes:
        raise OrderFlowError(422, "Say why the return was rejected.")

    previous = order.status
    await set_status(session, order, to, changed_by=actor.id, notes=notes)

    if to == S.CANCELLED:
        order.cancel_reason = notes or ("cancelled by customer" if as_customer else "cancelled by store")
        # Same lock order as checkout (coupon, wallet, stock), so the two never deadlock
        await release_coupon(session, order)
        if order.payment_status == PaymentStatus.PAID:
            await _refund(session, order)
        await return_stock(session, order)
    elif to == S.DELIVERED and previous == S.SHIPPED and order.payment_method == PaymentMethod.COD:
        order.payment_status = PaymentStatus.PAID  # cash collected at the door
    elif to == S.RETURNED:
        for item in sorted(order.items, key=lambda i: i.variant_id):
            await adjust_stock(
                session, item.variant_id, item.quantity, ChangeType.RETURN, ReferenceType.ORDER,
                reference_id=order.order_number, notes="returned by customer", created_by=actor.id,
            )
    elif to == S.REFUNDED:
        await _refund(session, order)
    await session.flush()
    return order
