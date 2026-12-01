"""
=============================================================================
Authentication API Router
=============================================================================
Endpoints for User Registration, Login, Logout, Profile queries,
6-digit Email OTP sign-in (Forgot Password), and optional password update.
"""

import logging
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Response, HTTPException, Depends
from config import ACCESS_TOKEN_EXPIRE_MINUTES, OTP_EXPIRE_MINUTES, OTP_MAX_ATTEMPTS
from schemas import AuthRequest, ForgotPasswordRequest, VerifyOtpRequest, SetPasswordRequest
from database import (
    create_user,
    get_user_by_email,
    get_vocab_stats,
    create_login_otp,
    get_latest_active_otp,
    increment_otp_attempts,
    mark_otp_used,
    update_user_password,
)
from auth import (
    hash_password,
    verify_password,
    hash_otp,
    verify_otp_hash,
    create_access_token,
    get_current_user,
)
from services.email_service import send_otp_email

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _set_session_cookie(response: Response, token: str) -> None:
    """Sets the HTTP-only JWT authentication cookie on the response."""
    response.set_cookie(
        key="access_token",
        value=f"Bearer {token}",
        httponly=True,
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        samesite="lax",
        secure=False,
    )


@router.post("/register")
async def register_user(auth_req: AuthRequest, response: Response):
    """Register a new user account with secure password hashing."""
    email = auth_req.email.strip().lower()
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(auth_req.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    existing = get_user_by_email(email)
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    hashed = hash_password(auth_req.password)
    user = create_user(email, hashed)
    if not user:
        raise HTTPException(status_code=500, detail="Could not create user account.")

    token = create_access_token({"sub": user["id"], "email": user["email"]})
    _set_session_cookie(response, token)
    return {"success": True, "user": {"id": user["id"], "email": user["email"]}}


@router.post("/login")
async def login_user(auth_req: AuthRequest, response: Response):
    """Authenticate an existing user and issue a secure session cookie."""
    email = auth_req.email.strip().lower()
    user = get_user_by_email(email)
    if not user or not verify_password(auth_req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_access_token({"sub": user["id"], "email": user["email"]})
    _set_session_cookie(response, token)
    return {"success": True, "user": {"id": user["id"], "email": user["email"]}}


@router.post("/forgot-password")
async def request_email_otp(payload: ForgotPasswordRequest):
    """
    Generate and email a 6-digit OTP for passwordless recovery sign-in.
    Returns a generic success message even if the email does not exist to prevent enumeration.
    """
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    user = get_user_by_email(email)
    if user:
        otp_code = f"{secrets.randbelow(1000000):06d}"
        otp_hash = hash_otp(otp_code)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=OTP_EXPIRE_MINUTES)
        create_login_otp(user["id"], otp_hash, expires_at)

        sent = await send_otp_email(email, otp_code)
        if not sent:
            logger.error(f"Failed to send OTP email to {email}")
            raise HTTPException(
                status_code=502,
                detail="Unable to send verification email right now. Please try again shortly.",
            )

    return {
        "success": True,
        "message": "If an account exists for that email, a 6-digit verification code has been sent.",
    }


@router.post("/verify-otp")
async def verify_email_otp(payload: VerifyOtpRequest, response: Response):
    """
    Verify the 6-digit OTP and sign the user in immediately without forcing a password change.
    Grants a 15-minute window in the JWT so the user can optionally set a new password.
    """
    email = payload.email.strip().lower()
    otp = payload.otp.strip()

    if len(otp) != 6 or not otp.isdigit():
        raise HTTPException(status_code=400, detail="Please enter a valid 6-digit code.")

    user = get_user_by_email(email)
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")

    record = get_latest_active_otp(user["id"])
    if not record or record["used"] or record["attempts"] >= OTP_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired verification code. Please request a new one.",
        )

    if datetime.now(timezone.utc) > record["expires_at"]:
        mark_otp_used(record["id"])
        raise HTTPException(
            status_code=400,
            detail="This verification code has expired. Please request a new one.",
        )

    if not verify_otp_hash(otp, record["otp_hash"]):
        attempts = increment_otp_attempts(record["id"], OTP_MAX_ATTEMPTS)
        if attempts >= OTP_MAX_ATTEMPTS:
            raise HTTPException(
                status_code=400,
                detail="Too many incorrect attempts. Please request a new verification code.",
            )
        remaining = OTP_MAX_ATTEMPTS - attempts
        raise HTTPException(
            status_code=400,
            detail=f"Incorrect verification code. {remaining} attempt(s) remaining.",
        )

    mark_otp_used(record["id"])
    otp_reset_until = int((datetime.now(timezone.utc) + timedelta(minutes=15)).timestamp())
    token = create_access_token(
        {"sub": user["id"], "email": user["email"], "otp_reset_until": otp_reset_until}
    )
    _set_session_cookie(response, token)

    return {
        "success": True,
        "user": {"id": user["id"], "email": user["email"]},
        "can_change_password": True,
    }


@router.post("/set-password")
async def set_new_password(
    payload: SetPasswordRequest,
    response: Response,
    user: dict = Depends(get_current_user),
):
    """
    Update password after OTP verification (no old password required within 15 mins)
    or by providing the current password.
    """
    if len(payload.new_password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    otp_reset_until = user.get("otp_reset_until")
    now_ts = int(datetime.now(timezone.utc).timestamp())
    has_otp_window = bool(otp_reset_until and now_ts <= int(otp_reset_until))

    if not has_otp_window:
        full_user = get_user_by_email(user["email"])
        if (
            not payload.current_password
            or not full_user
            or not verify_password(payload.current_password, full_user["password_hash"])
        ):
            raise HTTPException(
                status_code=403,
                detail="Please verify an email code or provide your current password to change it.",
            )

    new_hash = hash_password(payload.new_password)
    updated = update_user_password(user["id"], new_hash)
    if not updated:
        raise HTTPException(status_code=500, detail="Could not update password.")

    # Re-issue a standard session cookie (consumes the temporary OTP reset window)
    token = create_access_token({"sub": user["id"], "email": user["email"]})
    _set_session_cookie(response, token)
    return {"success": True, "message": "Password updated successfully."}


@router.post("/logout")
async def logout_user(response: Response):
    """Clear session cookie and log the user out."""
    response.delete_cookie("access_token")
    return {"success": True, "message": "Logged out successfully"}


@router.get("/me")
async def get_current_user_profile(user: dict = Depends(get_current_user)):
    """Fetch profile data and vocabulary summary statistics for the active user."""
    stats = get_vocab_stats(user["id"])
    return {
        "id": user["id"],
        "email": user["email"],
        "stats": stats,
    }
