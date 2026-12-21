import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from src.config.database import get_db
from src.main import create_app
from src.models.user import User
from src.utils.error import TooManyRequestsError
from src.utils.otp import compute_otp_hmac, generate_and_store_otp, verify_otp


@pytest.fixture
def verify_client():
    """Create a TestClient with overridden get_db dependency."""
    app = create_app()
    mock_session = MagicMock()

    async def override_get_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db

    with (
        patch("src.main.DatabaseClient.get_instance", new_callable=AsyncMock),
        patch("src.main.DatabaseClient.close", new_callable=AsyncMock),
        patch("src.main.RedisClient.get_instance", new_callable=AsyncMock),
        patch("src.main.RedisClient.close", new_callable=AsyncMock),
        TestClient(app) as client,
    ):
        yield client, mock_session


@pytest.mark.asyncio
async def test_generate_and_store_otp_rate_limit_exceeded():
    """Verify hourly rate limit raises TooManyRequestsError after rateMax."""
    mock_redis = MagicMock()
    mock_redis.get = AsyncMock(return_value="5")

    with patch("src.utils.otp.RedisClient.get_instance", AsyncMock(return_value=mock_redis)):
        with pytest.raises(TooManyRequestsError, match="Too many OTP requests"):
            await generate_and_store_otp({"email": "piyush@example.com"})


@pytest.mark.asyncio
async def test_verify_otp_match_cleans_up_redis_and_returns_meta():
    """Verify matching OTP deletes session, attempts, and rate keys and returns meta."""
    meta = {
        "first_name": "Piyush",
        "last_name": "Singh",
        "email": "piyush@example.com",
        "password_hash": "hashed",
    }
    session_payload = json.dumps({
        "hashed_otp": compute_otp_hmac("piyush@example.com", "123456"),
        "meta": meta,
    })

    mock_redis = MagicMock()
    mock_redis.get = AsyncMock(side_effect=[session_payload, None])
    mock_redis.delete = AsyncMock()

    with patch("src.utils.otp.RedisClient.get_instance", AsyncMock(return_value=mock_redis)):
        result = await verify_otp("123456", "session-abc")

    assert result == meta
    mock_redis.delete.assert_awaited_once_with(
        "otp:session:session-abc",
        "otp:attempts:session-abc",
        "otp:rate:piyush@example.com",
    )


@pytest.mark.asyncio
async def test_verify_otp_mismatch_increments_attempts_and_returns_none():
    """Verify wrong OTP increments attempt counter with TTL and returns None."""
    meta = {"email": "piyush@example.com"}
    session_payload = json.dumps({
        "hashed_otp": compute_otp_hmac("piyush@example.com", "123456"),
        "meta": meta,
    })

    mock_redis = MagicMock()
    mock_redis.get = AsyncMock(side_effect=[session_payload, "1"])
    mock_redis.incr = AsyncMock(return_value=2)
    mock_redis.expire = AsyncMock()

    with patch("src.utils.otp.RedisClient.get_instance", AsyncMock(return_value=mock_redis)):
        result = await verify_otp("999999", "session-abc")

    assert result is None
    mock_redis.incr.assert_awaited_once_with("otp:attempts:session-abc")
    mock_redis.expire.assert_awaited_once_with("otp:attempts:session-abc", 300)


@pytest.mark.asyncio
async def test_verify_otp_attempts_exceeded_raises_429():
    """Verify exceeding attemptMax raises TooManyRequestsError."""
    session_payload = json.dumps({
        "hashed_otp": compute_otp_hmac("piyush@example.com", "123456"),
        "meta": {"email": "piyush@example.com"},
    })

    mock_redis = MagicMock()
    mock_redis.get = AsyncMock(side_effect=[session_payload, "5"])

    with patch("src.utils.otp.RedisClient.get_instance", AsyncMock(return_value=mock_redis)):
        with pytest.raises(TooManyRequestsError, match="Too many invalid OTP attempts"):
            await verify_otp("123456", "session-abc")


def test_verify_otp_endpoint_missing_cookie_returns_400(verify_client):
    """Verify missing otpSession cookie returns 400 BadRequestError."""
    client, _ = verify_client
    response = client.post("/api/v1/auth/verify-otp", json={"otp": "123456"})

    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "MISSING_OTP_SESSION"


def test_verify_otp_endpoint_invalid_otp_returns_400(verify_client):
    """Verify invalid or expired OTP returns 400 INVALID_OTP."""
    client, _ = verify_client

    with patch("src.services.auth_service.verify_otp_token", AsyncMock(return_value=None)):
        client.cookies.set("otpSession", "session-xyz")
        response = client.post("/api/v1/auth/verify-otp", json={"otp": "123456"})

    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INVALID_OTP"


def test_verify_otp_endpoint_success_creates_user_and_returns_201(verify_client):
    """Verify valid OTP creates verified user, sends welcome email, clears cookie, and returns 201."""
    client, _ = verify_client
    meta = {
        "first_name": "Piyush",
        "last_name": "Singh",
        "email": "piyush@example.com",
        "password_hash": "$2b$12$hashed",
    }
    created_user = User(
        id="user-uuid-123",
        first_name="Piyush",
        last_name="Singh",
        email="piyush@example.com",
        password_hash="$2b$12$hashed",
        email_verified=True,
        created_at=datetime.now(timezone.utc),
    )

    with (
        patch("src.services.auth_service.verify_otp_token", AsyncMock(return_value=meta)),
        patch("src.services.auth_service.UserRepository.get_by_email", AsyncMock(return_value=None)),
        patch("src.services.auth_service.UserRepository.create_user", AsyncMock(return_value=created_user)),
        patch("src.services.auth_service.verify_otp_email", AsyncMock(return_value=True)) as mock_welcome,
    ):
        client.cookies.set("otpSession", "session-xyz")
        response = client.post("/api/v1/auth/verify-otp", json={"otp": "123456"})

    assert response.status_code == 201
    data = response.json()
    assert data["success"] is True
    assert data["message"] == "Account verified and created successfully"
    assert data["user"]["id"] == "user-uuid-123"
    assert data["user"]["email"] == "piyush@example.com"
    assert data["user"]["emailVerified"] is True
    assert "passwordHash" not in data["user"]
    assert "password_hash" not in data["user"]

    mock_welcome.assert_awaited_once_with(to_email="piyush@example.com", user_name="Piyush")
