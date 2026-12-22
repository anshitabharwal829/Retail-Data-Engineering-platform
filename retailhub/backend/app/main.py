import logging

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.redis_client import redis_client
from app.routers import account, admin_orders, auth, cart, catalog, orders, users
from app.services.carts import CartError
from app.services.orders import CheckoutError

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="RetailHub API", version="0.1.0")
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(catalog.router)
app.include_router(cart.router)
app.add_exception_handler(CartError, cart.cart_error_handler)
app.include_router(account.router)
app.include_router(orders.router)
app.include_router(admin_orders.router)
app.add_exception_handler(CheckoutError, orders.checkout_error_handler)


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
