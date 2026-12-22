from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import require_roles
from app.models import Order, OrderStatus, PaymentMethod, User, UserRole
from app.routers.orders import order_out
from app.schemas.order import (
    AdminOrderList,
    AdminOrderOut,
    AdminOrderRow,
    BulkResult,
    BulkResults,
    BulkStatusUpdate,
    Customer,
    StatusUpdate,
)
from app.services import order_flow
from app.services.order_flow import OrderFlowError

router = APIRouter(prefix="/api/v1/admin/orders", tags=["admin: orders"])
Session = Annotated[AsyncSession, Depends(get_session)]
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
IST = timedelta(hours=5, minutes=30)


def ist_day_start_utc(day: date) -> datetime:
    """Midnight IST on that day, as naive UTC (how the database stores times)."""
    return datetime(day.year, day.month, day.day) - IST


@router.get("", response_model=AdminOrderList)
async def list_orders(
    session: Session,
    _: Admin,
    status: Annotated[list[OrderStatus], Query()] = [],  # noqa: B006
    payment_method: Annotated[list[PaymentMethod], Query()] = [],  # noqa: B006
    date_from: date | None = None,
    date_to: date | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """date_from and date_to are IST calendar days, both included."""
    filters = []
    if payment_method:
        filters.append(Order.payment_method.in_(payment_method))
    if date_from:
        filters.append(Order.created_at >= ist_day_start_utc(date_from))
    if date_to:
        filters.append(Order.created_at < ist_day_start_utc(date_to + timedelta(days=1)))
    if q and q.strip():
        term = q.strip()
        filters.append(
            or_(
                Order.order_number.contains(term, autoescape=True),
                User.email.contains(term.lower(), autoescape=True),
            )
        )
    base = select(Order).join(User, User.id == Order.user_id).where(*filters)

    # Counts per status ignore the status filter, so the tabs always show all numbers
    count_rows = await session.execute(
        select(Order.status, func.count()).join(User, User.id == Order.user_id).where(*filters).group_by(Order.status)
    )
    status_counts = {s.value: n for s, n in count_rows}

    if status:
        base = base.where(Order.status.in_(status))
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = await session.execute(
        base.add_columns(User.email, User.first_name, User.last_name)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return AdminOrderList(
        total=total,
        status_counts=status_counts,
        items=[
            AdminOrderRow(
                order_number=o.order_number,
                customer_email=email,
                customer_name=f"{first} {last}",
                status=o.status,
                payment_method=o.payment_method,
                payment_status=o.payment_status,
                total_amount=o.total_amount,
                item_count=sum(i.quantity for i in o.items),
                created_at=o.created_at,
            )
            for o, email, first, last in rows
        ],
    )


async def admin_order_out(session: AsyncSession, order: Order) -> AdminOrderOut:
    customer = await session.get(User, order.user_id)
    return AdminOrderOut(
        **(await order_out(session, order)).model_dump(),
        customer=Customer(id=customer.id, email=customer.email, name=f"{customer.first_name} {customer.last_name}"),
        allowed_next=order_flow.allowed_for_admin(order),
    )


@router.get("/{order_number}", response_model=AdminOrderOut)
async def get_order(order_number: str, session: Session, _: Admin):
    order = await session.scalar(select(Order).where(Order.order_number == order_number))
    if order is None:
        raise HTTPException(404, "Order not found")
    return await admin_order_out(session, order)


@router.patch("/{order_number}/status", response_model=AdminOrderOut)
async def update_status(order_number: str, body: StatusUpdate, session: Session, admin: Admin):
    order = await order_flow.change_status(session, order_number, body.status, admin, body.notes)
    await session.commit()
    await session.refresh(order)
    return await admin_order_out(session, order)


@router.post("/bulk-status", response_model=BulkResults)
async def bulk_update(body: BulkStatusUpdate, session: Session, admin: Admin):
    """Each order is its own transaction: one bad order does not block the rest."""
    results = []
    for number in dict.fromkeys(body.order_numbers):  # drop repeats, keep order
        try:
            await order_flow.change_status(session, number, body.status, admin, body.notes)
            await session.commit()
            results.append(BulkResult(order_number=number, ok=True))
        except OrderFlowError as error:
            await session.rollback()
            results.append(BulkResult(order_number=number, ok=False, error=error.message))
    return BulkResults(results=results)
