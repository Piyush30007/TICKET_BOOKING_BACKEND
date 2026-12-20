from typing import Callable
from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from src.config.settings import get_settings


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware that injects production-grade HTTP security headers on all outgoing responses."""

    def __init__(self, app: ASGIApp, enable_hsts: bool = False) -> None:
        super().__init__(app)
        self.enable_hsts = enable_hsts

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response: Response = await call_next(request)

        # Prevent MIME type sniffing
        response.headers["X-Content-Type-Options"] = "nosniff"

        # Clickjacking protection
        response.headers["X-Frame-Options"] = "DENY"

        # Control information sent in Referer header
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Disable outdated browser XSS auditor which introduced vulnerabilities
        response.headers["X-XSS-Protection"] = "0"

        # Restrict dangerous browser features
        response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"

        # HTTP Strict Transport Security (HSTS) for HTTPS/production
        if self.enable_hsts:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"

        return response


def setup_security_middleware(app: FastAPI) -> None:
    """Attach SecurityHeadersMiddleware to the FastAPI application."""
    settings = get_settings()
    # Enable HSTS in production or when explicitly configured in settings
    enable_hsts = settings.enable_hsts or settings.is_production
    app.add_middleware(SecurityHeadersMiddleware, enable_hsts=enable_hsts)

