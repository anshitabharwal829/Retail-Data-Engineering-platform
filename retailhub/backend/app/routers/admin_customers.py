from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import require_roles
from app.models import (
    Address,
    Order,
    OrderStatus,
    OrderStatusHistory,
    Product,
    ProductVariant,
    Review,
    User,
    UserRole,
    Wallet,
    WishlistItem,
)
from app.schemas.admin import (
    ActivityItem,
    CustomerDetail,
    CustomerList,
    CustomerOrder,
    CustomerReview,
    CustomerRow,
    CustomerUpdate,
)
from app.services import sessions

router = APIRouter(prefix="/api/v1/admin/customers", tags=["admin: customers"])
Session = Annotated[AsyncSession, Depends(get_session)]
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
SPENT = case((Order.status.not_in((OrderStatus.CANCELLED, OrderStatus.REFUNDED)), Order.total_amount), else_=0)


def _stats():
    """Per user: orders placed, money spent on orders that were kept, last order time."""
    return (
        select(
            Order.user_id.label("user_id"),
            func.count().label("orders"),
            func.coalesce(func.sum(SPENT), 0).label("spent"),
            func.max(Order.created_at).label("last_order_at"),
        )
        .group_by(Order.user_id)
        .subquery()
    )


def _row(user: User, orders, spent, last) -> CustomerRow:
    return CustomerRow(
        id=user.id, email=user.email, first_name=user.first_name, last_name=user.last_name, phone=user.phone,
        is_active=user.is_active, created_at=user.created_at, last_login_at=user.last_login_at,
        orders=orders or 0, total_spent=spent or 0, last_order_at=last,
    )


@router.get("", response_model=CustomerList)
async def list_customers(
    session: Session,
    _: Admin,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: Literal["active", "inactive"] | None = None,
    sort: Literal["newest", "spent", "orders"] = "newest",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
):
    stats = _stats()
    filters = [User.role == UserRole.CUSTOMER]
    if q:
        like = f"%{q.strip()}%"
        filters.append(or_(User.email.like(like), User.first_name.like(like), User.last_name.like(like), User.phone.like(like)))
    if status:
        filters.append(User.is_active.is_(status == "active"))
    order = {
        "newest": (User.created_at.desc(), User.id.desc()),
        "spent": (func.coalesce(stats.c.spent, 0).desc(), User.id.desc()),
        "orders": (func.coalesce(stats.c.orders, 0).desc(), User.id.desc()),
    }[sort]
    total = await session.scalar(select(func.count()).select_from(User).where(*filters))
    rows = await session.execute(
        select(User, stats.c.orders, stats.c.spent, stats.c.last_order_at)
        .outerjoin(stats, stats.c.user_id == User.id)
        .where(*filters)
        .order_by(*order)
        .offset(offset)
        .limit(limit)
    )
    return CustomerList(items=[_row(*r) for r in rows], total=total or 0)


async def _detail(session: AsyncSession, user_id: int) -> CustomerDetail:
    stats = _stats()
    row = (
        await session.execute(
            select(User, stats.c.orders, stats.c.spent, stats.c.last_order_at)
            .outerjoin(stats, stats.c.user_id == User.id)
            .where(User.id == user_id, User.role == UserRole.CUSTOMER)
        )
    ).first()
    if row is None:
        raise HTTPException(404, "Customer not found")
    user = row[0]
    orders = list(await session.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(50)))
    reviews = list(
        await session.execute(
            select(Review, Product.name, Product.slug).join(Product, Product.id == Review.product_id)
            .where(Review.user_id == user.id).order_by(Review.created_at.desc())
        )
    )
    wallet = await session.scalar(select(Wallet.balance).where(Wallet.user_id == user.id))
    addresses = await session.scalar(select(func.count()).select_from(Address).where(Address.user_id == user.id, Address.is_active))

    # Activity: a merged timeline of what this customer did (and what happened to their orders)
    activity = [ActivityItem(at=user.created_at, kind="registered", text="Created an account")]
    if user.last_login_at:
        activity.append(ActivityItem(at=user.last_login_at, kind="login", text="Last logged in"))
    numbers = {o.id: o.order_number for o in orders}
    for change in await session.scalars(
        select(OrderStatusHistory).where(OrderStatusHistory.order_id.in_(numbers)).order_by(OrderStatusHistory.id.desc()).limit(40)
    ):
        number = numbers[change.order_id]
        text = f"Placed order {number}" if change.from_status is None else f"Order {number}: {change.to_status.replace('_', ' ')}"
        activity.append(ActivityItem(at=change.created_at, kind="order" if change.from_status is None else "status",
                                     text=text, link=f"/admin/orders/{number}"))
    for review, name, slug in reviews[:20]:
        activity.append(
            ActivityItem(at=review.created_at, kind="review", text=f"Reviewed {name} ({review.rating}★)", link=f"/product/{slug}")
        )
    for item, name in await session.execute(
        select(WishlistItem, Product.name)
        .join(ProductVariant, ProductVariant.id == WishlistItem.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(WishlistItem.user_id == user.id).order_by(WishlistItem.id.desc()).limit(20)
    ):
        activity.append(ActivityItem(at=item.created_at, kind="wishlist", text=f"Saved {name} to wishlist"))
    activity.sort(key=lambda a: a.at, reverse=True)

    return CustomerDetail(
        **_row(*row).model_dump(),
        is_verified=user.is_verified,
        wallet_balance=wallet or 0,
        addresses=addresses or 0,
        orders_list=[
            CustomerOrder(order_number=o.order_number, status=o.status.value, payment_method=o.payment_method.value,
                          total_amount=o.total_amount, created_at=o.created_at)
            for o in orders
        ],
        reviews=[
            CustomerReview(id=r.id, product_name=name, product_slug=slug, rating=r.rating, title=r.title,
                           body=r.body, is_visible=r.is_visible, created_at=r.created_at)
            for r, name, slug in reviews
        ],
        activity=activity[:50],
    )


@router.get("/{user_id}", response_model=CustomerDetail)
async def get_customer(user_id: int, session: Session, _: Admin):
    return await _detail(session, user_id)


@router.patch("/{user_id}", response_model=CustomerDetail)
async def update_customer(user_id: int, body: CustomerUpdate, session: Session, _: Admin):
    """Deactivating blocks every request at once (get_current_user checks is_active)
    and ends all sessions. The account and its history stay."""
    user = await session.get(User, user_id)
    if user is None or user.role != UserRole.CUSTOMER:
        raise HTTPException(404, "Customer not found")
    user.is_active = body.is_active
    await session.commit()
    if not body.is_active:
        await sessions.revoke_all(user.id)
    return await _detail(session, user_id)
