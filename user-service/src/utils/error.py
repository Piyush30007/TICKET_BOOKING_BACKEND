from datetime import datetime, timezone
from typing import Any


def format_error_response(
    message: str,
    status_code: int,
    error_code: str | None = None,
    details: Any = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Build a standardized error response dictionary without exposing internal details."""
    response: dict[str, Any] = {
        "success": False,
        "error": {
            "code": error_code or "INTERNAL_SERVER_ERROR",
            "message": message,
            "details": details,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if request_id:
        response["request_id"] = request_id
    return response


class AppException(Exception):
    """Base application exception for all domain and API errors."""

    def __init__(
        self,
        message: str = "An error occurred",
        status_code: int = 400,
        error_code: str | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code or "BAD_REQUEST"
        self.details = details

    def to_dict(self, request_id: str | None = None) -> dict[str, Any]:
        """Convert exception to standard API error response."""
        return format_error_response(
            message=self.message,
            status_code=self.status_code,
            error_code=self.error_code,
            details=self.details,
            request_id=request_id,
        )


class BadRequestError(AppException):
    """400 Bad Request exception."""

    def __init__(
        self,
        message: str = "Bad Request",
        error_code: str = "BAD_REQUEST",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, status_code=400, error_code=error_code, details=details)


class UnauthorizedError(AppException):
    """401 Unauthorized exception."""

    def __init__(
        self,
        message: str = "Unauthorized",
        error_code: str = "UNAUTHORIZED",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, status_code=401, error_code=error_code, details=details)


class ForbiddenError(AppException):
    """403 Forbidden exception."""

    def __init__(
        self,
        message: str = "Forbidden",
        error_code: str = "FORBIDDEN",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, status_code=403, error_code=error_code, details=details)


class NotFoundError(AppException):
    """404 Not Found exception."""

    def __init__(
        self,
        message: str = "Resource Not Found",
        error_code: str = "NOT_FOUND",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, status_code=404, error_code=error_code, details=details)


class ConflictError(AppException):
    """409 Conflict exception."""

    def __init__(
        self,
        message: str = "Conflict",
        error_code: str = "CONFLICT",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, status_code=409, error_code=error_code, details=details)


class UnprocessableEntityError(AppException):
    """422 Unprocessable Entity exception."""

    def __init__(
        self,
        message: str = "Unprocessable Entity",
        error_code: str = "UNPROCESSABLE_ENTITY",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, status_code=422, error_code=error_code, details=details)


class TooManyRequestsError(AppException):
    """429 Too Many Requests exception."""

    def __init__(
        self,
        message: str = "Too Many Requests",
        error_code: str = "TOO_MANY_REQUESTS",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, status_code=429, error_code=error_code, details=details)


class InternalServerError(AppException):
    """500 Internal Server Error exception."""

    def __init__(
        self,
        message: str = "Internal Server Error",
        error_code: str = "INTERNAL_SERVER_ERROR",
        details: Any = None,
    ) -> None:
        super().__init__(message=message, status_code=500, error_code=error_code, details=details)

