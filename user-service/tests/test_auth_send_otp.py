import json
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from src.config.database import get_db
from src.main import create_app
from src.models.user import User
from src.utils.otp import compute_otp_hmac, generate_otp
from src.utils.security import hash_password, verify_password


@pytest.fixture
def auth_client():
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


def test_security_helpers():
    """Verify bcrypt password hashing and HMAC-SHA256 OTP hashing helpers."""
    hashed = hash_password("StrongPass123!")
    assert hashed != "StrongPass123!"
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass!", hashed) is False

    otp = generate_otp(6)
    assert len(otp) == 6
    assert otp.isdigit()
    digest1 = compute_otp_hmac("Piyush@Example.com", otp)
    digest2 = compute_otp_hmac("piyush@example.com", otp)
    assert digest1 == digest2
    assert digest1 != otp


def test_send_otp_success_sets_cookie_and_stores_redis_session(auth_client):
    """Verify /api/v1/auth/send-otp stores Redis session, sends email, and sets HttpOnly cookie."""
    client, _ = auth_client
    mock_redis = MagicMock()
    mock_redis.get = AsyncMock(return_value=None)
    mock_redis.setex = AsyncMock()
    mock_redis.incr = AsyncMock(return_value=1)
    mock_redis.expire = AsyncMock()

    with (
        patch("src.services.auth_service.UserRepository.get_by_email", AsyncMock(return_value=None)),
        patch("src.utils.otp.RedisClient.get_instance", AsyncMock(return_value=mock_redis)),
        patch("src.services.auth_service.send_otp_email", AsyncMock(return_value=True)) as mock_send_email,
    ):
        response = client.post(
            "/api/v1/auth/send-otp",
            json={
                "firstName": "Piyush",
                "lastName": "Singh",
                "email": "Piyush@Example.com",
                "password": "Password123!",
                "confirmPassword": "Password123!",
            },
        )

    assert response.status_code == 200
    assert response.json() == {"success": True, "message": "OTP sent successfully"}

    # Verify cookie attributes
    set_cookie = response.headers.get("set-cookie", "")
    assert "otpSession=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=strict" in set_cookie
    assert "Max-Age=300" in set_cookie

    # Verify Redis session payload
    mock_redis.setex.assert_awaited_once()
    redis_key, ttl, raw_payload = mock_redis.setex.call_args.args
    assert redis_key.startswith("otp:session:")
    assert ttl == 300
    stored = json.loads(raw_payload)
    assert "hashed_otp" in stored
    assert stored["meta"]["email"] == "piyush@example.com"
    assert stored["meta"]["first_name"] == "Piyush"
    assert stored["meta"]["password_hash"] != "Password123!"

    # Verify rate key incremented and TTL set
    mock_redis.incr.assert_awaited_once_with("otp:rate:piyush@example.com")
    mock_redis.expire.assert_awaited_once_with("otp:rate:piyush@example.com", 3600)

    # Verify OTP email dispatched
    mock_send_email.assert_awaited_once()
    assert mock_send_email.call_args.kwargs["to_email"] == "piyush@example.com"


def test_send_otp_password_mismatch_returns_422(auth_client):
    """Verify mismatched password and confirmPassword returns 422 validation error."""
    client, _ = auth_client
    response = client.post(
        "/api/v1/auth/send-otp",
        json={
            "firstName": "Piyush",
            "lastName": "Singh",
            "email": "piyush@example.com",
            "password": "Password123!",
            "confirmPassword": "DifferentPassword123!",
        },
    )

    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_send_otp_duplicate_email_returns_409(auth_client):
    """Verify existing user email returns 409 ConflictError."""
    client, _ = auth_client
    existing_user = User(first_name="Piyush", last_name="Singh", email="piyush@example.com")

    with patch("src.services.auth_service.UserRepository.get_by_email", AsyncMock(return_value=existing_user)):
        response = client.post(
            "/api/v1/auth/send-otp",
            json={
                "firstName": "Piyush",
                "lastName": "Singh",
                "email": "piyush@example.com",
                "password": "Password123!",
                "confirmPassword": "Password123!",
            },
        )

    assert response.status_code == 409
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "USER_ALREADY_EXISTS"
