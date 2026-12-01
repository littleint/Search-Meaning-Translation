"""
=============================================================================
Transactional Email Service (Brevo HTTP API)
=============================================================================
Sends 6-digit verification codes via Brevo's HTTPS REST API (Port 443),
which works reliably on Render Free Tier where outbound SMTP is blocked.
"""

import logging
import httpx
from config import BREVO_API_KEY, FROM_EMAIL, FROM_NAME, OTP_EXPIRE_MINUTES

logger = logging.getLogger(__name__)

BREVO_EMAIL_URL = "https://api.brevo.com/v3/smtp/email"


async def send_otp_email(to_email: str, otp_code: str) -> bool:
    """Send a 6-digit login/recovery OTP email via Brevo API."""
    if not BREVO_API_KEY or not FROM_EMAIL:
        logger.warning(
            "BREVO_API_KEY or FROM_EMAIL is not configured. "
            "OTP email was not dispatched."
        )
        return False

    html_content = f"""
    <div style="background-color:#FAF7F2;padding:32px 16px;font-family:'Plus Jakarta Sans',Arial,sans-serif;color:#1C1917;">
      <div style="max-width:460px;margin:0 auto;background:#FFFFFF;border:1px solid #E7E2D8;border-radius:16px;padding:32px;">
        <div style="text-align:center;margin-bottom:24px;">
          <div style="font-family:Georgia,serif;font-size:22px;font-weight:bold;color:#1C1917;">LinguaVault</div>
          <div style="font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#78716C;margin-top:4px;">The Editorial Lexicon</div>
        </div>
        <p style="font-size:14px;line-height:1.6;color:#44403C;margin:0 0 16px;">
          Use the 6-digit verification code below to sign in to your LinguaVault account. You can choose to keep your existing password or set a new one after signing in.
        </p>
        <div style="background:#FAF7F2;border:1px solid #E7E2D8;border-radius:12px;padding:18px;text-align:center;margin:20px 0;">
          <div style="font-size:11px;font-weight:bold;letter-spacing:2px;text-transform:uppercase;color:#B45309;margin-bottom:6px;">Verification Code</div>
          <div style="font-family:monospace;font-size:32px;font-weight:bold;letter-spacing:8px;color:#1C1917;">{otp_code}</div>
        </div>
        <p style="font-size:12px;color:#78716C;line-height:1.5;margin:16px 0 0;">
          This code expires in <strong>{OTP_EXPIRE_MINUTES} minutes</strong>. If you did not request this code, you can safely ignore this email.
        </p>
      </div>
    </div>
    """

    payload = {
        "sender": {"name": FROM_NAME or "LinguaVault", "email": FROM_EMAIL},
        "to": [{"email": to_email}],
        "subject": f"Your LinguaVault verification code: {otp_code}",
        "htmlContent": html_content,
        "textContent": (
            f"Your LinguaVault verification code is: {otp_code}\n\n"
            f"It expires in {OTP_EXPIRE_MINUTES} minutes. "
            "If you did not request this code, please ignore this email."
        ),
    }

    headers = {
        "api-key": BREVO_API_KEY,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(BREVO_EMAIL_URL, json=payload, headers=headers)
            if 200 <= resp.status_code < 300:
                return True
            logger.error(f"Brevo API returned {resp.status_code}: {resp.text}")
            return False
    except Exception as e:
        logger.error(f"Failed to send OTP email via Brevo: {e}")
        return False
