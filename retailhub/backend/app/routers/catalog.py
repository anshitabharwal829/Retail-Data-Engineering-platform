import hashlib
from decimal import Decimal
from html import escape
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_optional_user
from app.models import Product, User
from app.schemas.catalog import (
    CategoryNode,
    FacetValue,
    ProductDetail,
    ProductPage,
    ProductSummary,
    SearchResults,
)
from app.services import catalog, search, tracking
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
    min_rating: Annotated[int | None, Query(ge=1, le=5)] = None,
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
            min_rating=min_rating,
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
    user: Annotated[User | None, Depends(get_optional_user)],
    q: Annotated[str, Query(max_length=200)] = "",
    category: str | None = None,
    brand: Annotated[list[str], Query()] = [],  # noqa: B006
    min_price: Price = None,
    max_price: Price = None,
    in_stock: bool = False,
    min_rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    sort: Sort | None = None,
    limit: Annotated[int, Query(ge=1, le=60)] = 24,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
    suggest: bool = False,  # type-ahead suggestions: not logged
    x_session_id: Annotated[str | None, Header()] = None,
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
            min_rating=min_rating,
            limit=limit,
            offset=offset,
        )
    except search.SearchUnavailable:
        raise HTTPException(503, "Search is unavailable right now") from None
    names = await search.category_names(session)
    category_counts = facets.get("category_slugs", {})
    search_id = None
    if not suggest and offset == 0:  # a new search or new filters; later pages are the same search
        filters = {
            "category": category, "brand": brand or None, "min_price": str(min_price) if min_price is not None else None,
            "max_price": str(max_price) if max_price is not None else None, "in_stock": in_stock or None,
            "min_rating": min_rating, "sort": sort,
        }
        entry = await tracking.log_search(
            session, user_id=user.id if user else None, session_id=tracking.clean_session_id(x_session_id),
            query=q, filters={k: v for k, v in filters.items() if v is not None}, results_count=total,
        )
        await session.commit()
        search_id = entry.id
    return SearchResults(
        query=q,
        search_id=search_id,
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

# (backdrop light, backdrop deeper, tile from, tile to): soft studio colours in step with the indigo brand
PALETTE = [
    ("#eef2ff", "#e0e7ff", "#6366f1", "#3730a3"),
    ("#ecfeff", "#cffafe", "#06b6d4", "#0e7490"),
    ("#ecfdf5", "#d1fae5", "#10b981", "#047857"),
    ("#fffbeb", "#fde68a", "#f59e0b", "#b45309"),
    ("#fdf2f8", "#fbcfe8", "#ec4899", "#be185d"),
    ("#f5f3ff", "#ddd6fe", "#8b5cf6", "#6d28d9"),
    ("#fff7ed", "#fed7aa", "#f97316", "#c2410c"),
    ("#f0f9ff", "#bae6fd", "#0ea5e9", "#0369a1"),
]


@router.get("/images/placeholder/{sku}/{number}.svg", include_in_schema=False)
async def placeholder_image(sku: str, number: int, session: Session):
    name = await session.scalar(select(Product.name).where(Product.sku == sku))
    if name is None:
        raise HTTPException(404, "Image not found")
    # One colour family per product, so every view of it matches; the angle changes per view
    digest = int(hashlib.sha256(sku.encode()).hexdigest(), 16)
    light, deep, tile_from, tile_to = PALETTE[digest % len(PALETTE)]
    tilt = (-8, 6, -3, 10)[number % 4]
    initials = escape("".join(word[0] for word in name.split()[:2]).upper())
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" role="img">
<title>{escape(name)}</title>
<defs>
<radialGradient id="bg" cx="50%" cy="38%" r="75%"><stop offset="0" stop-color="#fff"/>\
<stop offset="0.55" stop-color="{light}"/><stop offset="1" stop-color="{deep}"/></radialGradient>
<linearGradient id="tile" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{tile_from}"/>\
<stop offset="1" stop-color="{tile_to}"/></linearGradient>
<linearGradient id="shine" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0.35"/>\
<stop offset="0.5" stop-color="#fff" stop-opacity="0"/></linearGradient>
<filter id="blur"><feGaussianBlur stdDeviation="14"/></filter>
</defs>
<rect width="600" height="600" fill="url(#bg)"/>
<circle cx="{120 + digest % 360}" cy="{110 + (digest >> 9) % 120}" r="150" fill="{deep}" opacity="0.45"/>
<ellipse cx="300" cy="470" rx="150" ry="22" fill="#0f172a" opacity="0.18" filter="url(#blur)"/>
<g transform="rotate({tilt} 300 300)">
<rect x="170" y="150" width="260" height="300" rx="44" fill="url(#tile)"/>
<rect x="170" y="150" width="260" height="300" rx="44" fill="url(#shine)"/>
<text x="300" y="335" font-family="Inter,system-ui,sans-serif" font-size="110" font-weight="800"
 fill="#fff" text-anchor="middle" letter-spacing="-4">{initials}</text>
</g>
</svg>"""
    return Response(
        svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"}
    )
