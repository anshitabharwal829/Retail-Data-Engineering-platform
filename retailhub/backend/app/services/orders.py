"""Placing orders.

Step 1, one transaction: lock the coupon and wallet rows, number the order, create
it with its lines and first status-history row, deduct stock through adjust_stock,
record the coupon use and close the cart. Either all of it happens or none of it.

Step 2, after that commit: UPI and card payments run. No database locks are held
while the mock UPI app "waits" for two seconds. If the payment fails, the order is
cancelled, its stock and coupon are given back and the items return to the cart.
"""

from contextlib import suppress
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import locked
from app.models import (
    Address,
    CartStatus,
    ChangeType,
    Coupon,
    CouponUsage,
    Order,
    OrderItem,
    OrderStatus,
    OrderStatusHistory,
    PaymentMethod,
    PaymentStatus,
    ReferenceType,
    User,
    Wallet,
)
from app.services import carts, notifications, payments, pricing
from app.services.inventory import InsufficientStock, adjust_stock

IST = timedelta(hours=5, minutes=30)


class CheckoutError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


@dataclass
class CheckoutRequest:
    shipping_address_id: int
    billing_address_id: int | None
    payment_method: PaymentMethod
    card_number: str | None
    notes: str | None
    expected_total: Decimal
    idempotency_key: str


async def set_status(
    session: AsyncSession,
    order: Order,
    to: OrderStatus,
    changed_by: int | None = None,
    notes: str | None = None,
) -> None:
    """The only way to change order.status: it always writes order_status_history
    and tells the customer through an in-app notification."""
    previous = order.status
    order.history.append(
        OrderStatusHistory(
            order_id=order.id, from_status=previous, to_status=to, changed_by=changed_by, notes=notes
        )
    )
    order.status = to
    notifications.order_status_changed(session, order, previous, to, notes)
    now = pricing.utc_now()
    if to == OrderStatus.CANCELLED:
        order.cancelled_at = now
    elif to == OrderStatus.SHIPPED:
        order.shipped_at = now
    elif to == OrderStatus.DELIVERED:
        order.delivered_at = now
    elif to == OrderStatus.RETURNED:
        order.returned_at = now
    await session.flush()


async def next_order_number(session: AsyncSession) -> str:
    """RH-YYYYMMDD-NNNN with the IST date. One atomic statement, so numbers never repeat."""
    today: date = (pricing.utc_now() + IST).date()
    await session.execute(
        text(
            # last_value is a reserved word in MySQL 8, hence the backticks
            "INSERT INTO order_sequences (`day`, `last_value`) VALUES (:day, LAST_INSERT_ID(1)) "
            "ON DUPLICATE KEY UPDATE `last_value` = LAST_INSERT_ID(`last_value` + 1)"
        ),
        {"day": today},
    )
    number = (await session.execute(text("SELECT LAST_INSERT_ID()"))).scalar_one()
    return f"RH-{today:%Y%m%d}-{number:04d}"


async def find_by_key(session: AsyncSession, user: User, key: str) -> Order | None:
    return await session.scalar(select(Order).where(Order.user_id == user.id, Order.idempotency_key == key))


async def _address(session: AsyncSession, user: User, address_id: int) -> Address:
    address = await session.get(Address, address_id)
    if address is None or address.user_id != user.id or not address.is_active:
        raise CheckoutError(404, "Please choose one of your saved addresses.")
    return address


async def place_order(session: AsyncSession, user: User, req: CheckoutRequest) -> tuple[Order, bool]:
    """Returns (order, created). created is False when this key already made an order."""
    existing = await find_by_key(session, user, req.idempotency_key)
    if existing:
        return existing, False
    try:
        order = await _create_order(session, user, req)
        await session.commit()
    except IntegrityError:
        await session.rollback()  # a parallel request with the same key won the race
        existing = await find_by_key(session, user, req.idempotency_key)
        if existing is None:
            raise
        return existing, False
    except BaseException:
        await session.rollback()
        raise

    if order.status == OrderStatus.PENDING:  # UPI or card: take the payment now
        result = await payments.charge(req.payment_method, req.card_number)
        await settle_payment(session, order.id, result)
        await session.refresh(order)
    return order, True


async def _create_order(session: AsyncSession, user: User, req: CheckoutRequest) -> Order:
    shipping = await _address(session, user, req.shipping_address_id)
    billing = await _address(session, user, req.billing_address_id or req.shipping_address_id)

    cart = await carts.find_active(session, user_id=user.id)
    if cart is None or not cart.items:
        raise CheckoutError(409, "Your cart is empty.")
    if cart.coupon_id:  # lock first, so two orders cannot both take the last use
        await session.scalar(locked(select(Coupon).where(Coupon.id == cart.coupon_id)))
    quote, lines = await carts.quote_cart(session, cart, user)
    if lines.problems:
        raise CheckoutError(409, "Some items in your cart need attention.", problems=list(lines.problems.values()))
    if quote.coupon_error:
        raise CheckoutError(409, quote.coupon_error)
    if quote.total != req.expected_total:
        raise CheckoutError(
            409, "Prices in your cart have changed. Please check the new total.", total=str(quote.total)
        )

    wallet = None
    if req.payment_method == PaymentMethod.WALLET_MOCK:
        wallet = await session.scalar(locked(select(Wallet).where(Wallet.user_id == user.id)))
        balance = wallet.balance if wallet else Decimal("0.00")
        if balance < quote.total:
            raise CheckoutError(402, "Not enough money in your wallet.", balance=str(balance))

    order = Order(
        order_number=await next_order_number(session),
        user_id=user.id,
        shipping_address_id=shipping.id,
        billing_address_id=billing.id,
        status=OrderStatus.PENDING,
        subtotal=quote.subtotal,
        discount_amount=quote.discount,
        tax_amount=quote.tax,
        shipping_amount=quote.shipping,
        total_amount=quote.total,
        payment_method=req.payment_method,
        payment_status=PaymentStatus.PENDING,
        notes=req.notes,
        idempotency_key=req.idempotency_key,
        items=[],
        history=[],
    )
    session.add(order)
    await session.flush()  # a duplicate idempotency key fails here
    order.history.append(
        OrderStatusHistory(
            order_id=order.id, from_status=None, to_status=OrderStatus.PENDING, changed_by=user.id, notes="order placed"
        )
    )

    # Lock stock rows in id order, the same order every checkout uses: no deadlocks
    for line in sorted(quote.lines, key=lambda item: item.variant.id):
        try:
            await adjust_stock(
                session, line.variant.id, -line.quantity, ChangeType.SALE, ReferenceType.ORDER,
                reference_id=order.order_number, created_by=user.id,
            )
        except InsufficientStock as error:
            raise CheckoutError(
                409, f"Sorry, only {error.available} of {line.product.name} ({line.variant.name}) left.",
                variant_id=line.variant.id, available=error.available,
            ) from None
        order.items.append(  # appended (not just added) so order.items is complete in memory
            OrderItem(
                order_id=order.id,
                variant_id=line.variant.id,
                product_name_snapshot=line.product.name,
                variant_name_snapshot=line.variant.name,
                quantity=line.quantity,
                unit_price=line.unit_price,
                discount_per_unit=line.per_unit(line.discount),
                tax_per_unit=line.per_unit(line.tax),
                line_total=line.total,
            )
        )

    if quote.coupon and quote.discount > 0:
        session.add(CouponUsage(coupon_id=quote.coupon.id, user_id=user.id, order_id=order.id, discount_applied=quote.discount))
        quote.coupon.used_count += 1

    cart.status = CartStatus.CONVERTED
    await session.flush()

    if wallet is not None:
        wallet.balance -= quote.total
        order.payment_status = PaymentStatus.PAID
        await set_status(session, order, OrderStatus.CONFIRMED, notes="paid from wallet")
    elif req.payment_method == PaymentMethod.COD:
        await set_status(session, order, OrderStatus.CONFIRMED, notes="cash on delivery")
    return order


async def settle_payment(session: AsyncSession, order_id: int, result: payments.PaymentResult) -> None:
    order = await session.scalar(
        locked(select(Order).where(Order.id == order_id))
    )
    if order.status != OrderStatus.PENDING:
        if order.status == OrderStatus.CANCELLED and result.ok:
            order.payment_status = PaymentStatus.REFUNDED  # cancelled while paying: give it back
            await session.commit()
        return
    if result.ok:
        order.payment_status = PaymentStatus.PAID
        await set_status(session, order, OrderStatus.CONFIRMED, notes=result.message)
    else:
        order.payment_status = PaymentStatus.FAILED
        order.cancel_reason = "payment failed"
        await set_status(session, order, OrderStatus.CANCELLED, notes=result.message)
        await release(session, order, restore_cart=True)
    await session.commit()


async def release_coupon(session: AsyncSession, order: Order) -> CouponUsage | None:
    usage = await session.scalar(select(CouponUsage).where(CouponUsage.order_id == order.id))
    if usage:
        coupon = await session.scalar(locked(select(Coupon).where(Coupon.id == usage.coupon_id)))
        coupon.used_count -= 1  # the usage row stays as history; cancelled orders do not count
    return usage


async def return_stock(session: AsyncSession, order: Order) -> None:
    for item in sorted(order.items, key=lambda i: i.variant_id):
        await adjust_stock(
            session, item.variant_id, item.quantity, ChangeType.RESTOCK, ReferenceType.ORDER,
            reference_id=order.order_number, notes="order cancelled",
        )


async def release(session: AsyncSession, order: Order, *, restore_cart: bool) -> None:
    """Undo what placing the order took. Locks in checkout's order: coupon, then stock."""
    usage = await release_coupon(session, order)
    await return_stock(session, order)
    if restore_cart:
        user = await session.get(User, order.user_id)
        resolved = await carts.resolve(session, user, None, create=True)
        assert resolved.cart is not None  # create=True always gives a cart
        for item in order.items:
            with suppress(carts.CartError):  # product withdrawn meanwhile: nothing to put back
                await carts.add_quantity(session, resolved.cart, item.variant_id, item.quantity, cap=True)
        if usage and resolved.cart.coupon_id is None:
            resolved.cart.coupon_id = usage.coupon_id
