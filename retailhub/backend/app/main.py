import logging

from fastapi import Depends, FastAPI, HTTPException
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session

logger = logging.getLogger("uvicorn.error")
redis_client = Redis.from_url(settings.redis_url, socket_timeout=2)

app = FastAPI(title="RetailHub API", version="0.1.0")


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
