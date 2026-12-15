import logging
from urllib.parse import urlparse

import redis
from redis.backoff import ExponentialBackoff
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from redis.retry import Retry

from app.core.config import settings

logger = logging.getLogger("tarang")


def get_redis_url() -> str:
    """Return normalized REDIS_URL and warn safely if Upstash is configured without TLS."""
    url = settings.REDIS_URL.strip()
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme == "redis" and hostname.endswith("upstash.io"):
        logger.warning(
            "REDIS_URL uses plaintext 'redis://' for Upstash host '%s'; Upstash requires TLS ('rediss://').",
            hostname,
        )
    return url


# Create a connection pool for Redis with health checks and transient retries
# for managed TLS providers (e.g. Upstash) and Render Free sleep/wake cycles.
pool = redis.ConnectionPool.from_url(
    get_redis_url(),
    decode_responses=True,
    max_connections=20,
    health_check_interval=30,
    socket_connect_timeout=5,
    socket_timeout=5,
    socket_keepalive=True,
    retry_on_timeout=True,
    retry=Retry(ExponentialBackoff(cap=1.0, base=0.1), 2),
    retry_on_error=[RedisConnectionError, RedisTimeoutError],
)


def get_redis_client() -> redis.Redis:
    return redis.Redis(connection_pool=pool)


def close_redis_pool() -> None:
    pool.disconnect()


def get_redis():
    client = get_redis_client()
    try:
        yield client
    finally:
        client.close()
