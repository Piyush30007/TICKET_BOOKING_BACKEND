from sqlalchemy.ext.asyncio import AsyncSession

from src.config.logger import get_logger
from src.config.settings import get_settings
from src.models.user import User
from src.repositories.user_repository import UserRepository
from src.schemas.auth import SendOtpRequest
from src.utils.email import send_otp_email, verify_otp_email
from src.utils.error import BadRequestError, ConflictError
from src.utils.otp import generate_and_store_otp
from src.utils.otp import verify_otp as verify_otp_token
from src.utils.security import hash_password

logger = get_logger("auth_service")


class AuthService:
    """Business logic for user authentication and OTP signup flows."""

    @staticmethod
    async def send_otp(db: AsyncSession, payload: SendOtpRequest) -> str:
        """Validate new user signup, store OTP session in Redis, and send OTP email."""
        existing_user = await UserRepository.get_by_email(db, payload.email)
        if existing_user is not None:
            raise ConflictError(
                message="An account with this email already exists",
                error_code="USER_ALREADY_EXISTS",
            )

        settings = get_settings()
        meta = {
            "first_name": payload.first_name,
            "last_name": payload.last_name,
            "email": payload.email,
            "password_hash": hash_password(payload.password),
        }

        otp, otp_session_id = await generate_and_store_otp(meta)

        await send_otp_email(
            to_email=payload.email,
            otp=otp,
            expires_in_minutes=settings.otp_expire_minutes,
        )

        logger.info(
            "OTP session created and email dispatched",
            extra={"extra_data": {"email": payload.email, "otp_session_id": otp_session_id}},
        )
        return otp_session_id

    @staticmethod
    async def verify_otp(db: AsyncSession, otp: str, otp_session_id: str) -> User:
        """Verify OTP from Redis, persist verified user in PostgreSQL, and send welcome email."""
        meta = await verify_otp_token(otp=otp, otp_session_id=otp_session_id)
        if meta is None:
            raise BadRequestError(
                message="Invalid or expired OTP",
                error_code="INVALID_OTP",
            )

        existing_user = await UserRepository.get_by_email(db, meta["email"])
        if existing_user is not None:
            raise ConflictError(
                message="An account with this email already exists",
                error_code="USER_ALREADY_EXISTS",
            )

        user = await UserRepository.create_user(
            db,
            first_name=meta["first_name"],
            last_name=meta["last_name"],
            email=meta["email"],
            password_hash=meta["password_hash"],
            email_verified=True,
        )

        await verify_otp_email(
            to_email=user.email,
            user_name=user.first_name,
        )

        logger.info(
            "User account verified and created",
            extra={"extra_data": {"user_id": user.id, "email": user.email}},
        )
        return user
