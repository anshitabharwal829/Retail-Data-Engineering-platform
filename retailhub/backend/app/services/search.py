"""Product search with Meilisearch.

Meilisearch only ranks: it returns product ids, and prices and stock are then
read from MySQL, so a search result never shows an out-of-date price.
"""

import asyncio
import logging
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from app.config import settings
from app.models import Category, Product, ProductVariant
from app.services import pricing
from app.services.catalog import active_categories, ancestors


class SearchUnavailable(Exception):
    pass


logger = logging.getLogger("uvicorn.error")


INDEX_SETTINGS = {
    "searchableAttributes": ["name", "brand", "category_names", "tags", "short_description", "description"],
    "filterableAttributes": ["category_slugs", "brand", "price", "in_stock", "rating"],
    "sortableAttributes": ["price", "created_at", "rating"],
    "faceting": {"maxValuesPerFacet": 50},
}


def _client() -> httpx.AsyncClient:
    headers = {"Authorization": f"Bearer {settings.meili_master_key}"}
    return httpx.AsyncClient(base_url=settings.meili_url, headers=headers, timeout=5)


def quote(value: str) -> str:
    """Meilisearch filter strings need quotes and backslashes escaped."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


async def _wait(client: httpx.AsyncClient, task: dict[str, Any]) -> None:
    for _ in range(300):
        state = (await client.get(f"/tasks/{task['taskUid']}")).json()
        if state["status"] == "succeeded":
            return
        if state["status"] in ("failed", "canceled"):
            raise RuntimeError(f"Meilisearch task failed: {state.get('error')}")
        await asyncio.sleep(0.1)
    raise TimeoutError("Meilisearch task did not finish")


async def build_documents(session: AsyncSession, ids: list[int] | None = None) -> list[dict[str, Any]]:
    now = pricing.utc_now()
    categories = await active_categories(session)
    active_ids = {c.id for c in categories}
    query = select(Product).options(raiseload(Product.images)).where(Product.is_active)
    if ids is not None:
        query = query.where(Product.id.in_(ids))
    products = await session.scalars(query)
    docs = []
    for p in products:
        if p.category_id not in active_ids:
            continue
        path = ancestors(categories, p.category_id)
        docs.append(
            {
                "id": p.id,
                "name": p.name,
                "brand": p.brand,
                "category_names": [c.name for c in path],
                "category_slugs": [c.slug for c in path],
                "tags": p.tags or [],
                "short_description": p.short_description,
                "description": p.description,
                "price": float(pricing.current_price(p, None, now)),  # filter/sort only
                "in_stock": any(_sellable(v) for v in p.variants),
                "created_at": int(p.created_at.timestamp()),
                "rating": float(p.rating_average or 0),  # sort only
            }
        )
    return docs


def _sellable(variant: ProductVariant) -> bool:
    return variant.is_active and variant.stock_quantity > 0


async def _task(client: httpx.AsyncClient, response: httpx.Response, ok_codes=()) -> None:
    task = response.json()
    if response.status_code >= 400:
        raise RuntimeError(f"Meilisearch error: {task}")
    try:
        await _wait(client, task)
    except RuntimeError as error:
        if not any(code in str(error) for code in ok_codes):
            raise


async def reindex(session: AsyncSession) -> int:
    """Build a fresh index, then swap it in, so searches never see a half-built index."""
    docs = await build_documents(session)
    live, staging = settings.meili_index, f"{settings.meili_index}_staging"
    async with _client() as client:
        await _task(client, await client.delete(f"/indexes/{staging}"), ok_codes=("index_not_found",))
        await _task(client, await client.post("/indexes", json={"uid": staging, "primaryKey": "id"}))
        await _task(client, await client.patch(f"/indexes/{staging}/settings", json=INDEX_SETTINGS))
        if docs:
            await _task(client, await client.post(f"/indexes/{staging}/documents", json=docs))
        await _task(
            client,
            await client.post("/indexes", json={"uid": live, "primaryKey": "id"}),
            ok_codes=("index_already_exists",),
        )
        await _task(client, await client.post("/swap-indexes", json=[{"indexes": [live, staging]}]))
        await _task(client, await client.delete(f"/indexes/{staging}"))  # now holds the old data
    return len(docs)


async def search(
    *,
    q: str,
    category_slug: str | None,
    brands: list[str],
    min_price: float | None,
    max_price: float | None,
    in_stock: bool,
    sort: str | None,
    min_rating: int | None = None,
    limit: int,
    offset: int,
) -> tuple[list[int], int, dict[str, dict[str, int]]]:
    filters: list[Any] = []
    if category_slug:
        filters.append(f"category_slugs = {quote(category_slug)}")
    if brands:
        filters.append([f"brand = {quote(b)}" for b in brands])  # inner list = OR
    if min_price is not None:
        filters.append(f"price >= {min_price}")
    if max_price is not None:
        filters.append(f"price <= {max_price}")
    if in_stock:
        filters.append("in_stock = true")
    if min_rating:
        filters.append(f"rating >= {int(min_rating)}")
    body: dict[str, Any] = {
        "q": q,
        "limit": limit,
        "offset": offset,
        "filter": filters,
        "facets": ["brand", "category_slugs"],
        "attributesToRetrieve": ["id"],
    }
    if sort == "price_asc":
        body["sort"] = ["price:asc"]
    elif sort == "price_desc":
        body["sort"] = ["price:desc"]
    elif sort == "newest":
        body["sort"] = ["created_at:desc"]
    elif sort == "rating":
        body["sort"] = ["rating:desc"]
    try:
        async with _client() as client:
            response = await client.post(f"/indexes/{settings.meili_index}/search", json=body)
    except httpx.HTTPError as error:
        raise SearchUnavailable("search service unreachable") from error
    if response.status_code != 200:
        raise SearchUnavailable(response.json().get("message", "search failed"))
    data = response.json()
    ids = [hit["id"] for hit in data["hits"]]
    return ids, data.get("estimatedTotalHits", len(ids)), data.get("facetDistribution", {})


async def category_names(session: AsyncSession) -> dict[str, str]:
    rows = await session.execute(select(Category.slug, Category.name))
    return dict(rows.all())


async def update_rating(product_id: int, rating: float) -> None:
    """Best effort after a review. If Meilisearch is down, `commands.reindex_search` repairs it later."""
    try:
        async with _client() as client:
            response = await client.put(
                f"/indexes/{settings.meili_index}/documents", json=[{"id": product_id, "rating": rating}]
            )
            response.raise_for_status()
    except httpx.HTTPError:
        logger.warning("could not update search rating for product %s", product_id, exc_info=True)


async def sync_products(session: AsyncSession, ids: list[int]) -> None:
    """After an admin edit: upsert the products that are listed, remove the ones that are not.
    Best effort, like update_rating: `commands.reindex_search` repairs anything missed."""
    docs = await build_documents(session, ids)
    gone = sorted(set(ids) - {d["id"] for d in docs})
    try:
        async with _client() as client:
            if docs:
                (await client.put(f"/indexes/{settings.meili_index}/documents", json=docs)).raise_for_status()
            if gone:
                (await client.post(f"/indexes/{settings.meili_index}/documents/delete-batch", json=gone)).raise_for_status()
    except httpx.HTTPError:
        logger.warning("could not sync products %s to search", ids, exc_info=True)
