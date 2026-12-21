import hashlib
import hmac
import json
import secrets
import uuid
from typing import Any

from src.config.redis import RedisClient
from src.config.settings import get_settings
from src.utils.error import TooManyRequestsError

OTP_SESSION_PREFIX = "otp:session:"
OTP_RATE_PREFIX = "otp:rate:"
OTP_ATTEMPTS_PREFIX = "otp:attempts:"


def generate_otp(length: int = 6) -> str:
    """Generate a cryptographically secure numeric OTP string."""
    if length <= 0:
        raise ValueError("OTP length must be positive")
    upper_bound = 10**length
    return f"{secrets.randbelow(upper_bound):0{length}d}"


def compute_otp_hmac(email: str, otp: str) -> str:
    """Compute an HMAC-SHA256 digest of normalized email + OTP using otp_hmac_secret."""
    settings = get_settings()
    message = f"{email.strip().lower()}:{otp}".encode("utf-8")
    secret = settings.otp_hmac_secret.encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


async def generate_and_store_otp(meta: dict[str, Any]) -> tuple[str, str]:
    """Enforce hourly rate limit, generate OTP & session, and store HMAC + meta in Redis."""
    settings = get_settings()
    email = str(meta["email"]).strip().lower()
    otp_ttl = settings.otp_expire_minutes * 60

    redis = await RedisClient.get_instance()
    rate_key = f"{OTP_RATE_PREFIX}{email}"

    current_count = await redis.get(rate_key)
    if current_count is not None and int(current_count) >= settings.otp_rate_max:
        raise TooManyRequestsError(
            message="Too many OTP requests. Please try again later.",
            error_code="OTP_RATE_LIMIT_EXCEEDED",
        )

    otp = generate_otp(6)
    otp_session_id = str(uuid.uuid4())
    hashed_otp = compute_otp_hmac(email, otp)

    session_key = f"{OTP_SESSION_PREFIX}{otp_session_id}"
    payload = {"hashed_otp": hashed_otp, "meta": meta}

    await redis.setex(session_key, otp_ttl, json.dumps(payload))

    new_count = await redis.incr(rate_key)
    if new_count == 1:
        await redis.expire(rate_key, settings.otp_rate_window_seconds)

    return otp, otp_session_id


async def verify_otp(otp: str, otp_session_id: str) -> dict[str, Any] | None:
    """Verify submitted OTP against Redis session with attempt limiting and cleanup."""
    settings = get_settings()
    otp_ttl = settings.otp_expire_minutes * 60

    redis = await RedisClient.get_instance()
    session_key = f"{OTP_SESSION_PREFIX}{otp_session_id}"
    attempts_key = f"{OTP_ATTEMPTS_PREFIX}{otp_session_id}"

    raw_session = await redis.get(session_key)
    if not raw_session:
        return None

    attempts = await redis.get(attempts_key)
    if attempts is not None and int(attempts) >= settings.otp_attempt_max:
        raise TooManyRequestsError(
            message="Too many invalid OTP attempts. Please request a new OTP.",
            error_code="OTP_ATTEMPTS_EXCEEDED",
        )

    session_data = json.loads(raw_session)
    stored_hash = session_data["hashed_otp"]
    meta: dict[str, Any] = session_data["meta"]

    candidate_hash = compute_otp_hmac(str(meta["email"]), otp)
    if hmac.compare_digest(candidate_hash, stored_hash):
        rate_key = f"{OTP_RATE_PREFIX}{str(meta['email']).strip().lower()}"
        await redis.delete(session_key, attempts_key, rate_key)
        return meta

    await redis.incr(attempts_key)
    await redis.expire(attempts_key, otp_ttl)
    return None
