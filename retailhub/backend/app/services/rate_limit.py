"""Rate limits kept in Redis, to slow down password guessing and scripted abuse.

Fixed windows: the first hit creates a counter that expires after the window, and
every hit adds one. Over the limit the API answers 429 with Retry-After (seconds
until the window ends). If Redis is down the request is allowed: availability beats
the limit, and the limits are a defence in depth, not the only one (bcrypt is slow,
and checkout is idempotent).

Limits:
- login: 10 failed attempts per email per 15 minutes (a success resets it), and 30
  attempts per IP per 15 minutes whatever the email
- register: 5 accounts per IP per hour
- forgot-password: 5 per IP per 15 minutes
- checkout: 10 orders per user per minute
"""

import logging
from contextlib import suppress
from dataclasses import dataclass

from fastapi import HTTPException, Request
from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import redis_client

logger = logging.getLogger("uvicorn.error")
PREFIX = "rate:"


@dataclass(frozen=True)
class Limit:
    name: str
    times: int
    seconds: int


LOGIN_FAILURES = Limit("login-failed", 10, 15 * 60)
LOGIN_PER_IP = Limit("login-ip", 30, 15 * 60)
REGISTER_PER_IP = Limit("register-ip", 5, 60 * 60)
FORGOT_PER_IP = Limit("forgot-ip", 5, 15 * 60)
CHECKOUT_PER_USER = Limit("checkout-user", 10, 60)


def client_ip(request: Request) -> str:
    """The caller's address. Behind N trusted proxies (the Vite dev server, a load
    balancer) it is the Nth address from the right of X-Forwarded-For; the left part
    is written by the client and cannot be trusted."""
    hops = settings.trusted_proxy_hops
    if hops > 0:
        forwarded = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",") if part.strip()]
        if len(forwarded) >= hops:
            return forwarded[-hops]
    return request.client.host if request.client else "unknown"


def _key(limit: Limit, subject: str) -> str:
    return f"{PREFIX}{limit.name}:{subject.lower()}"


def _blocked(limit: Limit, retry_after: int) -> HTTPException:
    return HTTPException(
        429,
        f"Too many attempts. Try again in {max(1, round(retry_after / 60))} minute(s)."
        if retry_after >= 60 else f"Too many attempts. Try again in {max(1, retry_after)} seconds.",
        headers={"Retry-After": str(max(1, retry_after))},
    )


async def hit(limit: Limit, subject: str) -> None:
    """Count one attempt; raise 429 if this one is over the limit."""
    key = _key(limit, subject)
    try:
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, limit.seconds, nx=True)
            pipe.ttl(key)
            count, _, ttl = await pipe.execute()
    except RedisError:
        logger.warning("rate limit %s skipped: Redis unavailable", limit.name)
        return
    if count > limit.times:
        raise _blocked(limit, ttl if ttl > 0 else limit.seconds)


async def check(limit: Limit, subject: str) -> None:
    """Raise 429 if the limit is already used up, without counting this request."""
    key = _key(limit, subject)
    try:
        count = int(await redis_client.get(key) or 0)
        ttl = await redis_client.ttl(key) if count >= limit.times else 0
    except RedisError:
        return
    if count >= limit.times:
        raise _blocked(limit, ttl if ttl > 0 else limit.seconds)


async def reset(limit: Limit, subject: str) -> None:
    with suppress(RedisError):
        await redis_client.delete(_key(limit, subject))
