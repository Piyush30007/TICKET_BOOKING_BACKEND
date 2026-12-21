from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel


class SendOtpRequest(BaseModel):
    """Request schema for initiating signup and sending an email OTP."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("first_name", "last_name")
    @classmethod
    def strip_and_validate_name(cls, value: str) -> str:
        """Trim whitespace and ensure name is not blank."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        """Normalize email to lowercase."""
        return str(value).strip().lower()

    @model_validator(mode="after")
    def validate_passwords_match(self) -> "SendOtpRequest":
        """Ensure password and confirm_password match."""
        if self.password != self.confirm_password:
            raise ValueError("Password and confirmPassword do not match")
        return self


class VerifyOtpRequest(BaseModel):
    """Request schema for verifying signup OTP."""

    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")

    @field_validator("otp", mode="before")
    @classmethod
    def strip_otp(cls, value: str) -> str:
        """Trim surrounding whitespace from OTP."""
        return str(value).strip()


class UserResponse(BaseModel):
    """Public user representation (excludes password_hash)."""

    model_config = ConfigDict(
        from_attributes=True,
        alias_generator=to_camel,
        populate_by_name=True,
    )

    id: str
    first_name: str
    last_name: str
    email: EmailStr
    email_verified: bool
    created_at: datetime


class VerifyOtpResponse(BaseModel):
    """Response returned after successful OTP verification and account creation."""

    success: bool = True
    message: str
    user: UserResponse


class MessageResponse(BaseModel):
    """Standard success message response."""

    success: bool = True
    message: str
