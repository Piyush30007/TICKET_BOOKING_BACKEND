from unittest.mock import AsyncMock, MagicMock, patch
import httpx
import pytest

from src.utils.email import send_otp_email, verify_otp_email
from src.utils.error import InternalServerError

TEST_SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"


def _mock_settings(api_key: str = "SG.test-key", is_production: bool = False) -> MagicMock:
    return MagicMock(
        app_name="Ticket Booking System",
        sendgrid_api_url=TEST_SENDGRID_URL,
        sendgrid_api_key=api_key,
        sendgrid_from_email="no-reply@example.com",
        sendgrid_from_name="Ticket Booking System",
        sendgrid_timeout_seconds=10.0,
        otp_expire_minutes=5,
        is_production=is_production,
    )


@pytest.mark.asyncio
async def test_send_otp_email_success():
    """Verify send_otp_email posts valid SendGrid v3 payload with 5-minute expiry."""
    mock_response = MagicMock(status_code=202)
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("src.utils.email.get_settings", return_value=_mock_settings()),
        patch("src.utils.email.httpx.AsyncClient", return_value=mock_client),
    ):
        result = await send_otp_email(to_email="user@example.com", otp="482910")

    assert result is True
    mock_client.post.assert_awaited_once()
    call_args = mock_client.post.call_args
    assert call_args.args[0] == TEST_SENDGRID_URL
    payload = call_args.kwargs["json"]
    headers = call_args.kwargs["headers"]

    assert headers["Authorization"] == "Bearer SG.test-key"
    assert payload["personalizations"][0]["to"][0]["email"] == "user@example.com"
    assert "482910" in payload["content"][1]["value"]
    assert "5 minutes" in payload["content"][1]["value"]


@pytest.mark.asyncio
async def test_verify_otp_email_escapes_html_and_confirms_account():
    """Verify verify_otp_email sends confirmation and escapes HTML in user_name."""
    mock_response = MagicMock(status_code=202)
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("src.utils.email.get_settings", return_value=_mock_settings()),
        patch("src.utils.email.httpx.AsyncClient", return_value=mock_client),
    ):
        result = await verify_otp_email(
            to_email="user@example.com",
            user_name="<script>alert(1)</script>",
        )

    assert result is True
    payload = mock_client.post.call_args.kwargs["json"]
    html_body = payload["content"][1]["value"]
    assert "<script>" not in html_body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_body
    assert "created and verified" in html_body


@pytest.mark.asyncio
async def test_missing_api_key_skips_in_development():
    """Verify missing SendGrid API key returns False without HTTP call in development."""
    with (
        patch("src.utils.email.get_settings", return_value=_mock_settings(api_key="", is_production=False)),
        patch("src.utils.email.httpx.AsyncClient") as mock_client_cls,
    ):
        result = await send_otp_email(to_email="user@example.com", otp="123456")

    assert result is False
    mock_client_cls.assert_not_called()


@pytest.mark.asyncio
async def test_missing_api_key_raises_in_production():
    """Verify missing SendGrid API key raises InternalServerError in production."""
    with patch("src.utils.email.get_settings", return_value=_mock_settings(api_key="", is_production=True)):
        with pytest.raises(InternalServerError, match="Email service is not configured"):
            await send_otp_email(to_email="user@example.com", otp="123456")


@pytest.mark.asyncio
async def test_sendgrid_error_status_raises_internal_error():
    """Verify non-2xx SendGrid response raises InternalServerError."""
    mock_response = MagicMock(status_code=401)
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("src.utils.email.get_settings", return_value=_mock_settings()),
        patch("src.utils.email.httpx.AsyncClient", return_value=mock_client),
    ):
        with pytest.raises(InternalServerError, match="Failed to deliver email"):
            await send_otp_email(to_email="user@example.com", otp="123456")


@pytest.mark.asyncio
async def test_sendgrid_network_error_raises_internal_error():
    """Verify httpx network failure raises InternalServerError."""
    mock_client = MagicMock()
    mock_client.post = AsyncMock(side_effect=httpx.ConnectError("Connection failed"))
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("src.utils.email.get_settings", return_value=_mock_settings()),
        patch("src.utils.email.httpx.AsyncClient", return_value=mock_client),
    ):
        with pytest.raises(InternalServerError, match="upstream network error"):
            await verify_otp_email(to_email="user@example.com")
