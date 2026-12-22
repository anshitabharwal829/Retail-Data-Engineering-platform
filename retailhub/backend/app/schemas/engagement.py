from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models import NotificationType
from app.schemas.catalog import StockStatus
from app.schemas.common import UTCDateTime


def _clean(value: str | None) -> str | None:
    """Trim; an empty title means no title."""
    if value is None:
        return None
    return value.strip() or None


# ---------- reviews ----------


class ReviewIn(BaseModel):
    product_slug: str = Field(max_length=280)
    rating: int = Field(ge=1, le=5)
    title: str | None = Field(default=None, max_length=120)
    body: str = Field(min_length=10, max_length=2000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        return _clean(value)

    @field_validator("body")
    @classmethod
    def body_has_words(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 10:
            raise ValueError("Write at least 10 characters.")
        return value


class ReviewUpdate(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5)
    title: str | None = Field(default=None, max_length=120)
    body: str | None = Field(default=None, min_length=10, max_length=2000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        return _clean(value)

    @field_validator("body")
    @classmethod
    def clean_body(cls, value: str | None) -> str | None:
        if value is not None and len(value.strip()) < 10:
            raise ValueError("Write at least 10 characters.")
        return value.strip() if value else value


class ReviewOut(BaseModel):
    id: int
    rating: int
    title: str | None
    body: str
    author: str
    is_verified_purchase: bool
    helpful_count: int
    voted_helpful: bool = False
    is_mine: bool = False
    created_at: UTCDateTime
    updated_at: UTCDateTime


class RatingSummary(BaseModel):
    average: Decimal | None
    count: int
    distribution: dict[int, int]  # stars -> number of reviews, 5 down to 1


class ReviewViewer(BaseModel):
    can_review: bool
    reason: str | None  # why not, in words the shopper understands
    my_review: ReviewOut | None


class ReviewPage(BaseModel):
    summary: RatingSummary
    items: list[ReviewOut]
    total: int  # matching the rating filter
    viewer: ReviewViewer | None  # only when logged in


class MyReviewOut(ReviewOut):
    product_slug: str
    product_name: str
    image_url: str | None


# ---------- wishlist ----------


class WishlistAdd(BaseModel):
    variant_id: int


class WishlistItemOut(BaseModel):
    id: int
    variant_id: int
    product_slug: str
    product_name: str
    brand: str | None
    variant_name: str
    image_url: str | None
    price: Decimal
    regular_price: Decimal
    discount_percent: int
    stock_status: StockStatus
    added_at: UTCDateTime


# ---------- notifications ----------


class NotificationOut(BaseModel):
    id: int
    type: NotificationType
    title: str
    message: str
    is_read: bool
    link: str | None
    created_at: UTCDateTime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    unread_count: int
    next_cursor: int | None


class UnreadCount(BaseModel):
    unread_count: int


ReviewSortParam = Literal["recent", "helpful", "highest", "lowest"]
