"""Clickstream (page views, searches) and shop-wide settings.

page_views and search_logs are event tables: one row per thing that happened. They
carry updated_at as well, because two facts arrive later: how long a page stayed
open (duration_seconds) and which result was clicked (clicked_product_id).
"""

import enum

from sqlalchemy import JSON, Enum, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, enum_values


class PageType(enum.StrEnum):
    HOME = "home"
    CATEGORY = "category"
    PRODUCT = "product"
    CART = "cart"
    CHECKOUT = "checkout"
    SEARCH = "search"
    OTHER = "other"


class DeviceType(enum.StrEnum):
    DESKTOP = "desktop"
    MOBILE = "mobile"
    TABLET = "tablet"


class PageView(TimestampMixin, Base):
    __tablename__ = "page_views"
    __table_args__ = (
        Index("ix_page_views_session_created", "session_id", "created_at"),  # sessionization
        Index("ix_page_views_type_identifier", "page_type", "page_identifier"),
        Index("ix_page_views_created_at", "created_at"),  # date-range reports
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    session_id: Mapped[str] = mapped_column(String(64))
    page_type: Mapped[PageType] = mapped_column(Enum(PageType, values_callable=enum_values))
    page_identifier: Mapped[str | None] = mapped_column(String(280))  # product or category slug, search text
    referrer_url: Mapped[str | None] = mapped_column(String(500))
    utm_source: Mapped[str | None] = mapped_column(String(100))
    utm_medium: Mapped[str | None] = mapped_column(String(100))
    utm_campaign: Mapped[str | None] = mapped_column(String(100))
    device_type: Mapped[DeviceType] = mapped_column(Enum(DeviceType, values_callable=enum_values))
    browser: Mapped[str | None] = mapped_column(String(50))
    duration_seconds: Mapped[int | None]  # NULL until the visitor leaves the page


class SearchLog(TimestampMixin, Base):
    __tablename__ = "search_logs"
    __table_args__ = (
        Index("ix_search_logs_session_created", "session_id", "created_at"),
        Index("ix_search_logs_created_at", "created_at"),  # date-range reports
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    session_id: Mapped[str] = mapped_column(String(64))
    query_text: Mapped[str] = mapped_column(String(200))  # as typed, not cleaned
    filters_applied: Mapped[dict | None] = mapped_column(JSON)
    results_count: Mapped[int]
    clicked_product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), index=True)


class SiteSetting(TimestampMixin, Base):
    __tablename__ = "site_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True)
    value: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(String(500))
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
