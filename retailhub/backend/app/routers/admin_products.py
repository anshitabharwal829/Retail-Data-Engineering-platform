from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import require_roles
from app.models import Category, InventoryLog, Product, ProductVariant, User, UserRole
from app.routers.cart import _primary_images
from app.schemas.admin import (
    AdminImageOut,
    AdminProductList,
    AdminProductOut,
    AdminProductRow,
    AdminVariantOut,
    ImageIn,
    ImportReport,
    InventoryLogOut,
    ProductIn,
    ProductUpdate,
    StockChange,
    VariantIn,
    VariantUpdate,
)
from app.services import admin_catalog, pricing, search
from app.services.admin_catalog import AdminCatalogError

router = APIRouter(prefix="/api/v1/admin", tags=["admin: products"])
Session = Annotated[AsyncSession, Depends(get_session)]
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
MAX_CSV_BYTES = 2 * 1024 * 1024


def admin_catalog_error_handler(_: Request, error: AdminCatalogError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content={"detail": error.message})


async def product_out(session: AsyncSession, product: Product) -> AdminProductOut:
    await session.refresh(product)  # server-side timestamps and fresh relationships
    category = await session.get(Category, product.category_id)
    now = pricing.utc_now()
    return AdminProductOut(
        id=product.id, sku=product.sku, slug=product.slug, name=product.name,
        category_id=product.category_id, category_name=category.name if category else "",
        brand=product.brand, short_description=product.short_description, description=product.description,
        base_price=product.base_price, sale_price=product.sale_price, sale_start=product.sale_start,
        sale_end=product.sale_end, weight_grams=product.weight_grams, tags=product.tags or [],
        is_featured=product.is_featured, is_active=product.is_active,
        rating_average=product.rating_average, rating_count=product.rating_count,
        current_price=pricing.current_price(product, None, now),
        images=[AdminImageOut(id=i.id, url=i.image_url, alt_text=i.alt_text, is_primary=i.is_primary) for i in product.images],
        variants=[
            AdminVariantOut(
                id=v.id, sku=v.sku, name=v.name, attributes=v.attributes or {}, price_override=v.price_override,
                price=pricing.current_price(product, v, now), stock=v.stock_quantity,
                low_stock_threshold=v.low_stock_threshold, is_active=v.is_active,
            )
            for v in product.variants
        ],
        created_at=product.created_at, updated_at=product.updated_at,
    )


async def _saved(session: AsyncSession, product_id: int) -> AdminProductOut:
    """Commit, keep search in step, and return the fresh product."""
    await session.commit()
    await search.sync_products(session, [product_id])
    return await product_out(session, await admin_catalog.load(session, product_id))


@router.get("/products", response_model=AdminProductList)
async def list_products(
    session: Session,
    _: Admin,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category_id: int | None = None,
    status: Literal["active", "inactive"] | None = None,
    low_stock: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
):
    products, total = await admin_catalog.product_rows(
        session, q=q, category_id=category_id, status=status, low_stock=low_stock, offset=offset, limit=limit
    )
    categories = {c.id: c.name for c in await session.scalars(select(Category))}
    images = await _primary_images(session, {p.id for p in products})
    now = pricing.utc_now()
    return AdminProductList(
        items=[
            AdminProductRow(
                id=p.id, sku=p.sku, slug=p.slug, name=p.name, brand=p.brand,
                category_name=categories.get(p.category_id, ""), image_url=images.get(p.id),
                current_price=pricing.current_price(p, None, now), base_price=p.base_price,
                total_stock=sum(v.stock_quantity for v in p.variants if v.is_active),
                variant_count=len(p.variants),
                low_stock_variants=sum(1 for v in p.variants if v.is_active and v.stock_quantity <= v.low_stock_threshold),
                is_active=p.is_active, is_featured=p.is_featured, updated_at=p.updated_at,
            )
            for p in products
        ],
        total=total,
    )


@router.get("/products/export")
async def export_products(session: Session, _: Admin):
    """Every product and variant as CSV, in the same format the import reads."""
    products = list(await session.scalars(select(Product).order_by(Product.sku)))
    categories = {c.id: c for c in await session.scalars(select(Category))}
    stamp = pricing.utc_now().strftime("%Y%m%d-%H%M%S")
    return Response(
        admin_catalog.export_rows(products, categories),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="products-{stamp}.csv"'},
    )


@router.post("/import/products", response_model=ImportReport)
async def import_products(request: Request, session: Session, admin: Admin, dry_run: bool = False):
    """Send the CSV file as the request body (Content-Type: text/csv)."""
    body = await request.body()
    if len(body) > MAX_CSV_BYTES:
        raise HTTPException(413, "The file is larger than 2 MB.")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(422, "The file must be UTF-8 text.") from None
    report = await admin_catalog.import_csv(session, admin, text, dry_run=dry_run)
    if report["errors"] or dry_run:
        await session.rollback()
        return report
    await session.commit()
    await search.reindex(session)  # many products may have changed
    return report


@router.post("/products", response_model=AdminProductOut, status_code=201)
async def create_product(body: ProductIn, session: Session, admin: Admin):
    product = await admin_catalog.create_product(session, admin, body)
    return await _saved(session, product.id)


@router.get("/products/{product_id}", response_model=AdminProductOut)
async def get_product(product_id: int, session: Session, _: Admin):
    return await product_out(session, await admin_catalog.load(session, product_id))


@router.put("/products/{product_id}", response_model=AdminProductOut)
async def update_product(product_id: int, body: ProductUpdate, session: Session, _: Admin):
    await admin_catalog.update_product(session, product_id, body)
    return await _saved(session, product_id)


@router.post("/products/{product_id}/variants", response_model=AdminProductOut, status_code=201)
async def add_variant(product_id: int, body: VariantIn, session: Session, admin: Admin):
    await admin_catalog.add_variant(session, admin, product_id, body)
    return await _saved(session, product_id)


@router.patch("/variants/{variant_id}", response_model=AdminProductOut)
async def update_variant(variant_id: int, body: VariantUpdate, session: Session, _: Admin):
    variant = await admin_catalog.update_variant(session, variant_id, body)
    return await _saved(session, variant.product_id)


@router.post("/variants/{variant_id}/stock", response_model=AdminProductOut)
async def change_stock(variant_id: int, body: StockChange, session: Session, admin: Admin):
    """Restock or correct stock. Goes through adjust_stock, so inventory_logs records it."""
    await admin_catalog.change_stock(session, admin, variant_id, body.change, body.change_type, body.notes)
    product_id = await session.scalar(select(ProductVariant.product_id).where(ProductVariant.id == variant_id))
    assert product_id is not None  # change_stock raised 404 if the variant does not exist
    return await _saved(session, product_id)


@router.post("/products/{product_id}/images", response_model=AdminProductOut, status_code=201)
async def add_image(product_id: int, body: ImageIn, session: Session, _: Admin):
    await admin_catalog.add_image(session, product_id, body.url, body.alt_text)
    return await _saved(session, product_id)


@router.post("/products/{product_id}/images/{image_id}/primary", response_model=AdminProductOut)
async def set_primary_image(product_id: int, image_id: int, session: Session, _: Admin):
    await admin_catalog.set_primary_image(session, product_id, image_id)
    return await _saved(session, product_id)


@router.get("/products/{product_id}/inventory-logs", response_model=list[InventoryLogOut])
async def inventory_logs(product_id: int, session: Session, _: Admin, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    rows = await session.execute(
        select(InventoryLog, ProductVariant.sku)
        .join(ProductVariant, ProductVariant.id == InventoryLog.variant_id)
        .where(ProductVariant.product_id == product_id)
        .order_by(InventoryLog.id.desc())
        .limit(limit)
    )
    return [
        InventoryLogOut(
            id=log.id, variant_sku=sku, change_type=log.change_type.value, quantity_change=log.quantity_change,
            previous_quantity=log.previous_quantity, new_quantity=log.new_quantity,
            reference_type=log.reference_type.value, reference_id=log.reference_id, notes=log.notes,
            created_at=log.created_at,
        )
        for log, sku in rows
    ]
