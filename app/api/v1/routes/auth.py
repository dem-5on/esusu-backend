from fastapi import APIRouter, HTTPException, BackgroundTasks, status, Depends, Response, Request
import logging
from supabase import create_client, Client
from app.core.config import settings
from app.core.dependencies import get_current_user_payload
from app.core.security import verify_supabase_token
from app.core.limiter import limiter
from app.db.session import get_pool
from app.services import auth_service
from app.schemas.auth import (
    RegisterRequest, RegisterResponse,
    LoginRequest, LoginResponse,
    SendOTPRequest, SendOTPResponse,
    VerifyOTPRequest, VerifyOTPResponse,
    SupabaseSmsWebhookPayload,
    CompleteGoogleProfileRequest, CompleteGoogleProfileResponse,
    CheckGoogleProfileResponse,
    SessionRequest,
)
import httpx

logger = logging.getLogger(__name__)
router = APIRouter()

# True when running locally (http://localhost) — cookies must NOT be secure
# because the browser only sends secure cookies over HTTPS.
is_dev = settings.APP_ENV == "development"


# ---------------------------------------------------------------------------
# Supabase clients
# ---------------------------------------------------------------------------

def get_supabase_admin() -> Client:
    """Admin client — bypasses RLS. Use ONLY for privileged operations."""
    return create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_KEY)


def get_supabase_anon() -> Client:
    """Anon client — uses the public anon key for user-facing auth calls."""
    return create_client(settings.SUPABASE_URL, settings.SUPABASE_ANON_KEY)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
async def register(request: Request, body: RegisterRequest):
    try:
        pool = await get_pool()
        supabase_admin = get_supabase_admin()
        result = await auth_service.register_user(supabase_admin, pool, body)
        return result
    except ValueError as e:
        # User-facing errors (e.g. duplicate email) — safe to show
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except Exception as e:
        # Internal errors — log privately, never expose stack trace or infra details
        logger.error("[register] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Something went wrong. Please try again later.",
        )


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

@router.post("/login", response_model=LoginResponse)
@limiter.limit("5/minute")
async def login(request: Request, body: LoginRequest, response: Response):
    try:
        supabase_anon = get_supabase_anon()
        user, access_token, refresh_token = auth_service.login_user(supabase_anon, body.email, body.password)
        
        # Set HttpOnly cookie
        response.set_cookie(
            key="access_token",
            value=access_token,
            httponly=True,
            secure=not is_dev,   # False on localhost, True in production
            samesite="lax",
            path="/",            # MUST be "/" so the cookie is sent to ALL routes
            max_age=7 * 24 * 60 * 60  # 7 days
        )
        
        return LoginResponse(user=user)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    except Exception as e:
        logger.error("[login] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Something went wrong. Please try again later.",
        )


# ---------------------------------------------------------------------------
# OTP Endpoints
# ---------------------------------------------------------------------------

@router.post("/send-otp", response_model=SendOTPResponse)
@limiter.limit("5/minute")
async def send_otp(request: Request, body: SendOTPRequest):
    try:
        pool = await get_pool()
        result = await auth_service.issue_otp(pool, body.user_id)
        return SendOTPResponse(success=True, masked_phone=result["masked_phone"])
    except ValueError as e:
        msg = str(e)
        if msg.startswith("Please wait"):
            raise HTTPException(status_code=429, detail=msg)
        raise HTTPException(status_code=404, detail=msg)
    except httpx.HTTPError as e:
        logger.error("[send-otp] SMS delivery failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail="Failed to deliver OTP. Please try again.")
    except Exception as e:
        logger.error("[send-otp] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Something went wrong. Please try again later.")


@router.post("/verify-otp", response_model=VerifyOTPResponse)
@limiter.limit("5/minute")
async def verify_otp(request: Request, body: VerifyOTPRequest):
    try:
        pool = await get_pool()
        supabase_admin = get_supabase_admin()
        await auth_service.verify_otp(pool, supabase_admin, body.user_id, body.otp)
        return VerifyOTPResponse(success=True)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("[verify-otp] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Something went wrong. Please try again later.")


# ---------------------------------------------------------------------------
# Supabase Webhook
# ---------------------------------------------------------------------------

async def _send_sms_background(phone: str, otp: str):
    try:
        await auth_service.send_sms_otp(phone, otp)
    except Exception as e:
        logger.error("[webhook] SMS delivery failed: %s", e, exc_info=True)


@router.post("/webhook/whatsapp-otp")
async def whatsapp_otp_webhook(
    payload: SupabaseSmsWebhookPayload,
    background_tasks: BackgroundTasks,
):
    background_tasks.add_task(
        _send_sms_background, payload.user.phone, payload.sms.otp
    )
    return {"status": "success", "message": "OTP queued for delivery"}


# ---------------------------------------------------------------------------
# Google OAuth
# ---------------------------------------------------------------------------

@router.get("/google/check-profile")
async def google_check_profile(user_id: str):
    """
    Called by the OAuth callback page immediately after the code exchange.
    Returns whether a public.users profile row exists for the given Supabase
    user ID so the frontend can route the user to the dashboard or the
    complete-profile form.
    """
    try:
        pool = await get_pool()
        profile = await auth_service.check_google_profile(pool, user_id)
        if profile:
            return {
                "has_profile": True,
                "user": {
                    "id": profile["id"],
                    "fullName": profile["full_name"],
                    "phone": profile.get("phone"),
                    "kycStatus": profile.get("kyc_status", "not_submitted"),
                    "trustScore": profile.get("trust_score", 0),
                    "hasPinSet": profile.get("has_pin_set", False),
                    "hasMomoLinked": profile.get("has_momo_linked", False),
                    "createdAt": str(profile.get("created_at", ""))
                }
            }
        return {"has_profile": False}
    except Exception as e:
        logger.error("[google/check-profile] Error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Something went wrong.")


@router.post(
    "/google/complete-profile",
    response_model=CompleteGoogleProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def google_complete_profile(body: CompleteGoogleProfileRequest):
    """
    Upserts the public.users profile for a new Google OAuth user.
    Called once from the /complete-profile page after the user provides
    their phone and WhatsApp number.
    """
    try:
        pool = await get_pool()
        user_data = await auth_service.complete_google_profile(
            pool,
            user_id=body.user_id,
            full_name=body.full_name,
            phone=body.phone,
            whatsapp=body.whatsapp,
            email=body.email,
        )
        return CompleteGoogleProfileResponse(
            success=True,
            user=auth_service.AuthUser(
                id=user_data["id"],
                email=user_data["email"],
                full_name=user_data["full_name"],
                phone=user_data["phone"],
            ),
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except Exception as e:
        logger.error("[google/complete-profile] Error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Something went wrong. Please try again.",
        )

@router.delete("/me", status_code=status.HTTP_200_OK)
async def delete_my_account(response: Response, payload: dict = Depends(get_current_user_payload)):
    """
    Deletes the currently authenticated user's account.
    """
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="User ID not found in token")

    try:
        pool = await get_pool()
        await auth_service.delete_user_account(pool, user_id)
        response.delete_cookie("access_token", path="/")
        return {"success": True, "message": "Account deleted successfully."}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[delete_my_account] Error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete account. Please try again later.",
        )

@router.post("/session", status_code=status.HTTP_200_OK)
async def set_session(body: SessionRequest, response: Response):
    """
    Receives the access_token from the frontend OAuth callback
    and sets it as an HttpOnly cookie.
    """
    try:
        verify_supabase_token(body.access_token)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    except HTTPException:
        raise
        
    response.set_cookie(
        key="access_token",
        value=body.access_token,
        httponly=True,
        secure=not is_dev,   # False on localhost, True in production
        samesite="lax",
        path="/",            # MUST be "/" so the cookie is sent to ALL routes
        max_age=30 * 24 * 60 * 60  # 30 days
    )
    return {"success": True}

@router.post("/logout", status_code=status.HTTP_200_OK)
async def logout(response: Response):
    """
    Clears the HttpOnly access_token cookie.
    """
    response.delete_cookie("access_token", path="/")
    return {"success": True}


@router.get("/me", status_code=status.HTTP_200_OK)
async def get_me(request: Request, payload: dict = Depends(get_current_user_payload)):
    """
    Reads the HttpOnly cookie, verifies the token, then fetches the
    public.users profile so the frontend can re-hydrate the auth store
    on a hard refresh.
    """
    logger.info("[me] cookies_keys=%s", list(request.cookies.keys()))
    logger.info("[me] payload=%s", payload)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="User ID not found in token")

    try:
        pool = await get_pool()
        profile = await auth_service.check_google_profile(pool, user_id)
        if not profile:
            raise HTTPException(status_code=404, detail="Profile not found")

        return {
            "id": profile["id"],
            "fullName": profile.get("full_name") or "",
            "email": profile.get("email") or "",
            "phone": profile.get("phone_number") or "",
            "whatsapp": profile.get("whatsapp_number") or "",
            "avatarUrl": profile.get("avatar_url") or "",
            "kycStatus": profile.get("kyc_status", "not_submitted"),
            "trustScore": profile.get("trust_score", 0),
            "hasPinSet": profile.get("has_pin_set", False),
            "hasMomoLinked": profile.get("has_momo_linked", False),
            "createdAt": str(profile.get("created_at", "")),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[me] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Something went wrong.")
