import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.redis_client import redis_client
from app.routers import (
    account,
    admin_analytics,
    admin_coupons,
    admin_customers,
    admin_orders,
    admin_products,
    analytics,
    auth,
    cart,
    catalog,
    events,
    notifications,
    orders,
    reviews,
    users,
    wishlist,
)
from app.security_headers import add_security_headers
from app.services import abandoned_carts
from app.services.admin_catalog import AdminCatalogError
from app.services.carts import CartError
from app.services.orders import CheckoutError
from app.services.reviews import ReviewError
from app.services.wishlist import WishlistError

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Background work that runs while the API is up: the abandoned-cart sweep."""
    task = asyncio.create_task(abandoned_carts.sweep_forever()) if settings.abandoned_cart_sweep else None
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="RetailHub API", version="0.1.0", lifespan=lifespan)
add_security_headers(app)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(catalog.router)
app.include_router(cart.router)
app.exception_handler(CartError)(cart.cart_error_handler)
app.include_router(account.router)
app.include_router(orders.router)
app.include_router(admin_orders.router)
app.exception_handler(CheckoutError)(orders.checkout_error_handler)
app.include_router(reviews.router)
app.include_router(wishlist.router)
app.include_router(notifications.router)


async def _service_error(_: Request, error: ReviewError | WishlistError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content={"detail": error.message})


app.exception_handler(ReviewError)(_service_error)
app.exception_handler(WishlistError)(_service_error)
app.include_router(admin_products.router)
app.exception_handler(AdminCatalogError)(admin_products.admin_catalog_error_handler)
app.include_router(admin_customers.router)
app.include_router(admin_coupons.router)
app.include_router(admin_analytics.router)
app.include_router(analytics.router)
app.include_router(events.router)


@app.get("/api/v1/health")
async def health() -> dict[str, str]:
    """Is the process up?"""
    return {"status": "ok"}


@app.get("/api/v1/ready")
async def ready(session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    """Can the app reach the services it depends on?"""
    try:
        await session.execute(text("SELECT 1"))
        await redis_client.ping()
    except Exception:
        logger.exception("readiness check failed")
        raise HTTPException(status_code=503, detail="dependency unavailable") from None
    return {"status": "ready"}
