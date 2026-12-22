"""Read-only catalog queries used by the storefront."""

import base64
import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import SQLColumnExpression, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from app.models import Category, Product, ProductImage, ProductVariant
from app.schemas.catalog import (
    CategoryNode,
    CategoryRef,
    FacetValue,
    Image,
    ProductDetail,
    ProductPage,
    ProductSummary,
    Variant,
)
from app.services import pricing

Sort = Literal["newest", "price_asc", "price_desc", "rating"]


class BadCursor(ValueError):
    pass


# ---------- categories ----------


async def active_categories(session: AsyncSession) -> list[Category]:
    rows = await session.scalars(
        select(Category)
        .where(Category.is_active)
        .order_by(Category.display_order, Category.name)
    )
    return list(rows)


def build_tree(categories: list[Category]) -> list[CategoryNode]:
    nodes = {
        c.id: CategoryNode(
            id=c.id, name=c.name, slug=c.slug, description=c.description, image_url=c.image_url
        )
        for c in categories
    }
    roots: list[CategoryNode] = []
    for c in categories:
        parent = nodes.get(c.parent_id) if c.parent_id else None
        (parent.children if parent else roots).append(nodes[c.id])
    return roots


def descendant_ids(categories: list[Category], root_id: int) -> list[int]:
    children: dict[int, list[int]] = {}
    for c in categories:
        if c.parent_id:
            children.setdefault(c.parent_id, []).append(c.id)
    found, stack = [], [root_id]
    while stack:
        current = stack.pop()
        found.append(current)
        stack.extend(children.get(current, []))
    return found


def ancestors(categories: list[Category], category_id: int) -> list[CategoryRef]:
    by_id = {c.id: c for c in categories}
    path, current = [], by_id.get(category_id)
    while current:
        path.append(CategoryRef(name=current.name, slug=current.slug))
        current = by_id.get(current.parent_id) if current.parent_id else None
    return list(reversed(path))


# ---------- product lists ----------


def _primary_image_sql():
    return (
        select(ProductImage.image_url)
        .where(ProductImage.product_id == Product.id)
        .order_by(ProductImage.is_primary.desc(), ProductImage.display_order)
        .limit(1)
        .scalar_subquery()
    )


def _in_stock_sql():
    return exists().where(
        ProductVariant.product_id == Product.id,
        ProductVariant.is_active,
        ProductVariant.stock_quantity > 0,
    )


def _summary(product: Product, image_url: str | None, in_stock: bool, now: datetime):
    price = pricing.current_price(product, None, now)
    regular = pricing.regular_price(product)
    return ProductSummary(
        id=product.id,
        slug=product.slug,
        name=product.name,
        brand=product.brand,
        category=CategoryRef(name=product.category.name, slug=product.category.slug),
        price=price,
        regular_price=regular,
        discount_percent=pricing.discount_percent(regular, price),
        image_url=image_url,
        in_stock=in_stock,
        is_featured=product.is_featured,
        rating_average=product.rating_average,
        rating_count=product.rating_count,
    )


def encode_cursor(value: str, product_id: int) -> str:
    return base64.urlsafe_b64encode(json.dumps([value, product_id]).encode()).decode()


def decode_cursor(cursor: str) -> tuple[str, int]:
    try:
        value, product_id = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return str(value), int(product_id)
    except (ValueError, TypeError) as error:
        raise BadCursor("invalid cursor") from error


async def list_products(
    session: AsyncSession,
    *,
    category_slug: str | None = None,
    brands: list[str] | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    in_stock: bool = False,
    featured: bool = False,
    on_sale: bool = False,
    min_rating: int | None = None,
    sort: Sort = "newest",
    limit: int = 24,
    cursor: str | None = None,
) -> ProductPage | None:
    """Returns None when the category does not exist."""
    now = pricing.utc_now()
    price = pricing.current_price_sql(now)
    filters = [Product.is_active, Product.category.has(Category.is_active)]

    if category_slug:
        categories = await active_categories(session)
        match = next((c for c in categories if c.slug == category_slug), None)
        if match is None:
            return None
        filters.append(Product.category_id.in_(descendant_ids(categories, match.id)))
    if min_price is not None:
        filters.append(price >= min_price)
    if max_price is not None:
        filters.append(price <= max_price)
    if in_stock:
        filters.append(_in_stock_sql())
    if featured:
        filters.append(Product.is_featured)
    if on_sale:
        filters.append(price < Product.base_price)
    if min_rating:
        filters.append(Product.rating_average >= min_rating)

    # Brand counts ignore the brand filter itself, so other brands stay selectable
    brand_rows = await session.execute(
        select(Product.brand, func.count())
        .where(*filters, Product.brand.is_not(None))
        .group_by(Product.brand)
        .order_by(Product.brand)
    )
    brand_facets = [FacetValue(value=b, count=n) for b, n in brand_rows]
    if brands:
        filters.append(Product.brand.in_(brands))

    # Keyset pagination: continue strictly after the last row of the previous page
    sort_value: SQLColumnExpression[Any]
    if sort == "newest":
        order = (Product.created_at.desc(), Product.id.desc())
        sort_value = Product.created_at
    elif sort == "rating":
        # Unrated products go last; ties on rating keep a stable id order
        sort_value = func.coalesce(Product.rating_average, 0)
        order = (sort_value.desc(), Product.id.desc())
    else:
        direction = "asc" if sort == "price_asc" else "desc"
        order = (getattr(price, direction)(), getattr(Product.id, direction)())
        sort_value = price
    if cursor:
        raw_value, last_id = decode_cursor(cursor)
        try:
            value = datetime.fromisoformat(raw_value) if sort == "newest" else Decimal(raw_value)
        except ValueError as error:
            raise BadCursor("invalid cursor") from error
        if sort == "price_asc":
            filters.append(or_(price > value, and_(price == value, Product.id > last_id)))
        else:
            filters.append(or_(sort_value < value, and_(sort_value == value, Product.id < last_id)))

    rows = (
        await session.execute(
            select(Product, _primary_image_sql(), _in_stock_sql(), sort_value)
            .options(raiseload(Product.images), raiseload(Product.variants))
            .where(*filters)
            .order_by(*order)
            .limit(limit + 1)
        )
    ).all()

    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last_product, *_, last_value = rows[-1]
        text_value = last_value.isoformat() if sort == "newest" else str(last_value)
        next_cursor = encode_cursor(text_value, last_product.id)

    return ProductPage(
        items=[_summary(p, img, bool(stock), now) for p, img, stock, _ in rows],
        next_cursor=next_cursor,
        brands=brand_facets,
    )


async def summaries_by_ids(session: AsyncSession, ids: list[int]) -> list[ProductSummary]:
    """Active products for these ids, in the order given (used by search)."""
    if not ids:
        return []
    now = pricing.utc_now()
    rows = await session.execute(
        select(Product, _primary_image_sql(), _in_stock_sql())
        .options(raiseload(Product.images), raiseload(Product.variants))
        .where(Product.id.in_(ids), Product.is_active, Product.category.has(Category.is_active))
    )
    found = {p.id: _summary(p, img, bool(stock), now) for p, img, stock in rows}
    return [found[i] for i in ids if i in found]


# ---------- one product ----------


def stock_status(variant: ProductVariant) -> tuple[str, int | None]:
    if not variant.is_active or variant.stock_quantity <= 0:
        return "out_of_stock", None
    if variant.stock_quantity <= variant.low_stock_threshold:
        return "low_stock", variant.stock_quantity
    return "in_stock", None


async def product_detail(session: AsyncSession, slug: str) -> ProductDetail | None:
    product = await session.scalar(select(Product).where(Product.slug == slug, Product.is_active))
    if product is None or not product.category.is_active:
        return None
    now = pricing.utc_now()
    variants = []
    for v in product.variants:
        if not v.is_active:
            continue
        status, left = stock_status(v)
        variants.append(
            Variant(
                id=v.id,
                sku=v.sku,
                name=v.name,
                attributes=v.attributes or {},
                price=pricing.current_price(product, v, now),
                regular_price=pricing.regular_price(product, v),
                stock_status=status,
                stock_left=left,
            )
        )
    images = [Image(url=i.image_url, alt_text=i.alt_text) for i in product.images]
    summary = _summary(
        product,
        images[0].url if images else None,
        any(v.stock_status != "out_of_stock" for v in variants),
        now,
    )
    on_sale = pricing.sale_active(product, now)
    return ProductDetail(
        **summary.model_dump(),
        sku=product.sku,
        description=product.description,
        short_description=product.short_description,
        tags=product.tags or [],
        weight_grams=product.weight_grams,
        sale_ends_at=product.sale_end.isoformat() + "Z" if on_sale and product.sale_end else None,
        images=images,
        variants=variants,
        breadcrumbs=ancestors(await active_categories(session), product.category_id),
    )


async def related_products(session: AsyncSession, slug: str, limit: int = 4):
    product = await session.scalar(
        select(Product)
        .options(raiseload(Product.images), raiseload(Product.variants))
        .where(Product.slug == slug, Product.is_active)
    )
    if product is None:
        return None
    now = pricing.utc_now()
    rows = await session.execute(
        select(Product, _primary_image_sql(), _in_stock_sql())
        .options(raiseload(Product.images), raiseload(Product.variants))
        .where(
            Product.is_active,
            Product.category_id == product.category_id,
            Product.id != product.id,
        )
        .order_by(_in_stock_sql().desc(), Product.is_featured.desc(), Product.id)
        .limit(limit)
    )
    return [_summary(p, img, bool(stock), now) for p, img, stock in rows]
