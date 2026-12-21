from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.config.logger import get_logger
from src.config.settings import get_settings

logger = get_logger("cors_middleware")


def setup_cors_middleware(app: FastAPI) -> None:
    """Configure and attach Starlette CORSMiddleware to the FastAPI application."""
    settings = get_settings()
    allowed_origins = list(settings.allowed_origins)
    allow_credentials = settings.cors_allow_credentials

    # Security rule: Wildcard origins ('*') are incompatible with allow_credentials=True in standard CORS spec
    if "*" in allowed_origins:
        if allow_credentials:
            logger.warning(
                "CORS security rule: Wildcard '*' in allowed_origins is incompatible with credentials. "
                "Disabling allow_credentials to prevent browser CORS rejection."
            )
            allow_credentials = False

    logger.info(
        f"Configuring CORS with origins={allowed_origins}, allow_credentials={allow_credentials}"
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

