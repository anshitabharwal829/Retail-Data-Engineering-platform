from redis.asyncio import Redis

from app.config import settings

redis_client = Redis.from_url(settings.redis_url, socket_timeout=2, decode_responses=True)
