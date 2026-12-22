"""Product reviews. Only customers who received a product can review it."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import locked
from app.models import (
    Order,
    OrderItem,
    OrderStatus,
    Product,
    ProductVariant,
    Review,
    ReviewHelpfulVote,
    User,
)

# Statuses that mean the goods reached the customer at some point
RECEIVED = (OrderStatus.DELIVERED, OrderStatus.REFUND_REQUESTED, OrderStatus.RETURNED, OrderStatus.REFUNDED)
ReviewSort = Literal["recent", "helpful", "highest", "lowest"]


class ReviewError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


async def delivered_line(session: AsyncSession, user_id: int, product_id: int) -> OrderItem | None:
    """The most recent order line that delivered this product to this user."""
    return await session.scalar(
        select(OrderItem)
        .join(Order, Order.id == OrderItem.order_id)
        .join(ProductVariant, ProductVariant.id == OrderItem.variant_id)
        .where(Order.user_id == user_id, Order.status.in_(RECEIVED), ProductVariant.product_id == product_id)
        .order_by(Order.delivered_at.desc(), OrderItem.id.desc())
        .limit(1)
    )


async def refresh_rating(session: AsyncSession, product_id: int) -> None:
    """Recount the product's stored rating from its visible reviews (caller commits)."""
    await session.flush()
    count, average = (
        await session.execute(
            select(func.count(), func.avg(Review.rating)).where(
                Review.product_id == product_id, Review.is_visible
            )
        )
    ).one()
    rounded = Decimal(average).quantize(Decimal("0.01"), ROUND_HALF_UP) if count else None
    await session.execute(
        update(Product).where(Product.id == product_id).values(rating_count=count, rating_average=rounded)
    )


async def create(
    session: AsyncSession, user: User, product: Product, rating: int, title: str | None, body: str
) -> Review:
    line = await delivered_line(session, user.id, product.id)
    if line is None:
        raise ReviewError(403, "Only customers who received this product can review it.")
    review = Review(
        user_id=user.id,
        product_id=product.id,
        order_item_id=line.id,
        rating=rating,
        title=title,
        body=body,
        is_verified_purchase=True,
    )
    session.add(review)
    try:
        await session.flush()
    except IntegrityError as error:
        raise ReviewError(409, "You have already reviewed this product. You can edit your review.") from error
    await refresh_rating(session, product.id)
    return review


async def edit(session: AsyncSession, user: User, review_id: int, changes: dict) -> Review:
    review = await session.scalar(locked(select(Review).where(Review.id == review_id)))
    if review is None or review.user_id != user.id:
        raise ReviewError(404, "Review not found")
    for field, value in changes.items():
        setattr(review, field, value)
    await refresh_rating(session, review.product_id)
    return review


async def vote_helpful(session: AsyncSession, user: User, review_id: int) -> Review:
    review = await session.scalar(select(Review).where(Review.id == review_id, Review.is_visible))
    if review is None:
        raise ReviewError(404, "Review not found")
    if review.user_id == user.id:
        raise ReviewError(403, "You cannot vote for your own review.")
    try:
        async with session.begin_nested():  # a second vote fails only this savepoint
            session.add(ReviewHelpfulVote(review_id=review_id, user_id=user.id))
    except IntegrityError:
        return review  # already counted: voting twice changes nothing
    await session.execute(
        update(Review).where(Review.id == review_id).values(helpful_count=Review.helpful_count + 1)
    )
    await session.refresh(review)
    return review


async def distribution(session: AsyncSession, product_id: int) -> dict[int, int]:
    rows = await session.execute(
        select(Review.rating, func.count())
        .where(Review.product_id == product_id, Review.is_visible)
        .group_by(Review.rating)
    )
    counts = {star: 0 for star in range(5, 0, -1)}
    counts.update({rating: n for rating, n in rows})
    return counts


async def page(
    session: AsyncSession, product_id: int, *, sort: ReviewSort, rating: int | None, offset: int, limit: int
) -> tuple[list[tuple[Review, User]], int]:
    filters = [Review.product_id == product_id, Review.is_visible]
    if rating:
        filters.append(Review.rating == rating)
    order = {
        "recent": (Review.created_at.desc(), Review.id.desc()),
        "helpful": (Review.helpful_count.desc(), Review.created_at.desc(), Review.id.desc()),
        "highest": (Review.rating.desc(), Review.created_at.desc(), Review.id.desc()),
        "lowest": (Review.rating.asc(), Review.created_at.desc(), Review.id.desc()),
    }[sort]
    total = await session.scalar(select(func.count()).select_from(Review).where(*filters))
    rows = await session.execute(
        select(Review, User).join(User, User.id == Review.user_id).where(*filters).order_by(*order).offset(offset).limit(limit)
    )
    return [(r, u) for r, u in rows], total or 0


async def voted(session: AsyncSession, user_id: int, review_ids: list[int]) -> set[int]:
    if not review_ids:
        return set()
    return set(
        await session.scalars(
            select(ReviewHelpfulVote.review_id).where(
                ReviewHelpfulVote.user_id == user_id, ReviewHelpfulVote.review_id.in_(review_ids)
            )
        )
    )


def author_name(user: User) -> str:
    """First name and initial only: "Charu C."."""
    return f"{user.first_name} {user.last_name[:1]}.".strip() if user.last_name else user.first_name
