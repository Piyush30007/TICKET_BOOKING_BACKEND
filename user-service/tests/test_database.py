from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from sqlalchemy.exc import OperationalError

from src.config.database import DatabaseClient, get_db


@pytest.fixture(autouse=True)
def reset_database_singleton():
    """Ensure DatabaseClient singleton state is clean before and after each test."""
    DatabaseClient._instance = None
    DatabaseClient._lock = None
    yield
    DatabaseClient._instance = None
    DatabaseClient._lock = None


def _make_mock_engine(fail_exc: Exception | None = None) -> MagicMock:
    """Create a mock AsyncEngine whose connect() context manager succeeds or raises."""
    mock_conn = MagicMock()
    if fail_exc is not None:
        mock_conn.execute = AsyncMock(side_effect=fail_exc)
    else:
        mock_conn.execute = AsyncMock(return_value=MagicMock())

    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)

    mock_engine = MagicMock()
    mock_engine.connect = MagicMock(return_value=mock_ctx)
    mock_engine.dispose = AsyncMock()
    return mock_engine


def test_direct_instantiation_blocked():
    """Verify private constructor prevents direct DatabaseClient() calls."""
    with pytest.raises(RuntimeError, match="Direct instantiation of DatabaseClient is not allowed"):
        DatabaseClient()


@pytest.mark.asyncio
async def test_get_instance_returns_singleton():
    """Verify multiple get_instance() calls return the exact same DatabaseClient."""
    mock_engine = _make_mock_engine()

    with patch("src.config.database.create_async_engine", return_value=mock_engine) as mock_create:
        first = await DatabaseClient.get_instance()
        second = await DatabaseClient.get_instance()

        assert first is second
        assert first.engine is mock_engine
        assert mock_create.call_count == 1


@pytest.mark.asyncio
async def test_retry_strategy_succeeds_within_limit():
    """Verify DatabaseClient retries up to db_max_retries and succeeds if a later attempt connects."""
    err = OperationalError("SELECT 1", {}, Exception("Connection refused"))
    failing_engine = _make_mock_engine(fail_exc=err)
    healthy_engine = _make_mock_engine()

    mock_settings = MagicMock(
        database_url="postgresql+asyncpg://postgres:postgres@localhost:5432/user_db",
        db_pool_size=10,
        db_max_overflow=20,
        db_echo=False,
        db_max_retries=3,
        db_retry_delay=0.0,
    )

    with (
        patch("src.config.database.get_settings", return_value=mock_settings),
        patch(
            "src.config.database.create_async_engine",
            side_effect=[failing_engine, failing_engine, healthy_engine],
        ) as mock_create,
    ):
        db = await DatabaseClient.get_instance()

        assert db.engine is healthy_engine
        assert mock_create.call_count == 3
        assert failing_engine.dispose.await_count == 2


@pytest.mark.asyncio
async def test_retry_strategy_fails_after_max_attempts():
    """Verify DatabaseClient stops after db_max_retries and raises ConnectionError."""
    err = OperationalError("SELECT 1", {}, Exception("Connection refused"))
    failing_engine = _make_mock_engine(fail_exc=err)

    mock_settings = MagicMock(
        database_url="postgresql+asyncpg://postgres:postgres@localhost:5432/user_db",
        db_pool_size=10,
        db_max_overflow=20,
        db_echo=False,
        db_max_retries=3,
        db_retry_delay=0.0,
    )

    with (
        patch("src.config.database.get_settings", return_value=mock_settings),
        patch("src.config.database.create_async_engine", return_value=failing_engine) as mock_create,
    ):
        with pytest.raises(ConnectionError, match="Could not connect to PostgreSQL after 3 attempts"):
            await DatabaseClient.get_instance()

        assert mock_create.call_count == 3
        assert failing_engine.dispose.await_count == 3


@pytest.mark.asyncio
async def test_close_disposes_engine_and_resets_singleton():
    """Verify close() disposes the engine and resets the singleton instance."""
    mock_engine = _make_mock_engine()

    with patch("src.config.database.create_async_engine", return_value=mock_engine):
        await DatabaseClient.get_instance()
        await DatabaseClient.close()

        assert mock_engine.dispose.await_count == 1
        assert DatabaseClient._instance is None


@pytest.mark.asyncio
async def test_get_db_commits_and_rolls_back():
    """Verify get_db dependency commits on success and rolls back on error."""
    mock_session = MagicMock()
    mock_session.commit = AsyncMock()
    mock_session.rollback = AsyncMock()

    mock_session_ctx = MagicMock()
    mock_session_ctx.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session_ctx.__aexit__ = AsyncMock(return_value=False)

    mock_db = MagicMock()
    mock_db.session_factory = MagicMock(return_value=mock_session_ctx)

    with patch("src.config.database.DatabaseClient.get_instance", AsyncMock(return_value=mock_db)):
        # Success path
        gen = get_db()
        session = await anext(gen)
        assert session is mock_session
        with pytest.raises(StopAsyncIteration):
            await anext(gen)
        assert mock_session.commit.await_count == 1
        assert mock_session.rollback.await_count == 0

        # Error path
        mock_session.commit.reset_mock()
        gen_err = get_db()
        await anext(gen_err)
        with pytest.raises(ValueError):
            await gen_err.athrow(ValueError("boom"))
        assert mock_session.rollback.await_count == 1
        assert mock_session.commit.await_count == 0
