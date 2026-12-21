import html
from typing import Any

import httpx

from src.config.logger import get_logger
from src.config.settings import get_settings
from src.utils.error import InternalServerError

logger = get_logger("email")


async def send_email(
    to_email: str,
    subject: str,
    html_content: str,
    text_content: str | None = None,
) -> bool:
    """Send an email asynchronously using the SendGrid v3 Mail Send API."""
    settings = get_settings()

    if not settings.sendgrid_api_key:
        if settings.is_production:
            logger.error("SendGrid API key is not configured in production.")
            raise InternalServerError(
                message="Email service is not configured.",
                error_code="EMAIL_SERVICE_UNAVAILABLE",
            )
        logger.warning(
            "SendGrid API key is not set; skipping email delivery in non-production mode.",
            extra={"extra_data": {"to_email": to_email, "subject": subject}},
        )
        return False

    content_blocks: list[dict[str, str]] = []
    if text_content:
        content_blocks.append({"type": "text/plain", "value": text_content})
    content_blocks.append({"type": "text/html", "value": html_content})

    payload: dict[str, Any] = {
        "personalizations": [{"to": [{"email": to_email}]}],
        "from": {
            "email": settings.sendgrid_from_email,
            "name": settings.sendgrid_from_name,
        },
        "subject": subject,
        "content": content_blocks,
    }

    headers = {
        "Authorization": f"Bearer {settings.sendgrid_api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=settings.sendgrid_timeout_seconds) as client:
            response = await client.post(settings.sendgrid_api_url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        logger.error(
            f"Network error while calling SendGrid API: {exc}",
            exc_info=exc,
            extra={"extra_data": {"to_email": to_email, "subject": subject}},
        )
        raise InternalServerError(
            message="Failed to send email due to upstream network error.",
            error_code="EMAIL_DELIVERY_FAILED",
        ) from exc

    if 200 <= response.status_code < 300:
        logger.info(
            "Email accepted by SendGrid",
            extra={
                "extra_data": {
                    "to_email": to_email,
                    "subject": subject,
                    "status_code": response.status_code,
                }
            },
        )
        return True

    logger.error(
        f"SendGrid API returned non-success status {response.status_code}",
        extra={
            "extra_data": {
                "to_email": to_email,
                "subject": subject,
                "status_code": response.status_code,
            }
        },
    )
    raise InternalServerError(
        message="Failed to deliver email.",
        error_code="EMAIL_DELIVERY_FAILED",
    )


async def send_otp_email(
    to_email: str,
    otp: str,
    expires_in_minutes: int | None = None,
) -> bool:
    """Send a one-time password (OTP) verification email with expiration notice."""
    settings = get_settings()
    expiry = expires_in_minutes if expires_in_minutes is not None else settings.otp_expire_minutes
    safe_otp = html.escape(str(otp))
    safe_app = html.escape(settings.app_name)

    subject = f"{settings.app_name} - Your OTP Verification Code"
    text_content = (
        f"Your {settings.app_name} verification code is: {otp}\n\n"
        f"This code will expire in {expiry} minutes. "
        "If you did not request this, please ignore this email."
    )
    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #1f2937;">Verify Your Email</h2>
        <p>Use the following One-Time Password (OTP) to complete your {safe_app} signup:</p>
        <div style="font-size: 28px; font-weight: bold; letter-spacing: 6px; padding: 14px 20px;
                    background-color: #f3f4f6; border-radius: 8px; text-align: center; margin: 20px 0;">
            {safe_otp}
        </div>
        <p style="color: #4b5563;">This code will expire in <strong>{expiry} minutes</strong>.</p>
        <p style="color: #6b7280; font-size: 12px;">
            If you did not request this verification code, you can safely ignore this email.
        </p>
    </div>
    """.strip()

    return await send_email(
        to_email=to_email,
        subject=subject,
        html_content=html_content,
        text_content=text_content,
    )


async def verify_otp_email(
    to_email: str,
    user_name: str | None = None,
) -> bool:
    """Send a confirmation email after successful OTP verification and account creation."""
    settings = get_settings()
    safe_app = html.escape(settings.app_name)
    greeting = f"Hi {html.escape(user_name)}," if user_name else "Hello,"
    plain_greeting = f"Hi {user_name}," if user_name else "Hello,"

    subject = f"Welcome to {settings.app_name} - Account Verified"
    text_content = (
        f"{plain_greeting}\n\n"
        f"Your {settings.app_name} account has been successfully created and verified.\n"
        "You can now log in and start booking tickets."
    )
    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #065f46;">Account Verified!</h2>
        <p>{greeting}</p>
        <p>Your <strong>{safe_app}</strong> account has been successfully created and verified.</p>
        <p>You can now sign in and start using the service.</p>
    </div>
    """.strip()

    return await send_email(
        to_email=to_email,
        subject=subject,
        html_content=html_content,
        text_content=text_content,
    )
