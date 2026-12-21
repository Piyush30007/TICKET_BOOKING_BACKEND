import json
from functools import lru_cache
from typing import Any, Literal
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings using Pydantic Settings management."""

    # Application Metadata
    app_name: str = "IRCTC Railway Booking System"
    service_name: str = "user-service"
    environment: Literal["development", "staging", "production", "testing"] = "development"
    port: int = 8001
    debug: bool = False

    # Logging
    log_level: str = "INFO"

    # CORS Configuration
    allowed_origins: list[str] | str = ["http://localhost:3000", "http://localhost:8000"]
    cors_allow_credentials: bool = True

    # Security Headers
    enable_hsts: bool = False

    # Redis Configuration
    redis_url: str = ""
    redis_max_retries: int = 3
    redis_retry_delay: float = 1.0
    redis_socket_timeout: float = 5.0

    # Database (PostgreSQL) Configuration
    database_url: str = ""
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False
    db_max_retries: int = 3
    db_retry_delay: float = 1.0

    # Email (SendGrid) & OTP Configuration
    sendgrid_api_url: str = "https://api.sendgrid.com/v3/mail/send"
    sendgrid_api_key: str = ""
    sendgrid_from_email: str = "no-reply@ticketbooking.local"
    sendgrid_from_name: str = "Ticket Booking System"
    sendgrid_timeout_seconds: float = 10.0
    otp_expire_minutes: int = 5
    otp_hmac_secret: str = "dev-otp-hmac-secret-change-in-production"
    otp_rate_max: int = 5
    otp_rate_window_seconds: int = 3600
    otp_attempt_max: int = 5
    bcrypt_rounds: int = 12

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value: Any) -> list[str]:
        """Support comma-separated strings or JSON arrays in environment variables."""
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                try:
                    parsed = json.loads(value)
                    if isinstance(parsed, list):
                        return [str(item).strip() for item in parsed if str(item).strip()]
                except json.JSONDecodeError:
                    pass
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        """Validate log level string."""
        allowed_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper_value = value.upper().strip()
        if upper_value not in allowed_levels:
            raise ValueError(f"Invalid log level: {value}. Must be one of {allowed_levels}")
        return upper_value

    @property
    def is_production(self) -> bool:
        """Helper to check if current environment is production."""
        return self.environment == "production"

    @property
    def is_development(self) -> bool:
        """Helper to check if current environment is development."""
        return self.environment == "development"


@lru_cache
def get_settings() -> Settings:
    """Return cached instance of application settings."""
    return Settings()


# Global reusable settings instance
settings: Settings = get_settings()

