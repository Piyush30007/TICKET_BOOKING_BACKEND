import uuid
from unittest.mock import AsyncMock, patch
import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel

from src.main import create_app
from src.utils.error import BadRequestError, NotFoundError


# Helper schema for validation testing
class SamplePayload(BaseModel):
    username: str
    age: int


@pytest.fixture(scope="module")
def client() -> TestClient:
    """Create a TestClient with additional test routes for exception verification."""
    app = create_app()

    # Dedicated test router for verifying exception handlers
    test_router = APIRouter(prefix="/test-errors")

    @test_router.get("/bad-request")
    async def trigger_bad_request():
        raise BadRequestError(message="Invalid test parameter", error_code="TEST_BAD_REQUEST")

    @test_router.get("/not-found")
    async def trigger_not_found():
        raise NotFoundError(message="Test item not found", error_code="TEST_NOT_FOUND")

    @test_router.post("/validation")
    async def trigger_validation(payload: SamplePayload):
        return {"received": payload.username}

    @test_router.get("/unhandled")
    async def trigger_unhandled():
        raise RuntimeError("Secret internal failure that should not leak")

    app.include_router(test_router)

    with (
        patch("src.main.DatabaseClient.get_instance", new_callable=AsyncMock),
        patch("src.main.DatabaseClient.close", new_callable=AsyncMock),
        patch("src.main.RedisClient.get_instance", new_callable=AsyncMock),
        patch("src.main.RedisClient.close", new_callable=AsyncMock),
        TestClient(app) as test_client,
    ):
        yield test_client


def test_root_endpoint(client: TestClient):
    """Verify root endpoint returns 200 and correct service metadata."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["service"] == "user-service"
    assert data["version"] == "1.0.0"
    assert "environment" in data


def test_health_endpoint(client: TestClient):
    """Verify health endpoint returns 200, healthy status, and timestamp."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "user-service"
    assert "timestamp" in data


def test_security_headers(client: TestClient):
    """Verify standard security headers are attached to responses."""
    response = client.get("/")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert response.headers.get("X-XSS-Protection") == "0"
    assert "geolocation=()" in response.headers.get("Permissions-Policy", "")


def test_request_id_generated_when_missing(client: TestClient):
    """Verify a UUID request ID is automatically generated when not provided by client."""
    response = client.get("/health")
    assert response.status_code == 200
    req_id = response.headers.get("X-Request-ID")
    assert req_id is not None
    # Validate UUID format
    parsed_uuid = uuid.UUID(req_id)
    assert str(parsed_uuid) == req_id


def test_request_id_propagated_when_provided(client: TestClient):
    """Verify an existing request ID header is propagated in the response."""
    custom_id = "client-trace-id-abc-123"
    response = client.get("/health", headers={"X-Request-ID": custom_id})
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID") == custom_id


def test_cors_preflight_and_headers(client: TestClient):
    """Verify CORS configuration allows origins and exposes X-Request-ID."""
    headers = {
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "GET",
    }
    response = client.options("/", headers=headers)
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"

    # Regular GET with Origin
    get_res = client.get("/", headers={"Origin": "http://localhost:3000"})
    assert get_res.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_custom_exception_response(client: TestClient):
    """Verify custom AppException produces standardized JSON error with correct status and error code."""
    response = client.get("/test-errors/bad-request")
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "TEST_BAD_REQUEST"
    assert data["error"]["message"] == "Invalid test parameter"
    assert "timestamp" in data
    assert "request_id" in data
    assert response.headers.get("X-Request-ID") is not None


def test_not_found_exception_response(client: TestClient):
    """Verify 404 response for custom AppException."""
    response = client.get("/test-errors/not-found")
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "TEST_NOT_FOUND"
    assert data["error"]["message"] == "Test item not found"


def test_standard_404_route_not_found(client: TestClient):
    """Verify non-existent route returns standard 404 JSON response."""
    response = client.get("/non-existent-endpoint-path")
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "NOT_FOUND"


def test_validation_error_response(client: TestClient):
    """Verify Pydantic validation failure returns 422 with VALIDATION_ERROR code and field details."""
    response = client.post(
        "/test-errors/validation",
        json={"username": "test_user", "age": "not-an-integer"},
    )
    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "VALIDATION_ERROR"
    assert "validation" in data["error"]["message"].lower()
    assert isinstance(data["error"]["details"], list)
    assert len(data["error"]["details"]) > 0
    assert any(err["field"] == "age" for err in data["error"]["details"])


def test_unhandled_exception_does_not_leak_stack_trace(client: TestClient):
    """Verify unexpected server exceptions return 500 and do not expose stack trace or internal messages."""
    response = client.get("/test-errors/unhandled")
    assert response.status_code == 500
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "unexpected" in data["error"]["message"].lower()
    # Confirm internal exception text is NOT leaked
    assert "Secret internal failure" not in str(data)
    assert "traceback" not in str(data).lower()

