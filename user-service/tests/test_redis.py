from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from src.config.redis import RedisClient


@pytest.fixture(autouse=True)
def reset_redis_singleton():
    """Ensure RedisClient singleton state is clean before and after each test."""
    RedisClient._instance = None
    RedisClient._lock = None
    yield
    RedisClient._instance = None
    RedisClient._lock = None


def test_direct_instantiation_blocked():
    """Verify private constructor prevents direct RedisClient() calls."""
    with pytest.raises(RuntimeError, match="Direct instantiation of RedisClient is not allowed"):
        RedisClient()


@pytest.mark.asyncio
async def test_get_instance_returns_singleton():
    """Verify multiple get_instance() calls return the exact same Redis client."""
    mock_client = MagicMock()
    mock_client.ping = AsyncMock(return_value=True)
    mock_client.aclose = AsyncMock()

    with patch("src.config.redis.aioredis.from_url", return_value=mock_client) as mock_from_url:
        first = await RedisClient.get_instance()
        second = await RedisClient.get_instance()

        assert first is second
        assert mock_from_url.call_count == 1
        assert mock_client.ping.await_count == 1


@pytest.mark.asyncio
async def test_retry_strategy_succeeds_within_limit():
    """Verify RedisClient retries up to max_retries and succeeds if a later attempt connects."""
    failing_client = MagicMock()
    failing_client.ping = AsyncMock(side_effect=RedisConnectionError("Connection refused"))
    failing_client.aclose = AsyncMock()

    healthy_client = MagicMock()
    healthy_client.ping = AsyncMock(return_value=True)
    healthy_client.aclose = AsyncMock()

    mock_settings = MagicMock(
        redis_url="redis://localhost:6379/0",
        redis_max_retries=3,
        redis_retry_delay=0.0,
        redis_socket_timeout=1.0,
    )

    with (
        patch("src.config.redis.get_settings", return_value=mock_settings),
        patch(
            "src.config.redis.aioredis.from_url",
            side_effect=[failing_client, failing_client, healthy_client],
        ) as mock_from_url,
    ):
        client = await RedisClient.get_instance()

        assert client is healthy_client
        assert mock_from_url.call_count == 3
        assert failing_client.aclose.await_count == 2


@pytest.mark.asyncio
async def test_retry_strategy_fails_after_max_attempts():
    """Verify RedisClient stops after max_retries and raises ConnectionError."""
    failing_client = MagicMock()
    failing_client.ping = AsyncMock(side_effect=RedisConnectionError("Connection refused"))
    failing_client.aclose = AsyncMock()

    mock_settings = MagicMock(
        redis_url="redis://localhost:6379/0",
        redis_max_retries=3,
        redis_retry_delay=0.0,
        redis_socket_timeout=1.0,
    )

    with (
        patch("src.config.redis.get_settings", return_value=mock_settings),
        patch("src.config.redis.aioredis.from_url", return_value=failing_client) as mock_from_url,
    ):
        with pytest.raises(ConnectionError, match="Could not connect to Redis after 3 attempts"):
            await RedisClient.get_instance()

        assert mock_from_url.call_count == 3
        assert failing_client.aclose.await_count == 3


@pytest.mark.asyncio
async def test_close_resets_singleton():
    """Verify close() closes the active client and clears the singleton instance."""
    mock_client = MagicMock()
    mock_client.ping = AsyncMock(return_value=True)
    mock_client.aclose = AsyncMock()

    with patch("src.config.redis.aioredis.from_url", return_value=mock_client):
        await RedisClient.get_instance()
        await RedisClient.close()

        assert mock_client.aclose.await_count == 1
        assert RedisClient._instance is None
