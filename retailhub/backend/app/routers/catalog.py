import hashlib
from decimal import Decimal
from html import escape
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Product
from app.schemas.catalog import (
    CategoryNode,
    FacetValue,
    ProductDetail,
    ProductPage,
    ProductSummary,
    SearchResults,
)
from app.services import catalog, search
from app.services.catalog import Sort

router = APIRouter(prefix="/api/v1", tags=["catalog"])
Session = Annotated[AsyncSession, Depends(get_session)]
Price = Annotated[Decimal | None, Query(ge=0, max_digits=10, decimal_places=2)]


@router.get("/categories", response_model=list[CategoryNode])
async def categories(session: Session):
    return catalog.build_tree(await catalog.active_categories(session))


@router.get("/products", response_model=ProductPage)
async def products(
    session: Session,
    category: str | None = None,
    brand: Annotated[list[str], Query()] = [],  # noqa: B006 (FastAPI copies defaults)
    min_price: Price = None,
    max_price: Price = None,
    in_stock: bool = False,
    featured: bool = False,
    on_sale: bool = False,
    sort: Sort = "newest",
    limit: Annotated[int, Query(ge=1, le=60)] = 24,
    cursor: str | None = None,
):
    try:
        page = await catalog.list_products(
            session,
            category_slug=category,
            brands=brand,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
            featured=featured,
            on_sale=on_sale,
            sort=sort,
            limit=limit,
            cursor=cursor,
        )
    except catalog.BadCursor:
        raise HTTPException(400, "Invalid cursor") from None
    if page is None:
        raise HTTPException(404, "Category not found")
    return page


@router.get("/products/{slug}", response_model=ProductDetail)
async def product(slug: str, session: Session):
    detail = await catalog.product_detail(session, slug)
    if detail is None:
        raise HTTPException(404, "Product not found")
    return detail


@router.get("/products/{slug}/related", response_model=list[ProductSummary])
async def related(slug: str, session: Session):
    items = await catalog.related_products(session, slug)
    if items is None:
        raise HTTPException(404, "Product not found")
    return items


@router.get("/search", response_model=SearchResults)
async def search_products(
    session: Session,
    q: Annotated[str, Query(max_length=200)] = "",
    category: str | None = None,
    brand: Annotated[list[str], Query()] = [],  # noqa: B006
    min_price: Price = None,
    max_price: Price = None,
    in_stock: bool = False,
    sort: Sort | None = None,
    limit: Annotated[int, Query(ge=1, le=60)] = 24,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
):
    try:
        ids, total, facets = await search.search(
            q=q.strip(),
            category_slug=category,
            brands=brand,
            min_price=float(min_price) if min_price is not None else None,
            max_price=float(max_price) if max_price is not None else None,
            in_stock=in_stock,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except search.SearchUnavailable:
        raise HTTPException(503, "Search is unavailable right now") from None
    names = await search.category_names(session)
    category_counts = facets.get("category_slugs", {})
    return SearchResults(
        query=q,
        items=await catalog.summaries_by_ids(session, ids),
        total=total,
        brands=[FacetValue(value=b, count=n) for b, n in sorted(facets.get("brand", {}).items())],
        categories=[
            FacetValue(value=slug, count=n)
            for slug, n in sorted(category_counts.items(), key=lambda kv: -kv[1])
            if slug in names
        ],
    )


# ---------- placeholder product images (no real photos in this project) ----------

PALETTE = ["#4f46e5", "#0891b2", "#059669", "#d97706", "#db2777", "#7c3aed", "#dc2626", "#2563eb"]


@router.get("/images/placeholder/{sku}/{number}.svg", include_in_schema=False)
async def placeholder_image(sku: str, number: int, session: Session):
    name = await session.scalar(select(Product.name).where(Product.sku == sku))
    if name is None:
        raise HTTPException(404, "Image not found")
    digest = int(hashlib.sha256(f"{sku}/{number}".encode()).hexdigest(), 16)
    colour = PALETTE[digest % len(PALETTE)]
    initials = "".join(word[0] for word in name.split()[:2]).upper()
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" role="img">
<title>{escape(name)}</title>
<rect width="600" height="600" fill="{colour}"/>
<circle cx="{150 + digest % 300}" cy="{150 + (digest >> 8) % 300}" r="220" fill="#fff" opacity="0.08"/>
<text x="300" y="330" font-family="system-ui,sans-serif" font-size="150" font-weight="700"
 fill="#fff" text-anchor="middle">{escape(initials)}</text>
<text x="300" y="560" font-family="system-ui,sans-serif" font-size="28" fill="#fff"
 opacity="0.8" text-anchor="middle">View {number}</text>
</svg>"""
    return Response(
        svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"}
    )
