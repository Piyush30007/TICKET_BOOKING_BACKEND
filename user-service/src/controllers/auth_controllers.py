from fastapi import Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.settings import get_settings
from src.schemas.auth import (
    MessageResponse,
    SendOtpRequest,
    UserResponse,
    VerifyOtpRequest,
    VerifyOtpResponse,
)
from src.services.auth_service import AuthService
from src.utils.error import BadRequestError


class AuthController:
    """Thin HTTP controller for authentication endpoints."""

    @staticmethod
    async def send_otp(
        payload: SendOtpRequest,
        response: Response,
        db: AsyncSession,
    ) -> MessageResponse:
        """Handle signup OTP request, set otpSession cookie, and return status JSON."""
        settings = get_settings()
        otp_session_id = await AuthService.send_otp(db=db, payload=payload)

        response.set_cookie(
            key="otpSession",
            value=otp_session_id,
            httponly=True,
            secure=settings.is_production,
            samesite="strict",
            max_age=settings.otp_expire_minutes * 60,
        )

        return MessageResponse(
            success=True,
            message="OTP sent successfully",
        )

    @staticmethod
    async def verify_otp(
        payload: VerifyOtpRequest,
        otp_session_id: str | None,
        response: Response,
        db: AsyncSession,
    ) -> VerifyOtpResponse:
        """Verify OTP from otpSession cookie, create user, and clear cookie."""
        if not otp_session_id or not otp_session_id.strip():
            raise BadRequestError(
                message="OTP session cookie is missing",
                error_code="MISSING_OTP_SESSION",
            )

        settings = get_settings()
        user = await AuthService.verify_otp(
            db=db,
            otp=payload.otp,
            otp_session_id=otp_session_id.strip(),
        )

        response.delete_cookie(
            key="otpSession",
            httponly=True,
            secure=settings.is_production,
            samesite="strict",
        )

        return VerifyOtpResponse(
            success=True,
            message="Account verified and created successfully",
            user=UserResponse.model_validate(user),
        )
