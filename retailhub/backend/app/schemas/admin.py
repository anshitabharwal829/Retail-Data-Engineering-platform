from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models import DiscountType
from app.schemas.common import UTCDateTime

MoneyIn = Field(gt=0, max_digits=10, decimal_places=2)


def naive_utc(value: datetime | None) -> datetime | None:
    """The database stores naive UTC: convert times that arrive with an offset."""
    if value is not None and value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


# ---------- products ----------


class VariantIn(BaseModel):
    sku: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    name: str = Field(min_length=1, max_length=120)
    attributes: dict[str, str] = {}
    price_override: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    low_stock_threshold: int = Field(default=10, ge=0, le=100_000)
    initial_stock: int = Field(default=0, ge=0, le=100_000)


class VariantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    attributes: dict[str, str] | None = None
    price_override: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    clear_price_override: bool = False
    low_stock_threshold: int | None = Field(default=None, ge=0, le=100_000)
    is_active: bool | None = None


class StockChange(BaseModel):
    change: int = Field(ge=-100_000, le=100_000)
    change_type: Literal["restock", "adjustment"] = "adjustment"
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("change")
    @classmethod
    def not_zero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Change the stock by at least 1.")
        return value


class ProductFields(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    category_id: int
    brand: str | None = Field(default=None, max_length=100)
    short_description: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=10_000)
    base_price: Decimal = MoneyIn
    sale_price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    sale_start: datetime | None = None  # UTC
    sale_end: datetime | None = None
    weight_grams: int | None = Field(default=None, ge=0, le=1_000_000)
    tags: list[str] = Field(default=[], max_length=20)
    is_featured: bool = False
    is_active: bool = True

    _utc = field_validator("sale_start", "sale_end")(naive_utc)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, tags: list[str]) -> list[str]:
        """Lower case, trimmed, no blanks or repeats (the same as the seed data)."""
        out: list[str] = []
        for tag in (t.strip().lower()[:40] for t in tags):
            if tag and tag not in out:
                out.append(tag)
        return out

    @model_validator(mode="after")
    def sale_makes_sense(self):
        if self.sale_price is not None and self.sale_price >= self.base_price:
            raise ValueError("The sale price must be lower than the base price.")
        if self.sale_start and self.sale_end and self.sale_end <= self.sale_start:
            raise ValueError("The sale must end after it starts.")
        return self


class ProductIn(ProductFields):
    sku: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    variants: list[VariantIn] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def unique_variant_skus(self):
        skus = [v.sku for v in self.variants]
        if len(set(skus)) != len(skus):
            raise ValueError("Each variant needs its own SKU.")
        return self


class ProductUpdate(ProductFields):
    """The whole editable product: the edit form sends every field."""


class ImageIn(BaseModel):
    url: str = Field(max_length=500, pattern=r"^(https://|/)")
    alt_text: str | None = Field(default=None, max_length=255)


class AdminVariantOut(BaseModel):
    id: int
    sku: str
    name: str
    attributes: dict[str, Any]
    price_override: Decimal | None
    price: Decimal
    stock: int
    low_stock_threshold: int
    is_active: bool


class AdminImageOut(BaseModel):
    id: int
    url: str
    alt_text: str | None
    is_primary: bool


class AdminProductOut(BaseModel):
    id: int
    sku: str
    slug: str
    name: str
    category_id: int
    category_name: str
    brand: str | None
    short_description: str | None
    description: str | None
    base_price: Decimal
    sale_price: Decimal | None
    sale_start: UTCDateTime | None
    sale_end: UTCDateTime | None
    weight_grams: int | None
    tags: list[str]
    is_featured: bool
    is_active: bool
    rating_average: Decimal | None
    rating_count: int
    current_price: Decimal
    images: list[AdminImageOut]
    variants: list[AdminVariantOut]
    created_at: UTCDateTime
    updated_at: UTCDateTime


class AdminProductRow(BaseModel):
    id: int
    sku: str
    slug: str
    name: str
    brand: str | None
    category_name: str
    image_url: str | None
    current_price: Decimal
    base_price: Decimal
    total_stock: int
    variant_count: int
    low_stock_variants: int
    is_active: bool
    is_featured: bool
    updated_at: UTCDateTime


class AdminProductList(BaseModel):
    items: list[AdminProductRow]
    total: int


class ImportReport(BaseModel):
    dry_run: bool
    products_created: int
    products_updated: int
    variants_created: int
    variants_updated: int
    errors: list[str]


class InventoryLogOut(BaseModel):
    id: int
    variant_sku: str
    change_type: str
    quantity_change: int
    previous_quantity: int
    new_quantity: int
    reference_type: str
    reference_id: str | None
    notes: str | None
    created_at: UTCDateTime


# ---------- customers ----------


class CustomerRow(BaseModel):
    id: int
    email: str
    first_name: str
    last_name: str
    phone: str | None
    is_active: bool
    created_at: UTCDateTime
    last_login_at: UTCDateTime | None
    orders: int
    total_spent: Decimal
    last_order_at: UTCDateTime | None


class CustomerList(BaseModel):
    items: list[CustomerRow]
    total: int


class CustomerOrder(BaseModel):
    order_number: str
    status: str
    payment_method: str
    total_amount: Decimal
    created_at: UTCDateTime


class CustomerReview(BaseModel):
    id: int
    product_name: str
    product_slug: str
    rating: int
    title: str | None
    body: str
    is_visible: bool
    created_at: UTCDateTime


class ActivityItem(BaseModel):
    at: UTCDateTime
    kind: Literal["registered", "login", "order", "status", "review", "wishlist"]
    text: str
    link: str | None = None


class CustomerDetail(CustomerRow):
    is_verified: bool
    wallet_balance: Decimal
    addresses: int
    orders_list: list[CustomerOrder]
    reviews: list[CustomerReview]
    activity: list[ActivityItem]


class CustomerUpdate(BaseModel):
    is_active: bool


# ---------- coupons ----------


class CouponFields(BaseModel):
    description: str | None = Field(default=None, max_length=255)
    discount_type: DiscountType
    discount_value: Decimal = MoneyIn
    min_order_amount: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    max_discount_amount: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    usage_limit: int | None = Field(default=None, ge=1)
    per_user_limit: int | None = Field(default=None, ge=1)
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    is_active: bool = True
    applicable_categories: list[int] | None = None
    applicable_products: list[int] | None = None

    _utc = field_validator("valid_from", "valid_until")(naive_utc)

    @model_validator(mode="after")
    def sensible(self):
        if self.discount_type == DiscountType.PERCENTAGE and self.discount_value > 100:
            raise ValueError("A percentage discount cannot be more than 100.")
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("The coupon must end after it starts.")
        return self


class CouponIn(CouponFields):
    code: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")


class CouponOut(CouponFields):
    id: int
    code: str
    used_count: int
    orders: int  # orders that kept the coupon (not cancelled or refunded)
    discount_given: Decimal
    revenue: Decimal
    status: Literal["active", "scheduled", "expired", "used_up", "inactive"]
    valid_from: UTCDateTime | None = None
    valid_until: UTCDateTime | None = None
    created_at: UTCDateTime


# ---------- dashboard & analytics ----------


class DayTotals(BaseModel):
    orders: int
    revenue: Decimal
    new_customers: int
    carts_started: int
    cart_conversion: float | None


class DayRevenue(BaseModel):
    date: date
    orders: int
    revenue: Decimal


class TopProduct(BaseModel):
    product_id: int
    name: str
    slug: str
    units: int
    revenue: Decimal


class StatusCount(BaseModel):
    status: str
    count: int


class LowStock(BaseModel):
    variant_id: int
    sku: str
    product_id: int
    product_name: str
    product_slug: str
    variant_name: str
    stock: int
    threshold: int


class RecentOrder(BaseModel):
    order_number: str
    customer_name: str
    status: str
    payment_status: str
    total_amount: Decimal
    created_at: UTCDateTime


class Dashboard(BaseModel):
    today: DayTotals
    yesterday: DayTotals
    date_from: date
    date_to: date
    revenue_by_day: list[DayRevenue]
    top_products: list[TopProduct]
    status_counts: list[StatusCount]
    low_stock: list[LowStock]
    recent_orders: list[RecentOrder]


class CategorySales(BaseModel):
    category: str
    slug: str
    units: int
    revenue: Decimal


class MethodSales(BaseModel):
    method: str
    orders: int
    revenue: Decimal


class Cohort(BaseModel):
    month: str
    customers: int
    ordered: int
    share_ordered: float


class CartOutcomes(BaseModel):
    active: int
    converted: int
    abandoned: int
    merged: int
    recovered: int  # abandoned, came back, then ordered
    abandonment_rate: float | None


class CouponSales(BaseModel):
    code: str
    orders: int
    discount_given: Decimal
    revenue: Decimal


class TopQuery(BaseModel):
    query: str
    searches: int
    avg_results: float
    clicks: int
    click_through_rate: float | None


class ZeroResultQuery(BaseModel):
    query: str
    searches: int
    last_searched: UTCDateTime


class SearchAnalytics(BaseModel):
    searches: int
    sessions: int
    zero_results: int
    zero_result_rate: float | None
    click_through_rate: float | None
    purchased: int
    search_to_purchase_rate: float | None
    top_queries: list[TopQuery]
    zero_result_queries: list[ZeroResultQuery]


class Analytics(BaseModel):
    date_from: date
    date_to: date
    totals: DayRevenue  # summed over the range; date = date_to
    sales_by_day: list[DayRevenue]
    sales_by_category: list[CategorySales]
    sales_by_payment_method: list[MethodSales]
    top_products: list[TopProduct]
    customer_cohorts: list[Cohort]
    cart_outcomes: CartOutcomes
    coupons: list[CouponSales]
    search: SearchAnalytics


class ExportTable(BaseModel):
    name: str
    columns: list[str]
    date_fields: list[str]
