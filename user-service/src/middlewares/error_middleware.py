from http import HTTPStatus
from typing import Any
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.config.logger import get_logger, request_id_var
from src.utils.error import AppException, format_error_response

logger = get_logger("error_middleware")


def get_request_id(request: Request) -> str | None:
    """Extract request ID from request state, headers, or contextvar."""
    return (
        getattr(request.state, "request_id", None)
        or request.headers.get("X-Request-ID")
        or request_id_var.get()
    )


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Handler for custom domain/API exceptions."""
    request_id = get_request_id(request)
    logger.warning(
        f"AppException [{exc.error_code}]: {exc.message} on {request.method} {request.url.path}",
        extra={"extra_data": {"status_code": exc.status_code, "error_code": exc.error_code, "details": exc.details}},
    )
    headers = {"X-Request-ID": request_id} if request_id else {}
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_dict(request_id=request_id),
        headers=headers,
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Handler for standard FastAPI/Starlette HTTP exceptions (e.g., 404, 405)."""
    request_id = get_request_id(request)
    try:
        status_phrase = HTTPStatus(exc.status_code).name
    except ValueError:
        status_phrase = "HTTP_ERROR"

    message = exc.detail if isinstance(exc.detail, str) else "HTTP request error"
    details = exc.detail if not isinstance(exc.detail, str) else None

    logger.warning(
        f"HTTPException [{status_phrase}]: {message} on {request.method} {request.url.path}",
        extra={"extra_data": {"status_code": exc.status_code, "error_code": status_phrase}},
    )
    headers = {"X-Request-ID": request_id} if request_id else {}
    return JSONResponse(
        status_code=exc.status_code,
        content=format_error_response(
            message=message,
            status_code=exc.status_code,
            error_code=status_phrase,
            details=details,
            request_id=request_id,
        ),
        headers=headers,
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Handler for Pydantic schema validation failures on request data."""
    request_id = get_request_id(request)
    formatted_errors = []
    for err in exc.errors():
        field = ".".join(str(loc) for loc in err.get("loc", []) if loc != "body")
        formatted_errors.append(
            {
                "field": field or "body",
                "message": err.get("msg", "Invalid value"),
                "type": err.get("type", "value_error"),
            }
        )

    logger.warning(
        f"Validation error on {request.method} {request.url.path}: {len(formatted_errors)} issue(s)",
        extra={"extra_data": {"validation_errors": formatted_errors}},
    )
    headers = {"X-Request-ID": request_id} if request_id else {}
    return JSONResponse(
        status_code=422,
        content=format_error_response(
            message="Request validation failed",
            status_code=422,
            error_code="VALIDATION_ERROR",
            details=formatted_errors,
            request_id=request_id,
        ),
        headers=headers,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all handler for unexpected internal exceptions without leaking stack trace."""
    request_id = get_request_id(request)
    logger.error(
        f"Unhandled application exception on {request.method} {request.url.path}: {str(exc)}",
        exc_info=exc,
    )
    headers = {"X-Request-ID": request_id} if request_id else {}
    return JSONResponse(
        status_code=500,
        content=format_error_response(
            message="An unexpected internal server error occurred",
            status_code=500,
            error_code="INTERNAL_SERVER_ERROR",
            request_id=request_id,
        ),
        headers=headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Register all centralized exception handlers on the FastAPI application."""
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

