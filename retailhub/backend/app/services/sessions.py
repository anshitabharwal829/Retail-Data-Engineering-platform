"""Refresh and password-reset tokens, kept in Redis so they can be revoked."""

from typing import cast

from app.config import settings
from app.redis_client import redis_client
from app.services.security import new_opaque_token, token_digest

RESET_TTL_SECONDS = 30 * 60


def _refresh_ttl() -> int:
    return settings.refresh_token_days * 24 * 60 * 60


async def create_refresh_token(user_id: int) -> str:
    token = new_opaque_token()
    digest = token_digest(token)
    async with redis_client.pipeline() as pipe:
        pipe.set(f"refresh:{digest}", user_id, ex=_refresh_ttl())
        pipe.sadd(f"user_refresh:{user_id}", digest)
        pipe.expire(f"user_refresh:{user_id}", _refresh_ttl())
        await pipe.execute()
    return token


async def consume_refresh_token(token: str) -> int | None:
    """Single use: GETDEL means two requests cannot both redeem the same token."""
    digest = token_digest(token)
    user_id = await redis_client.getdel(f"refresh:{digest}")
    if user_id is None:
        return None
    await redis_client.srem(f"user_refresh:{int(user_id)}", digest)
    return int(user_id)


async def revoke_all(user_id: int) -> None:
    digests = cast(set[str], await redis_client.smembers(f"user_refresh:{user_id}"))  # decode_responses=True
    keys = [f"refresh:{d}" for d in digests] + [f"user_refresh:{user_id}"]
    await redis_client.delete(*keys)


async def create_reset_token(user_id: int) -> str:
    token = new_opaque_token()
    await redis_client.set(f"reset:{token_digest(token)}", user_id, ex=RESET_TTL_SECONDS)
    return token


async def consume_reset_token(token: str) -> int | None:
    user_id = await redis_client.getdel(f"reset:{token_digest(token)}")
    return None if user_id is None else int(user_id)
