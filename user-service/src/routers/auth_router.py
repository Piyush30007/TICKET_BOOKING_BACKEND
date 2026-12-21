from fastapi import APIRouter, Cookie, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.config.database import get_db
from src.controllers.auth_controllers import AuthController
from src.schemas.auth import (
    MessageResponse,
    SendOtpRequest,
    VerifyOtpRequest,
    VerifyOtpResponse,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post(
    "/send-otp",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Send signup OTP to email",
)
async def send_otp(
    payload: SendOtpRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Validate signup details, store OTP session in Redis, and send OTP email."""
    return await AuthController.send_otp(payload=payload, response=response, db=db)


@router.post(
    "/verify-otp",
    response_model=VerifyOtpResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Verify signup OTP and create user account",
)
async def verify_otp(
    payload: VerifyOtpRequest,
    response: Response,
    otp_session: str | None = Cookie(default=None, alias="otpSession"),
    db: AsyncSession = Depends(get_db),
) -> VerifyOtpResponse:
    """Verify OTP against Redis session, create verified user, and return user details."""
    return await AuthController.verify_otp(
        payload=payload,
        otp_session_id=otp_session,
        response=response,
        db=db,
    )
