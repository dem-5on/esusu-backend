from fastapi import APIRouter, HTTPException, BackgroundTasks, status, Depends, Response, Request, UploadFile, File, Form
import logging
from supabase import create_client, Client
from app.core.config import settings
from app.core.auth_session import clear_auth_cookies, set_auth_cookies
from app.core.dependencies import get_current_user_payload
from app.core.security import TokenExpiredError, verify_supabase_token
from app.core.limiter import limiter
from app.db.session import get_pool
from app.services import auth_service
from app.services import kyc_service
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
from app.schemas.kyc import KycStatusResponse, KycUploadResponse
import httpx

logger = logging.getLogger(__name__)
router = APIRouter()


def _profile_response(profile: dict) -> dict:
    payout_method_type = profile.get("payout_method_type")
    has_linked_payout = bool(
        (payout_method_type == "momo" and profile.get("momo_number"))
        or (payout_method_type == "bank" and profile.get("bank_account_number"))
    )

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
        "hasMomoLinked": has_linked_payout,
        "payoutMethodType": payout_method_type if has_linked_payout else None,
        "momoProvider": profile.get("momo_provider") if has_linked_payout else None,
        "momoNumber": profile.get("momo_number") if has_linked_payout else None,
        "bankId": profile.get("bank_id") if has_linked_payout else None,
        "bankAccountName": profile.get("bank_account_name") if has_linked_payout else None,
        "bankAccountNumber": profile.get("bank_account_number") if has_linked_payout else None,
        "createdAt": str(profile.get("created_at", "")),
    }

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

        set_auth_cookies(response, access_token, refresh_token)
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
                "user": _profile_response(profile),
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
        clear_auth_cookies(response)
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
    Receives the access token pair from the frontend OAuth callback
    and stores it in HttpOnly cookies.
    """
    try:
        verify_supabase_token(body.access_token)
    except TokenExpiredError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    except HTTPException:
        raise
        
    set_auth_cookies(response, body.access_token, body.refresh_token)
    return {"success": True}


@router.post("/kyc/upload", response_model=KycUploadResponse, status_code=status.HTTP_200_OK)
async def upload_kyc(
    ghana_card_number: str = Form(...),
    consent: bool = Form(...),
    ghana_card_image: UploadFile = File(...),
    selfie_image: UploadFile = File(...),
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Submit KYC documents. The route is provider-neutral; kyc_service owns
    storage, provider selection, and persistence.
    """
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found in token")

    try:
        pool = await get_pool()
        supabase_admin = get_supabase_admin()
        return await kyc_service.submit_kyc(
            pool=pool,
            supabase_admin=supabase_admin,
            user_id=user_id,
            ghana_card_number=ghana_card_number,
            document_file=ghana_card_image,
            selfie_file=selfie_image,
            consent=consent,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except httpx.HTTPError as e:
        logger.error("[kyc/upload] Provider error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="KYC provider is unavailable. Please try again later.")
    except Exception as e:
        logger.error("[kyc/upload] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to submit KYC.")


@router.get("/kyc/status", response_model=KycStatusResponse, status_code=status.HTTP_200_OK)
async def get_kyc_status(user_payload: dict = Depends(get_current_user_payload)):
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found in token")

    try:
        pool = await get_pool()
        return await kyc_service.get_kyc_status(pool, user_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        logger.error("[kyc/status] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch KYC status.")

@router.post("/logout", status_code=status.HTTP_200_OK)
async def logout(response: Response):
    """
    Clears the HttpOnly access_token cookie.
    """
    clear_auth_cookies(response)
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

        return _profile_response(profile)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[me] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Something went wrong.")
