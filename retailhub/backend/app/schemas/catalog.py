from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel

StockStatus = Literal["in_stock", "low_stock", "out_of_stock"]


class CategoryRef(BaseModel):
    name: str
    slug: str


class CategoryNode(CategoryRef):
    id: int
    description: str | None
    image_url: str | None
    children: list["CategoryNode"] = []


class ProductSummary(BaseModel):
    id: int
    slug: str
    name: str
    brand: str | None
    category: CategoryRef
    price: Decimal
    regular_price: Decimal
    discount_percent: int
    image_url: str | None
    in_stock: bool
    is_featured: bool
    rating_average: Decimal | None = None
    rating_count: int = 0


class FacetValue(BaseModel):
    value: str
    count: int


class ProductPage(BaseModel):
    items: list[ProductSummary]
    next_cursor: str | None
    brands: list[FacetValue]


class Image(BaseModel):
    url: str
    alt_text: str | None


class Variant(BaseModel):
    id: int
    sku: str
    name: str
    attributes: dict[str, Any]
    price: Decimal
    regular_price: Decimal
    stock_status: StockStatus
    stock_left: int | None  # only shown when stock is low


class ProductDetail(ProductSummary):
    sku: str
    description: str | None
    short_description: str | None
    tags: list[str]
    weight_grams: int | None
    sale_ends_at: str | None
    images: list[Image]
    variants: list[Variant]
    breadcrumbs: list[CategoryRef]


class SearchResults(BaseModel):
    query: str
    search_id: int | None = None  # the search_logs row; send it back with a result click
    items: list[ProductSummary]
    total: int
    brands: list[FacetValue]
    categories: list[FacetValue]
