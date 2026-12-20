import time
import uuid
from typing import Callable
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.config.logger import get_logger, request_id_var
from src.utils.error import format_error_response

logger = get_logger("req_middleware")

# Headers and fields that should never be logged
SENSITIVE_KEYS = {
    "authorization",
    "cookie",
    "set-cookie",
    "password",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "api_key",
}


def sanitize_params(params: dict[str, str]) -> dict[str, str]:
    """Scrub sensitive query parameters from log payloads."""
    sanitized = {}
    for key, value in params.items():
        if key.lower() in SENSITIVE_KEYS or any(s in key.lower() for s in ("pass", "token", "secret", "auth")):
            sanitized[key] = "[REDACTED]"
        else:
            sanitized[key] = value
    return sanitized


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware for structured request/response logging, duration tracking, and request ID propagation."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Extract or generate Request ID
        request_id = request.headers.get("X-Request-ID")
        if not request_id or not request_id.strip():
            request_id = str(uuid.uuid4())

        # Store in context variable for downstream logger correlation
        token = request_id_var.set(request_id)
        # Store in request state for convenient route access if needed
        request.state.request_id = request_id

        start_time = time.perf_counter()
        method = request.method
        path = request.url.path
        client_ip = request.client.host if request.client else "unknown"

        # Log incoming request
        logger.debug(
            f"Incoming request: {method} {path} from {client_ip}",
            extra={"extra_data": {"method": method, "path": path, "client_ip": client_ip}},
        )

        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            status_code = response.status_code

            # Ensure response carries the request ID
            response.headers["X-Request-ID"] = request_id

            log_payload = {
                "method": method,
                "path": path,
                "status_code": status_code,
                "duration_ms": duration_ms,
                "client_ip": client_ip,
            }

            msg = f"{method} {path} - {status_code} ({duration_ms}ms)"
            if status_code < 400:
                logger.info(msg, extra={"extra_data": log_payload})
            elif status_code < 500:
                logger.warning(msg, extra={"extra_data": log_payload})
            else:
                logger.error(msg, extra={"extra_data": log_payload})

            return response

        except Exception as exc:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            log_payload = {
                "method": method,
                "path": path,
                "status_code": 500,
                "duration_ms": duration_ms,
                "client_ip": client_ip,
            }

            logger.error(
                f"Unhandled exception during {method} {path} ({duration_ms}ms): {str(exc)}",
                exc_info=exc,
                extra={"extra_data": log_payload},
            )

            # Return standardized 500 response with request ID
            error_body = format_error_response(
                message="An unexpected internal server error occurred",
                status_code=500,
                error_code="INTERNAL_SERVER_ERROR",
                request_id=request_id,
            )
            response = JSONResponse(status_code=500, content=error_body)
            response.headers["X-Request-ID"] = request_id
            return response

        finally:
            request_id_var.reset(token)

