from collections.abc import Set
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from app.database import get_session
from app.dependencies import get_current_user, get_optional_user
from app.models import Product, ProductImage, Review, User
from app.schemas.engagement import (
    MyReviewOut,
    RatingSummary,
    ReviewIn,
    ReviewOut,
    ReviewPage,
    ReviewSortParam,
    ReviewUpdate,
    ReviewViewer,
)
from app.services import reviews, search

router = APIRouter(prefix="/api/v1", tags=["reviews"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]


def review_out(review: Review, author: User, viewer: User | None = None, voted: Set[int] = frozenset()) -> ReviewOut:
    return ReviewOut(
        id=review.id,
        rating=review.rating,
        title=review.title,
        body=review.body,
        author=reviews.author_name(author),
        is_verified_purchase=review.is_verified_purchase,
        helpful_count=review.helpful_count,
        voted_helpful=review.id in voted,
        is_mine=viewer is not None and viewer.id == review.user_id,
        created_at=review.created_at,
        updated_at=review.updated_at,
    )


async def _product(session: AsyncSession, slug: str) -> Product:
    product = await session.scalar(
        select(Product)
        .options(raiseload(Product.images), raiseload(Product.variants))
        .where(Product.slug == slug, Product.is_active)
    )
    if product is None:
        raise HTTPException(404, "Product not found")
    return product


async def _sync_search(session: AsyncSession, product_id: int) -> None:
    rating = await session.scalar(select(Product.rating_average).where(Product.id == product_id))
    await search.update_rating(product_id, float(rating or 0))


@router.get("/products/{slug}/reviews", response_model=ReviewPage)
async def product_reviews(
    slug: str,
    session: Session,
    user: OptionalUser,
    sort: ReviewSortParam = "recent",
    rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
):
    product = await _product(session, slug)
    rows, total = await reviews.page(session, product.id, sort=sort, rating=rating, offset=offset, limit=limit)
    voted = await reviews.voted(session, user.id, [r.id for r, _ in rows]) if user else set()

    viewer = None
    if user:
        mine = await session.scalar(select(Review).where(Review.user_id == user.id, Review.product_id == product.id))
        if mine:
            viewer = ReviewViewer(can_review=False, reason="You have reviewed this product.", my_review=review_out(mine, user, user))
        elif await reviews.delivered_line(session, user.id, product.id):
            viewer = ReviewViewer(can_review=True, reason=None, my_review=None)
        else:
            viewer = ReviewViewer(
                can_review=False, reason="Only customers who received this product can review it.", my_review=None
            )

    return ReviewPage(
        summary=RatingSummary(
            average=product.rating_average,
            count=product.rating_count,
            distribution=await reviews.distribution(session, product.id),
        ),
        items=[review_out(r, u, user, voted) for r, u in rows],
        total=total,
        viewer=viewer,
    )


@router.post("/me/reviews", response_model=ReviewOut, status_code=201)
async def write_review(body: ReviewIn, session: Session, user: CurrentUser):
    product = await _product(session, body.product_slug)
    review = await reviews.create(session, user, product, body.rating, body.title, body.body)
    await session.commit()
    await session.refresh(review)
    await _sync_search(session, product.id)
    return review_out(review, user, user)


@router.patch("/me/reviews/{review_id}", response_model=ReviewOut)
async def edit_review(review_id: int, body: ReviewUpdate, session: Session, user: CurrentUser):
    changes = body.model_dump(exclude_unset=True)
    if changes.get("rating") is None:
        changes.pop("rating", None)
    if "body" in changes and changes["body"] is None:
        changes.pop("body")
    review = await reviews.edit(session, user, review_id, changes)
    await session.commit()
    await session.refresh(review)
    await _sync_search(session, review.product_id)
    return review_out(review, user, user)


@router.get("/me/reviews", response_model=list[MyReviewOut])
async def my_reviews(session: Session, user: CurrentUser):
    rows = (
        await session.execute(
            select(Review, Product)
            .join(Product, Product.id == Review.product_id)
            .options(raiseload(Product.images), raiseload(Product.variants))
            .where(Review.user_id == user.id)
            .order_by(Review.created_at.desc())
        )
    ).all()
    images: dict[int, str] = {}
    if rows:
        for product_id, url in await session.execute(
            select(ProductImage.product_id, ProductImage.image_url)
            .where(ProductImage.product_id.in_({p.id for _, p in rows}))
            .order_by(ProductImage.is_primary.desc(), ProductImage.display_order)
        ):
            images.setdefault(product_id, url)
    return [
        MyReviewOut(
            **review_out(r, user, user).model_dump(),
            product_slug=p.slug,
            product_name=p.name,
            image_url=images.get(p.id),
        )
        for r, p in rows
    ]


@router.post("/reviews/{review_id}/helpful", response_model=ReviewOut)
async def helpful(review_id: int, session: Session, user: CurrentUser):
    review = await reviews.vote_helpful(session, user, review_id)
    await session.commit()
    author = await session.get(User, review.user_id)
    assert author is not None  # reviews.user_id is a non-null foreign key
    return review_out(review, author, user, {review.id})
