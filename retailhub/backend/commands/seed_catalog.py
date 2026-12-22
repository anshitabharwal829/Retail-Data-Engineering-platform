"""Load seed/categories.json and seed/products.csv:  python -m commands.seed_catalog

Safe to run again: rows that already exist (same slug or SKU) are left as they are.
Starting stock goes through adjust_stock, so it appears in inventory_logs.
"""

import asyncio
import csv
import json
from datetime import datetime
from decimal import Decimal
from itertools import groupby
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal, engine
from app.models import (
    Category,
    ChangeType,
    Product,
    ProductImage,
    ProductVariant,
    ReferenceType,
    User,
)
from app.services import search
from app.services.inventory import adjust_stock
from app.utils.text import slugify
from commands.seed_users import seed_users


def optional_decimal(value: str) -> Decimal | None:
    return Decimal(value) if value else None


def optional_datetime(value: str) -> datetime | None:
    return datetime.fromisoformat(value) if value else None  # seed times are UTC


async def seed_categories(session, path: Path) -> dict[str, Category]:
    existing = {c.slug: c for c in await session.scalars(select(Category))}
    for item in json.loads(path.read_text()):
        if item["slug"] in existing:
            continue
        category = Category(
            name=item["name"],
            slug=item["slug"],
            description=item.get("description"),
            parent_id=existing[item["parent"]].id if item.get("parent") else None,
            display_order=item.get("display_order", 0),
        )
        session.add(category)
        await session.flush()
        existing[category.slug] = category
    return existing


async def seed_products(session, path: Path, categories: dict[str, Category]) -> int:
    seller_id = await session.scalar(select(User.id).where(User.email == "seller@example.com"))
    known_products = set(await session.scalars(select(Product.sku)))
    known_slugs = set(await session.scalars(select(Product.slug)))
    created = 0
    with path.open(newline="") as file:
        rows = list(csv.DictReader(file))
    for sku, group in groupby(rows, key=lambda r: r["product_sku"]):
        variants = list(group)
        if sku in known_products:
            continue
        first = variants[0]
        slug = base = slugify(first["product_name"])
        suffix = 2
        while slug in known_slugs:
            slug, suffix = f"{base}-{suffix}", suffix + 1
        known_slugs.add(slug)
        product = Product(
            seller_id=seller_id,
            category_id=categories[first["category_slug"]].id,
            sku=sku,
            name=first["product_name"],
            slug=slug,
            description=first["description"] or None,
            short_description=first["short_description"] or None,
            base_price=Decimal(first["base_price"]),
            sale_price=optional_decimal(first["sale_price"]),
            sale_start=optional_datetime(first["sale_start"]),
            sale_end=optional_datetime(first["sale_end"]),
            weight_grams=int(first["weight_grams"]) if first["weight_grams"] else None,
            brand=first["brand"] or None,
            tags=[t for t in first["tags"].split("|") if t],
            is_featured=first["is_featured"] == "true",
        )
        session.add(product)
        await session.flush()
        for number in range(1, 2 + int(sku[-1]) % 3):  # one to three pictures
            session.add(
                ProductImage(
                    product_id=product.id,
                    image_url=f"/api/v1/images/placeholder/{sku}/{number}.svg",
                    alt_text=f"{product.name}, view {number}",
                    display_order=number,
                    is_primary=number == 1,
                )
            )
        for row in variants:
            variant = ProductVariant(
                product_id=product.id,
                sku=row["variant_sku"],
                name=row["variant_name"],
                attributes=json.loads(row["attributes"]),
                price_override=optional_decimal(row["price_override"]),
                low_stock_threshold=int(row["low_stock_threshold"]),
            )
            session.add(variant)
            await session.flush()
            if int(row["stock"]):
                await adjust_stock(
                    session,
                    variant.id,
                    int(row["stock"]),
                    ChangeType.RESTOCK,
                    ReferenceType.SYSTEM,
                    notes="initial stock from seed",
                )
        created += 1
    return created


async def seed_catalog() -> None:
    await seed_users()
    seed_dir = Path(settings.seed_dir)
    async with SessionLocal() as session:
        categories = await seed_categories(session, seed_dir / "categories.json")
        created = await seed_products(session, seed_dir / "products.csv", categories)
        await session.commit()
        print(f"{len(categories)} categories, {created} new products")
        print(f"search index: {await search.reindex(session)} products")


async def main() -> None:
    try:
        await seed_catalog()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
