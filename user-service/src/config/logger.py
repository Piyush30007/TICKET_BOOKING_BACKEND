import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from src.config.settings import get_settings

# Context variable to hold request ID for correlated logging
request_id_var: ContextVar[str | None] = ContextVar("request_id_var", default=None)


class JSONFormatter(logging.Formatter):
    """Custom logging formatter that outputs logs as structured JSON."""

    def __init__(self, service_name: str = "user-service") -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        log_data: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Correlate request ID if available
        req_id = getattr(record, "request_id", None) or request_id_var.get()
        if req_id:
            log_data["request_id"] = req_id

        # Include exception traceback if present
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        # Include any extra structured dictionary attributes
        if hasattr(record, "extra_data") and isinstance(record.extra_data, dict):
            log_data.update(record.extra_data)

        return json.dumps(log_data)


def setup_logger(
    service_name: str | None = None,
    log_level: str | None = None,
) -> logging.Logger:
    """Configure root logger with structured JSON formatting."""
    settings = get_settings()
    svc_name = service_name or settings.service_name
    level_name = (log_level or settings.log_level).upper()
    numeric_level = getattr(logging, level_name, logging.INFO)

    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    # Clear existing handlers to prevent duplicate logs
    if root_logger.hasHandlers():
        root_logger.handlers.clear()

    # Console stream handler
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(numeric_level)
    stream_handler.setFormatter(JSONFormatter(service_name=svc_name))
    root_logger.addHandler(stream_handler)

    # Silence overly verbose third-party loggers if needed
    for logger_name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    return logging.getLogger(svc_name)


def get_logger(name: str | None = None) -> logging.Logger:
    """Retrieve logger instance with requested or service name."""
    settings = get_settings()
    logger_name = name or settings.service_name
    return logging.getLogger(logger_name)


# Default service logger instance
logger = get_logger()

