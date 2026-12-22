"""What shoppers do after (or instead of) buying: reviews, wishlists, notifications."""

import enum
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Computed,
    Enum,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, enum_values


class Review(TimestampMixin, Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("user_id", "product_id", name="uq_reviews_user_product"),  # one per product
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating_1_to_5"),
        CheckConstraint("helpful_count >= 0", name="ck_reviews_helpful_not_negative"),
        Index("ix_reviews_product_visible_created", "product_id", "is_visible", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    # The delivered order line that proves the purchase (NULL for unverified reviews)
    order_item_id: Mapped[int | None] = mapped_column(ForeignKey("order_items.id"), index=True)
    rating: Mapped[int] = mapped_column(SmallInteger)
    title: Mapped[str | None] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    is_verified_purchase: Mapped[bool] = mapped_column(server_default=false())
    helpful_count: Mapped[int] = mapped_column(server_default=text("0"))
    is_flagged: Mapped[bool] = mapped_column(server_default=false())
    # Hidden instead of deleted, so moderation keeps a record
    is_visible: Mapped[bool] = mapped_column(server_default=true())


class ReviewHelpfulVote(Base):
    """Append-only: who found which review helpful. One vote per person per review."""

    __tablename__ = "review_helpful_votes"
    __table_args__ = (UniqueConstraint("review_id", "user_id", name="uq_review_helpful_votes_review_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=6), server_default=text("CURRENT_TIMESTAMP(6)"), index=True
    )


class WishlistItem(TimestampMixin, Base):
    __tablename__ = "wishlists"
    __table_args__ = (
        # Same trick as carts: active_key is 1 while the row is on the list and NULL once
        # removed, so a variant is on a list at most once but its history is kept.
        UniqueConstraint("user_id", "variant_id", "active_key", name="uq_wishlists_one_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variants.id"), index=True)
    removed_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    # Why it left the list: removed, moved_to_cart
    removed_reason: Mapped[str | None] = mapped_column(String(30))
    active_key: Mapped[int | None] = mapped_column(
        Computed("(case when `removed_at` is null then 1 end)", persisted=True)
    )


class NotificationType(enum.StrEnum):
    ORDER_UPDATE = "order_update"
    PROMOTION = "promotion"
    PRICE_DROP = "price_drop"
    BACK_IN_STOCK = "back_in_stock"
    SYSTEM = "system"


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "is_read", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    type: Mapped[NotificationType] = mapped_column(Enum(NotificationType, values_callable=enum_values))
    title: Mapped[str] = mapped_column(String(150))
    message: Mapped[str] = mapped_column(String(500))
    is_read: Mapped[bool] = mapped_column(server_default=false())
    read_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    # What it is about: ("order", "RH-20261222-0001") or ("product", "<slug>")
    reference_type: Mapped[str | None] = mapped_column(String(30))
    reference_id: Mapped[str | None] = mapped_column(String(64))
