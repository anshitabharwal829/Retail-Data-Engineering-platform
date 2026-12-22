"""Admin changes to the catalogue. Stock still only moves through adjust_stock.

Products are never deleted: is_active = false hides them from the shop while
orders, reviews and logs that point at them stay intact.
"""

import csv
import io
import json
from datetime import datetime
from decimal import Decimal, InvalidOperation
from itertools import groupby
from typing import TypedDict

from sqlalchemy import SQLColumnExpression, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from app.database import locked
from app.models import Category, ChangeType, Product, ProductImage, ProductVariant, ReferenceType, User
from app.schemas.admin import ProductIn, ProductUpdate, VariantIn, VariantUpdate, naive_utc
from app.services import notifications, pricing
from app.services.inventory import InsufficientStock, adjust_stock
from app.utils.text import slugify

CSV_COLUMNS = [
    "product_sku", "product_name", "category_slug", "brand", "base_price", "sale_price", "sale_start",
    "sale_end", "short_description", "description", "weight_grams", "tags", "is_featured",
    "variant_sku", "variant_name", "attributes", "price_override", "stock", "low_stock_threshold",
]
MAX_IMPORT_ROWS = 5000


class AdminCatalogError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


async def _unique_slug(session: AsyncSession, name: str) -> str:
    base = slugify(name) or "product"
    taken = set(await session.scalars(select(Product.slug).where(Product.slug.like(f"{base}%"))))
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


async def _category(session: AsyncSession, category_id: int) -> Category:
    category = await session.get(Category, category_id)
    if category is None:
        raise AdminCatalogError(422, "That category does not exist.")
    return category


async def _sku_free(session: AsyncSession, sku: str, model) -> None:
    if await session.scalar(select(model.id).where(model.sku == sku)):
        raise AdminCatalogError(409, f"SKU {sku} is already used.")


def _prices(product: Product) -> dict[int, Decimal]:
    now = pricing.utc_now()
    return {v.id: pricing.current_price(product, v, now) for v in product.variants if v.is_active}


async def load(session: AsyncSession, product_id: int, *, lock: bool = False) -> Product:
    query = select(Product).where(Product.id == product_id)
    product = await session.scalar(locked(query) if lock else query)
    if product is None:
        raise AdminCatalogError(404, "Product not found")
    return product


def placeholder_images(product: Product, count: int = 1) -> list[ProductImage]:
    return [
        ProductImage(
            product_id=product.id,
            image_url=f"/api/v1/images/placeholder/{product.sku}/{n}.svg",
            alt_text=f"{product.name}, view {n}",
            display_order=n,
            is_primary=n == 1,
        )
        for n in range(1, count + 1)
    ]


async def _add_variant(session: AsyncSession, product: Product, data: VariantIn, admin: User, note: str) -> ProductVariant:
    variant = ProductVariant(
        product_id=product.id,
        sku=data.sku,
        name=data.name,
        attributes=data.attributes,
        price_override=data.price_override,
        low_stock_threshold=data.low_stock_threshold,
    )
    session.add(variant)
    await session.flush()
    if data.initial_stock:
        await adjust_stock(
            session, variant.id, data.initial_stock, ChangeType.RESTOCK, ReferenceType.MANUAL,
            notes=note, created_by=admin.id,
        )
    return variant


async def create_product(session: AsyncSession, admin: User, data: ProductIn) -> Product:
    await _category(session, data.category_id)
    await _sku_free(session, data.sku, Product)
    for v in data.variants:
        await _sku_free(session, v.sku, ProductVariant)
    fields = data.model_dump(exclude={"sku", "variants"})
    product = Product(seller_id=admin.id, sku=data.sku, slug=await _unique_slug(session, data.name), **fields)
    session.add(product)
    await session.flush()
    session.add_all(placeholder_images(product))
    for v in data.variants:
        await _add_variant(session, product, v, admin, "initial stock (admin)")
    await session.flush()
    return product


async def update_product(session: AsyncSession, product_id: int, data: ProductUpdate) -> Product:
    """The slug stays the same after a rename, so links and analytics keep working."""
    product = await load(session, product_id, lock=True)
    await _category(session, data.category_id)
    before = _prices(product)
    for field, value in data.model_dump().items():
        setattr(product, field, value)
    await session.flush()
    await notifications.price_drops(session, product, before, _prices(product))
    return product


async def add_variant(session: AsyncSession, admin: User, product_id: int, data: VariantIn) -> ProductVariant:
    product = await load(session, product_id, lock=True)
    await _sku_free(session, data.sku, ProductVariant)
    return await _add_variant(session, product, data, admin, "initial stock (admin)")


async def update_variant(session: AsyncSession, variant_id: int, data: VariantUpdate) -> ProductVariant:
    variant = await session.scalar(locked(select(ProductVariant).where(ProductVariant.id == variant_id)))
    if variant is None:
        raise AdminCatalogError(404, "Variant not found")
    product = await load(session, variant.product_id)
    before = _prices(product)
    changes = data.model_dump(exclude_unset=True, exclude={"clear_price_override"})
    if data.clear_price_override:
        changes["price_override"] = None
    elif changes.get("price_override", 0) is None:
        changes.pop("price_override")  # null without clear_... means "leave it"
    for field, value in changes.items():
        setattr(variant, field, value)
    await session.flush()
    await notifications.price_drops(session, product, before, _prices(product))
    return variant


async def change_stock(session: AsyncSession, admin: User, variant_id: int, change: int, change_type: str, notes: str | None):
    try:
        return await adjust_stock(
            session, variant_id, change, ChangeType(change_type), ReferenceType.MANUAL,
            notes=notes or f"{change_type} by admin", created_by=admin.id,
        )
    except LookupError:
        raise AdminCatalogError(404, "Variant not found") from None
    except InsufficientStock as error:
        raise AdminCatalogError(409, f"Only {error.available} in stock: you cannot remove {-change}.") from None


async def add_image(session: AsyncSession, product_id: int, url: str, alt_text: str | None) -> ProductImage:
    product = await load(session, product_id)
    count = len(product.images)
    if count >= 10:
        raise AdminCatalogError(422, "A product can have at most 10 pictures.")
    image = ProductImage(
        product_id=product.id, image_url=url, alt_text=alt_text or product.name,
        display_order=count + 1, is_primary=count == 0,
    )
    session.add(image)
    await session.flush()
    return image


async def set_primary_image(session: AsyncSession, product_id: int, image_id: int) -> None:
    product = await load(session, product_id)
    if not any(i.id == image_id for i in product.images):
        raise AdminCatalogError(404, "Picture not found")
    for image in product.images:
        image.is_primary = image.id == image_id
    await session.flush()


# ---------- CSV ----------


def export_rows(products: list[Product], categories: dict[int, Category]) -> str:
    """Same columns as seed/products.csv, one row per variant, so an export can be re-imported."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    for p in products:
        for v in p.variants:
            writer.writerow({
                "product_sku": p.sku, "product_name": p.name, "category_slug": categories[p.category_id].slug,
                "brand": p.brand or "", "base_price": f"{p.base_price:.2f}",
                "sale_price": f"{p.sale_price:.2f}" if p.sale_price is not None else "",
                "sale_start": p.sale_start.isoformat() if p.sale_start else "",
                "sale_end": p.sale_end.isoformat() if p.sale_end else "",
                "short_description": p.short_description or "", "description": p.description or "",
                "weight_grams": p.weight_grams if p.weight_grams is not None else "",
                "tags": "|".join(p.tags or []), "is_featured": "true" if p.is_featured else "false",
                "variant_sku": v.sku, "variant_name": v.name,
                "attributes": json.dumps(v.attributes or {}, ensure_ascii=False),
                "price_override": f"{v.price_override:.2f}" if v.price_override is not None else "",
                "stock": v.stock_quantity, "low_stock_threshold": v.low_stock_threshold,
            })
    return out.getvalue()


class _Row:
    """One parsed CSV line, or the reasons it is wrong."""

    def __init__(self, line: int, raw: dict[str, str], categories: dict[str, Category]):
        self.line, self.errors = line, []
        get = lambda key: (raw.get(key) or "").strip()  # noqa: E731
        self.product_sku, self.variant_sku = get("product_sku"), get("variant_sku")
        self.name, self.variant_name = get("product_name"), get("variant_name") or "Standard"
        for label, value in (("product_sku", self.product_sku), ("variant_sku", self.variant_sku), ("product_name", self.name)):
            if not value:
                self.errors.append(f"{label} is empty")
        self.category = categories.get(get("category_slug"))
        if self.category is None:
            self.errors.append(f"unknown category_slug '{get('category_slug')}'")
        self.base_price = self._money(get("base_price"), "base_price", required=True)
        self.sale_price = self._money(get("sale_price"), "sale_price")
        self.price_override = self._money(get("price_override"), "price_override")
        self.sale_start = self._time(get("sale_start"), "sale_start")
        self.sale_end = self._time(get("sale_end"), "sale_end")
        if self.base_price and self.sale_price is not None and self.sale_price >= self.base_price:
            self.errors.append("sale_price must be lower than base_price")
        self.stock = self._int(get("stock") or "0", "stock")
        self.threshold = self._int(get("low_stock_threshold") or "10", "low_stock_threshold")
        self.weight = self._int(get("weight_grams"), "weight_grams") if get("weight_grams") else None
        try:
            self.attributes = json.loads(get("attributes") or "{}")
            if not isinstance(self.attributes, dict):
                raise ValueError
        except ValueError:
            self.errors.append("attributes must be a JSON object such as {\"color\": \"Blue\"}")
            self.attributes = {}
        self.brand, self.tags = get("brand") or None, [t for t in get("tags").split("|") if t]
        self.short, self.description = get("short_description") or None, get("description") or None
        self.featured = get("is_featured").lower() in ("true", "1", "yes")

    def _money(self, text: str, label: str, required: bool = False) -> Decimal | None:
        if not text:
            if required:
                self.errors.append(f"{label} is empty")
            return None
        try:
            value = Decimal(text)
        except InvalidOperation:
            self.errors.append(f"{label} '{text}' is not a number")
            return None
        if value < 0 or value != value.quantize(Decimal("0.01")) or value >= Decimal("100000000"):
            self.errors.append(f"{label} '{text}' is not a valid amount")
        return value

    def _int(self, text: str, label: str) -> int:
        try:
            value = int(text)
            if value < 0:
                raise ValueError
            return value
        except ValueError:
            self.errors.append(f"{label} '{text}' must be a whole number, 0 or more")
            return 0

    def _time(self, text: str, label: str) -> datetime | None:
        if not text:
            return None
        try:
            return naive_utc(datetime.fromisoformat(text.replace("Z", "+00:00")))
        except ValueError:
            self.errors.append(f"{label} '{text}' is not an ISO date-time")
            return None


class ImportReportDict(TypedDict):
    dry_run: bool
    products_created: int
    products_updated: int
    variants_created: int
    variants_updated: int
    errors: list[str]


async def import_csv(session: AsyncSession, admin: User, text: str, *, dry_run: bool) -> ImportReportDict:
    """Create or update products by SKU. Nothing is saved unless every row is valid.
    The stock column is the wanted stock: the difference goes through adjust_stock."""
    report: ImportReportDict = {
        "dry_run": dry_run, "products_created": 0, "products_updated": 0, "variants_created": 0, "variants_updated": 0, "errors": [],
    }
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    missing = {"product_sku", "product_name", "category_slug", "base_price", "variant_sku"} - set(reader.fieldnames or [])
    if missing:
        report["errors"].append(f"Missing columns: {', '.join(sorted(missing))}")
        return report
    categories = {c.slug: c for c in await session.scalars(select(Category))}
    rows = [_Row(i, raw, categories) for i, raw in enumerate(reader, start=2)]  # line 1 is the header
    if not rows:
        report["errors"].append("The file has no rows.")
    if len(rows) > MAX_IMPORT_ROWS:
        report["errors"].append(f"Too many rows ({len(rows)}); the limit is {MAX_IMPORT_ROWS}.")
        return report

    seen_variants: dict[str, int] = {}
    for row in rows:
        report["errors"] += [f"Line {row.line}: {e}" for e in row.errors]
        if row.variant_sku in seen_variants:
            report["errors"].append(f"Line {row.line}: variant_sku {row.variant_sku} also on line {seen_variants[row.variant_sku]}")
        seen_variants.setdefault(row.variant_sku, row.line)

    existing = {p.sku: p for p in await session.scalars(select(Product).where(Product.sku.in_({r.product_sku for r in rows})))}
    variant_owner = dict(
        (await session.execute(
            select(ProductVariant.sku, Product.sku).join(Product, Product.id == ProductVariant.product_id)
            .where(ProductVariant.sku.in_(set(seen_variants)))
        )).all()
    )
    for row in rows:
        owner = variant_owner.get(row.variant_sku)
        if owner and owner != row.product_sku:
            report["errors"].append(f"Line {row.line}: variant_sku {row.variant_sku} belongs to product {owner}")
    rows.sort(key=lambda r: (r.product_sku, r.line))
    if report["errors"]:
        return report

    for sku, grouped in groupby(rows, key=lambda r: r.product_sku):
        group = list(grouped)
        first = group[0]
        assert first.category is not None  # rows with an unknown category were reported above
        fields = dict(
            name=first.name, category_id=first.category.id, brand=first.brand, short_description=first.short,
            description=first.description, base_price=first.base_price, sale_price=first.sale_price,
            sale_start=first.sale_start, sale_end=first.sale_end, weight_grams=first.weight,
            tags=first.tags, is_featured=first.featured,
        )
        product = existing.get(sku)
        if product is None:
            report["products_created"] += 1
            if dry_run:
                report["variants_created"] += len(group)
                continue
            product = Product(seller_id=admin.id, sku=sku, slug=await _unique_slug(session, first.name), **fields)
            session.add(product)
            await session.flush()
            session.add_all(placeholder_images(product))
        else:
            report["products_updated"] += 1
            if not dry_run:
                product = await load(session, product.id, lock=True)
                before = _prices(product)
                for key, value in fields.items():
                    setattr(product, key, value)
        # A product created just now has no variants yet (and must not lazy-load them)
        by_sku = {v.sku: v for v in product.variants} if sku in existing else {}
        for row in group:
            variant = by_sku.get(row.variant_sku)
            if variant is None:
                report["variants_created"] += 1
                if not dry_run:
                    await _add_variant(
                        session, product,
                        VariantIn(sku=row.variant_sku, name=row.variant_name, attributes={k: str(v) for k, v in row.attributes.items()},
                                  price_override=row.price_override, low_stock_threshold=row.threshold, initial_stock=row.stock),
                        admin, "CSV import",
                    )
                continue
            report["variants_updated"] += 1
            if dry_run:
                continue
            variant.name, variant.attributes = row.variant_name, row.attributes
            variant.price_override, variant.low_stock_threshold = row.price_override, row.threshold
            if row.stock != variant.stock_quantity:
                await adjust_stock(
                    session, variant.id, row.stock - variant.stock_quantity, ChangeType.ADJUSTMENT,
                    ReferenceType.MANUAL, notes="CSV import", created_by=admin.id,
                )
        if not dry_run and sku in existing:
            await session.flush()
            await session.refresh(product, ["variants"])
            await notifications.price_drops(session, product, before, _prices(product))
    if not dry_run:
        await session.flush()
    return report


async def product_rows(session: AsyncSession, *, q: str | None, category_id: int | None, status: str | None,
                       low_stock: bool, offset: int, limit: int):
    filters: list[SQLColumnExpression[bool]] = []
    if q:
        like = f"%{q}%"
        filters.append(Product.name.like(like) | Product.sku.like(like) | Product.brand.like(like))
    if category_id:
        filters.append(Product.category_id == category_id)
    if status == "active":
        filters.append(Product.is_active)
    elif status == "inactive":
        filters.append(Product.is_active.is_(False))
    if low_stock:
        filters.append(
            Product.variants.any(
                (ProductVariant.is_active) & (ProductVariant.stock_quantity <= ProductVariant.low_stock_threshold)
            )
        )
    total = await session.scalar(select(func.count()).select_from(Product).where(*filters))
    products = list(
        await session.scalars(
            select(Product).options(raiseload(Product.images)).where(*filters)
            .order_by(Product.updated_at.desc(), Product.id.desc()).offset(offset).limit(limit)
        )
    )
    return products, total or 0
