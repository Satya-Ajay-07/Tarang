import logging

import pytest
import redis
from redis.asyncio.connection import SSLConnection as AsyncSSLConnection
from redis.connection import SSLConnection

from app.core import redis as redis_core
from app.services.connection import ConnectionManager


def test_get_redis_url_warns_safely_on_plaintext_upstash(monkeypatch, caplog):
    secret_pw = "super-secret-password"
    monkeypatch.setattr(
        redis_core.settings,
        "REDIS_URL",
        f"  redis://default:{secret_pw}@example-12345.upstash.io:6379  ",
    )

    with caplog.at_level(logging.WARNING, logger="tarang"):
        normalized = redis_core.get_redis_url()

    assert normalized == f"redis://default:{secret_pw}@example-12345.upstash.io:6379"
    assert "rediss://" in caplog.text
    assert "example-12345.upstash.io" in caplog.text
    assert secret_pw not in caplog.text


def test_get_redis_url_does_not_warn_for_tls_upstash(monkeypatch, caplog):
    monkeypatch.setattr(
        redis_core.settings,
        "REDIS_URL",
        "rediss://default:secret@example-12345.upstash.io:6379",
    )

    with caplog.at_level(logging.WARNING, logger="tarang"):
        normalized = redis_core.get_redis_url()

    assert normalized.startswith("rediss://")
    assert caplog.text == ""


def test_redis_pool_uses_tls_and_resilience_options():
    pool = redis.ConnectionPool.from_url(
        "rediss://default:secret@example.upstash.io:6379",
        decode_responses=True,
        max_connections=20,
        health_check_interval=30,
        socket_connect_timeout=5,
        socket_timeout=5,
        socket_keepalive=True,
        retry_on_timeout=True,
    )
    try:
        assert pool.connection_class is SSLConnection
        assert pool.connection_kwargs["health_check_interval"] == 30
        assert pool.connection_kwargs["socket_keepalive"] is True
        assert pool.connection_kwargs["retry_on_timeout"] is True
    finally:
        pool.disconnect()


def test_configured_redis_pool_has_health_check_and_retry():
    assert redis_core.pool.connection_kwargs["health_check_interval"] == 30
    assert redis_core.pool.connection_kwargs["socket_keepalive"] is True
    assert redis_core.pool.connection_kwargs["retry_on_timeout"] is True
    assert redis_core.pool.connection_kwargs["retry"] is not None
    assert redis_core.pool.max_connections == 20


@pytest.mark.anyio
async def test_connection_manager_async_redis_configures_tls_and_health_check(monkeypatch):
    monkeypatch.setattr(
        redis_core.settings,
        "REDIS_URL",
        "rediss://default:secret@example.upstash.io:6379",
    )
    manager = ConnectionManager()
    client = await manager._get_async_redis()
    try:
        assert client.connection_pool.connection_class is AsyncSSLConnection
        assert client.connection_pool.connection_kwargs["health_check_interval"] == 30
        assert client.connection_pool.connection_kwargs["socket_keepalive"] is True
        assert client.connection_pool.connection_kwargs["retry_on_timeout"] is True
        assert client.connection_pool.max_connections == 20
    finally:
        await manager.shutdown()
