import random
import httpx
import logging
from typing import Tuple
from supabase import create_client
from app.core.config import settings
from supabase_auth.errors import AuthApiError
from datetime import datetime, timezone, timedelta
from app.schemas.auth import RegisterRequest, AuthUser, LoginResponse, RegisterResponse
from app.services import wallet_service


def generate_otp(length: int = 6) -> str:
    """Generate a cryptographically random numeric OTP."""
    return "".join([str(random.SystemRandom().randint(0, 9)) for _ in range(length)])


def normalise_phone_number(phone: str, default_country_code: str = "233") -> str:
    """
    Normalise a phone number to international format without the '+'.
    If the user enters a local-format number starting with 0, the configured
    default country code is applied. Ghana remains the default launch market,
    but already-international numbers from other countries are preserved.
    Examples:
        0551234567  → 233551234567
        +2348012345678 → 2348012345678
        233551234567 → 233551234567
    """
    digits = "".join(filter(str.isdigit, phone))
    if digits.startswith("0"):
        return default_country_code + digits[1:]
    return digits


def normalise_ghana_number(phone: str) -> str:
    """Backward-compatible wrapper for existing imports."""
    return normalise_phone_number(phone)


def mask_phone(phone: str) -> str:
    """Return a masked display version, e.g. '+233 XX XXX 7645'."""
    digits = "".join(filter(str.isdigit, phone))
    last4 = digits[-4:] if len(digits) >= 4 else digits
    prefix = f"+{digits[:3]}" if len(digits) > 10 else "+XXX"
    return f"{prefix} XX XXX {last4}"


async def send_sms_otp(phone: str, otp: str) -> None:
    """
    Send an OTP via Arkesel SMS.
    Raises httpx.HTTPStatusError on any failure.
    """
    logger = logging.getLogger(__name__)

    international = normalise_phone_number(phone)
    # Arkesel expects the number with country code, no leading '+'
    recipient = international

    message = (
        f"Your eSusu verification code is {otp}. "
        f"It expires in 10 minutes. Do not share this code with anyone."
    )

    payload = {
        "sender": settings.ARKESEL_SENDER_ID,
        "message": message,
        "recipients": [recipient],
    }

    logger.info(
        "[arkesel] Sending OTP → recipient=%s sender_id=%s",
        recipient,
        settings.ARKESEL_SENDER_ID,
    )

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            "https://sms.arkesel.com/api/v2/sms/send",
            json=payload,
            headers={
                "api-key": settings.ARKESEL_API_KEY,
                "Content-Type": "application/json",
            },
        )

        # Always log the full Arkesel response for visibility
        logger.info(
            "[arkesel] Response → HTTP %s | body: %s",
            response.status_code,
            response.text,
        )

        # Raise on HTTP-level errors (401 bad key, 402 no credit, 422 bad payload, 5xx)
        response.raise_for_status()

        # Arkesel may return HTTP 200 with an application-level error inside the JSON body.
        # We always inspect the body — a 200 OK does NOT guarantee delivery was accepted.
        try:
            body = response.json()
            status = body.get("status", "")
            if str(status).lower() != "success":
                logger.error(
                    "[arkesel] Non-success status in 200 response — status=%s body=%s",
                    status,
                    body,
                )
                # Raise HTTPStatusError so the route handler's `except httpx.HTTPError`
                # catches this — NOT the `except ValueError` which is for "User not found".
                raise httpx.HTTPStatusError(
                    f"Arkesel rejected the message: status={status!r}",
                    request=response.request,
                    response=response,
                )
        except ValueError:
            # response.json() failed, meaning the body is not JSON.
            # We already logged response.text above, so just ignore.
            pass


async def issue_otp(db_pool, user_id: str) -> dict:
    """
    Generate an OTP, persist it to the users table, send it via SMS,
    and return the masked phone number for the frontend to display.

    Returns: {"masked_phone": str}
    Raises: ValueError | httpx.HTTPError
    """
    logger = logging.getLogger(__name__)

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT phone_number, otp_expires_at FROM users WHERE id = $1", user_id
        )

    if not row:
        raise ValueError("User not found")

    # --- Rate-limit guard ---------------------------------------------------
    # Prevent sending more than one OTP per 60 seconds.
    # otp_expires_at is set to (now + 5 min) when an OTP is issued, so
    # (otp_expires_at - 5 min) approximates when the last OTP was sent.
    if row["otp_expires_at"] is not None:
        expires_at_aware = row["otp_expires_at"].replace(tzinfo=timezone.utc)
        sent_at_approx = expires_at_aware - timedelta(minutes=30)
        cooldown_until = sent_at_approx + timedelta(seconds=60)
        if datetime.now(timezone.utc) < cooldown_until:
            seconds_left = int((cooldown_until - datetime.now(timezone.utc)).total_seconds())
            logger.warning(
                "[issue_otp] Rate-limited user %s — %ds remaining in cooldown",
                user_id, seconds_left,
            )
            raise ValueError(
                f"Please wait {seconds_left} seconds before requesting another code."
            )
    # -------------------------------------------------------------------------

    phone = row["phone_number"]
    otp = generate_otp()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)

    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET otp_code = $1, otp_expires_at = $2, otp_phone_number = NULL WHERE id = $3",
            otp,
            expires_at,
            user_id,
        )

    await send_sms_otp(phone, otp)

    return {"masked_phone": mask_phone(phone)}


async def issue_otp_to_phone(db_pool, user_id: str, phone: str) -> dict:
    """
    Generate an OTP for the authenticated user and send it to a specific phone
    number. Used before linking a new MoMo payout number.
    """
    logger = logging.getLogger(__name__)
    normalised_phone = normalise_phone_number(phone)
    if len(normalised_phone) < 9:
        raise ValueError("Enter a valid mobile money number.")

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT otp_expires_at FROM users WHERE id = $1", user_id
        )

    if not row:
        raise ValueError("User not found")

    if row["otp_expires_at"] is not None:
        expires_at_aware = row["otp_expires_at"].replace(tzinfo=timezone.utc)
        sent_at_approx = expires_at_aware - timedelta(minutes=30)
        cooldown_until = sent_at_approx + timedelta(seconds=60)
        if datetime.now(timezone.utc) < cooldown_until:
            seconds_left = int((cooldown_until - datetime.now(timezone.utc)).total_seconds())
            logger.warning(
                "[issue_otp_to_phone] Rate-limited user %s — %ds remaining in cooldown",
                user_id, seconds_left,
            )
            raise ValueError(
                f"Please wait {seconds_left} seconds before requesting another code."
            )

    otp = generate_otp()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)

    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET otp_code = $1, otp_expires_at = $2, otp_phone_number = $3 WHERE id = $4",
            otp,
            expires_at,
            normalised_phone,
            user_id,
        )

    await send_sms_otp(normalised_phone, otp)

    return {"masked_phone": mask_phone(normalised_phone)}


async def verify_otp(db_pool, user_id: str, otp_input: str) -> None:
    """
    Validate the submitted OTP against the stored value and expiry.
    On success, clears the OTP. Account/email confirmation is handled only by
    Supabase Auth and is deliberately not coupled to this phone verification.

    Raises: ValueError with a human-readable message on any failure.
    """
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT otp_code, otp_expires_at FROM users WHERE id = $1", user_id
        )

    if not row:
        raise ValueError("User not found")

    if not row["otp_code"]:
        raise ValueError("No OTP was issued. Please request a new code.")

    expires_at = row["otp_expires_at"]
    if expires_at is None or expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise ValueError("OTP has expired. Please request a new code.")

    if row["otp_code"] != otp_input:
        raise ValueError("Incorrect code. Please try again.")

    # Clear OTP from DB
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE users SET otp_code = NULL, otp_expires_at = NULL, otp_phone_number = NULL WHERE id = $1",
            user_id,
        )

async def verify_otp_for_phone(db_pool, user_id: str, otp_input: str, phone: str) -> None:
    """
    Validate an OTP and ensure it was issued for the exact phone number being
    linked. This prevents a code sent to one number from authorizing another.
    """
    normalised_phone = normalise_phone_number(phone)
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT otp_phone_number FROM users WHERE id = $1", user_id
        )

    if not row:
        raise ValueError("User not found")

    if row["otp_phone_number"] != normalised_phone:
        raise ValueError("Please request a new code for this mobile money number.")

    await verify_otp(db_pool, user_id, otp_input)


# ---------------------------------------------------------------------------
# Registration — create auth user + public profile
# ---------------------------------------------------------------------------

async def register_user(
    supabase_anon,
    supabase_admin,
    db_pool,
    data: RegisterRequest,
) -> RegisterResponse:
    """
    Sign up a Supabase Auth user through the normal email-confirmation flow and
    insert a matching public profile with the extra application fields.

    Returns a RegisterResponse with a confirmation message and the new user ID.
    Raises: ValueError on duplicate email; Exception on any other failure.
    """
    normalised_phone = normalise_phone_number(data.phone)
    normalised_whatsapp = normalise_phone_number(data.whatsapp)
    normalised_email = str(data.email).strip().lower()

    # Check application profiles first. Supabase deliberately obscures some
    # duplicate-email sign-up responses to prevent account enumeration.
    async with db_pool.acquire() as conn:
        existing_email = await conn.fetchval(
            "SELECT id FROM users WHERE LOWER(email) = LOWER($1)", normalised_email
        )
        if existing_email:
            raise ValueError("An account with this email already exists.")

        existing = await conn.fetchval(
            "SELECT id FROM users WHERE phone_number = $1", normalised_phone
        )
        if existing:
            raise ValueError("An account with this phone number already exists.")

    # Use the anon client so Supabase owns the standard confirmation-email flow.
    try:
        response = supabase_anon.auth.sign_up({
            "email": normalised_email,
            "password": data.password,
            "options": {
                "data": {
                    "full_name": data.full_name,
                    "phone": normalised_phone,
                    "whatsapp": normalised_whatsapp,
                },
            },
        })
    except AuthApiError as exc:
        # Supabase API error (e.g., duplicate email)
        msg = exc.message.lower() if hasattr(exc, "message") else str(exc).lower()
        if "already registered" in msg or "already exists" in msg or "unique" in msg:
            raise ValueError("An account with this email already exists.")
        # Pass the Supabase auth error message directly to the user
        raise ValueError(exc.message if hasattr(exc, "message") else str(exc))

    if response.user is None:
        raise ValueError("Account registration did not complete. Please try again.")

    user_id: str = response.user.id

    # A session at sign-up means Supabase email confirmation is disabled. Fail
    # closed so a dashboard configuration change cannot silently admit an
    # unverified account.
    if getattr(response, "session", None) is not None:
        try:
            supabase_admin.auth.admin.delete_user(user_id)
        except Exception as cleanup_exc:
            logging.getLogger(__name__).error(
                "[register_user] Failed to remove unverified auth user %s: %s",
                user_id,
                cleanup_exc,
                exc_info=True,
            )
        raise RuntimeError("Supabase email confirmation must be enabled.")

    try:
        async with db_pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO users (
                    id, full_name, email, phone_number, whatsapp_number
                ) VALUES ($1, $2, $3, $4, $5)
                """,
                user_id,
                data.full_name,
                normalised_email,
                normalised_phone,
                normalised_whatsapp,
            )

        await wallet_service.ensure_user_wallet(db_pool, user_id)
    except Exception as exc:
        logging.getLogger(__name__).error(
            "[register_user] Profile provisioning failed for user %s: %s",
            user_id,
            exc,
            exc_info=True,
        )

        # Compensate for the cross-system partial registration. Deleting the
        # public profile first also removes dependent rows where DB cascades are
        # configured; deleting the auth user prevents a stranded login.
        try:
            async with db_pool.acquire() as conn:
                await conn.execute("DELETE FROM users WHERE id = $1", user_id)
        except Exception as cleanup_exc:
            logging.getLogger(__name__).error(
                "[register_user] Failed to clean up profile %s: %s",
                user_id,
                cleanup_exc,
                exc_info=True,
            )
        try:
            supabase_admin.auth.admin.delete_user(user_id)
        except Exception as cleanup_exc:
            logging.getLogger(__name__).error(
                "[register_user] Failed to clean up auth user %s: %s",
                user_id,
                cleanup_exc,
                exc_info=True,
            )
        raise

    return RegisterResponse(
        message="Account created. Please verify your email to continue.",
        user_id=user_id,
    )


# ---------------------------------------------------------------------------
# Login — sign in with email + password, return tokens
# ---------------------------------------------------------------------------


def login_user(supabase_anon, email: str, password: str) -> Tuple[AuthUser, str, str]:
    """
    Sign in with email and password using the Supabase anon client.
    Returns (user, access_token, refresh_token).

    Raises: ValueError with a human-readable message on auth failure.
    """
    try:
        response = supabase_anon.auth.sign_in_with_password({
            "email": email,
            "password": password,
        })
    except Exception as exc:
        msg = str(exc).lower()
        if "invalid" in msg or "credentials" in msg or "password" in msg:
            raise ValueError("Invalid email or password.")
        raise

    session = response.session
    user = response.user

    auth_user = AuthUser(
        id=user.id,
        email=user.email,
        full_name=user.user_metadata.get("full_name"),
        phone=user.user_metadata.get("phone"),
    )
    return auth_user, session.access_token, session.refresh_token


def refresh_user_session(supabase_anon, refresh_token: str) -> Tuple[str, str]:
    """
    Exchange a refresh token for a fresh access/refresh token pair.

    Raises: ValueError with a user-facing message when refresh fails.
    """
    try:
        response = supabase_anon.auth.refresh_session(refresh_token)
    except Exception as exc:
        msg = str(exc).lower()
        if "refresh" in msg or "session" in msg or "expired" in msg or "invalid" in msg:
            raise ValueError("Session expired. Please log in again.") from exc
        raise

    session = response.session
    if not session or not session.access_token or not session.refresh_token:
        raise ValueError("Session expired. Please log in again.")

    return session.access_token, session.refresh_token


# ---------------------------------------------------------------------------
# Google OAuth helpers
# ---------------------------------------------------------------------------

async def check_google_profile(db_pool, user_id: str) -> dict | None:
    """
    Return the public.users row if it exists for this Supabase user ID.
    Used by the OAuth callback to populate the Zustand store and redirect.
    """
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM users WHERE id = $1", user_id
        )
    return dict(row) if row else None


async def complete_google_profile(
    db_pool,
    user_id: str,
    full_name: str,
    phone: str,
    whatsapp: str,
    email: str,
) -> dict:
    """
    Upsert a public.users profile for a Google OAuth user.
    Called once after the user fills in phone + WhatsApp on the
    complete-profile page.

    Returns a dict with basic user info for the auth store.
    Raises ValueError if phone number is already registered to another account.
    """
    logger = logging.getLogger(__name__)

    normalised_phone = normalise_phone_number(phone)
    normalised_whatsapp = normalise_phone_number(whatsapp)

    # Guard: phone must not belong to a different account
    async with db_pool.acquire() as conn:
        existing = await conn.fetchval(
            "SELECT id FROM users WHERE phone_number = $1 AND id != $2",
            normalised_phone,
            user_id,
        )
    if existing:
        raise ValueError("An account with this phone number already exists.")

    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO users (id, full_name, email, phone_number, whatsapp_number)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (id) DO UPDATE
                SET full_name       = EXCLUDED.full_name,
                    phone_number    = EXCLUDED.phone_number,
                    whatsapp_number = EXCLUDED.whatsapp_number
            """,
            user_id,
            full_name,
            email,
            normalised_phone,
            normalised_whatsapp,
        )

    await wallet_service.ensure_user_wallet(db_pool, user_id)

    logger.info("[google] Profile upserted for user %s", user_id)

    return {
        "id": user_id,
        "email": email,
        "full_name": full_name,
        "phone": normalised_phone,
    }

async def delete_user_account(db_pool, user_id: str) -> None:
    """
    Deletes the user from Supabase Auth, which will cascade to public.users.
    If the user has active circles or constraints (ON DELETE RESTRICT),
    this will check first and throw a ValueError.
    """
    
    async with db_pool.acquire() as conn:
        # Check for groups where user is admin
        is_admin = await conn.fetchval("SELECT 1 FROM groups WHERE admin_id = $1 LIMIT 1", user_id)
        if is_admin:
            raise ValueError("Cannot delete account: You are the admin of an active circle. Please transfer ownership or delete the circle first.")
            
        # Check for group memberships
        is_member = await conn.fetchval("SELECT 1 FROM group_members WHERE user_id = $1 LIMIT 1", user_id)
        if is_member:
            raise ValueError("Cannot delete account: You are a member of an active circle. Please leave the circle first.")
            
    # If no constraints, proceed with deletion
    supabase_admin = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_KEY)
    response = supabase_admin.auth.admin.delete_user(user_id)
    # If successful, it deletes the user from auth.users, and ON DELETE CASCADE wipes them from public.users.
