import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncGenerator

# Ensure 'user-service' directory is in sys.path when running main.py directly
SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

import uvicorn
from fastapi import FastAPI

from src.config.database import DatabaseClient
from src.config.logger import get_logger, setup_logger
from src.config.redis import RedisClient
from src.config.settings import get_settings
from src.middlewares import (
    RequestLoggingMiddleware,
    register_error_handlers,
    setup_cors_middleware,
    setup_security_middleware,
)
from src.routers import auth_router

settings = get_settings()
logger = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager for startup and shutdown events."""
    # Startup lifecycle
    setup_logger(service_name=settings.service_name, log_level=settings.log_level)
    logger.info(
        f"Starting {settings.service_name} in [{settings.environment}] mode on port {settings.port} "
        f"(debug={settings.debug})"
    )
    try:
        await DatabaseClient.get_instance()
    except ConnectionError as exc:
        logger.error(f"PostgreSQL unavailable during startup: {exc}")

    try:
        await RedisClient.get_instance()
    except ConnectionError as exc:
        logger.error(f"Redis unavailable during startup: {exc}")

    yield

    # Shutdown lifecycle
    await RedisClient.close()
    await DatabaseClient.close()
    logger.info(f"Shutting down {settings.service_name} gracefully.")


def create_app() -> FastAPI:
    """FastAPI application factory with middleware, exception handlers, and base routes configured."""
    app = FastAPI(
        title=f"{settings.app_name} - User Service",
        description="Production-grade User Microservice for IRCTC railway booking system.",
        version="1.0.0",
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
    )

    # 1. Register centralized exception handlers
    register_error_handlers(app)

    # 2. Register middlewares (outermost wraps innermost)
    # Execution order on Request: RequestLogging -> CORS -> SecurityHeaders -> Router
    # Execution order on Response: Router -> SecurityHeaders -> CORS -> RequestLogging
    setup_security_middleware(app)
    setup_cors_middleware(app)
    app.add_middleware(RequestLoggingMiddleware)

    # 3. Feature Routers
    app.include_router(auth_router)

    # 4. Base / Root Endpoints
    @app.get(
        "/",
        summary="Service Root",
        tags=["System"],
    )
    async def root() -> dict[str, str | bool]:
        """Root endpoint returning service identity and status."""
        return {
            "success": True,
            "message": "User Service is operational",
            "service": settings.service_name,
            "version": "1.0.0",
            "environment": settings.environment,
        }

    @app.get(
        "/health",
        summary="Health Check",
        tags=["System"],
    )
    async def health_check() -> dict[str, str]:
        """Health check probe endpoint for uptime and orchestrators."""
        return {
            "status": "healthy",
            "service": settings.service_name,
            "environment": settings.environment,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    return app


app = create_app()

if __name__ == "__main__":
    uvicorn.run(
        "src.main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=settings.debug,
    )

