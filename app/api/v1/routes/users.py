from fastapi import APIRouter, HTTPException, Depends, status, UploadFile, File
import logging
import uuid
import mimetypes

from app.schemas.user import (
    LinkPayoutMethodRequest,
    LinkPayoutMethodResponse,
    SendPayoutLinkOtpRequest,
    UnlinkPayoutMethodRequest,
    UpdateProfileRequest,
)
from app.schemas.reputation import TrustScoreResponse
from app.services import user_service, auth_service, reputation_service
from app.api.v1.routes.auth import get_supabase_admin
from app.core.dependencies import get_current_user_payload
from app.db.session import get_pool

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/me/trust-score", response_model=TrustScoreResponse, status_code=status.HTTP_200_OK)
async def get_my_trust_score(user_payload: dict = Depends(get_current_user_payload)):
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found")

    try:
        pool = await get_pool()
        return await reputation_service.get_user_trust_score(pool, user_id)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        logger.error("[get_my_trust_score] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to fetch trust score.")

@router.patch("/me/payout-method", response_model=LinkPayoutMethodResponse, status_code=status.HTTP_200_OK)
async def update_payout_method(
    payload: LinkPayoutMethodRequest,
    user_payload: dict = Depends(get_current_user_payload)
):
    """
    Updates the authenticated user's payout method (MoMo or Bank Account).
    """
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found in token")

    try:
        pool = await get_pool()
        if payload.link_type == "momo":
            if not payload.otp:
                raise ValueError("OTP is required to link a mobile money number.")
            supabase_admin = get_supabase_admin()
            await auth_service.verify_otp_for_phone(pool, supabase_admin, user_id, payload.otp, payload.momo_number or "")

        result = await user_service.link_payout_method(pool, user_id, payload)
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[update_payout_method] Error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update payout method. Please try again later.",
        )

@router.post("/me/payout-method/link/send-otp", status_code=status.HTTP_200_OK)
async def send_payout_link_otp(
    payload: SendPayoutLinkOtpRequest,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Sends an OTP to the MoMo number being linked so the user proves ownership
    before the payout method is saved.
    """
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found")

    try:
        pool = await get_pool()
        result = await auth_service.issue_otp_to_phone(pool, user_id, payload.momo_number)
        return {"success": True, "masked_phone": result["masked_phone"]}
    except ValueError as e:
        msg = str(e)
        if msg.startswith("Please wait"):
            raise HTTPException(status_code=429, detail=msg)
        raise HTTPException(status_code=400, detail=msg)
    except Exception as e:
        logger.error("[send_payout_link_otp] Error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to send OTP.")

@router.post("/me/payout-method/send-otp", status_code=status.HTTP_200_OK)
async def send_unlink_otp(user_payload: dict = Depends(get_current_user_payload)):
    """
    Generates and sends an OTP to the user's registered phone number to authorize unlinking.
    """
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found")
        
    try:
        pool = await get_pool()
        result = await auth_service.issue_otp(pool, user_id)
        return {"success": True, "masked_phone": result["masked_phone"]}
    except ValueError as e:
        msg = str(e)
        if msg.startswith("Please wait"):
            raise HTTPException(status_code=429, detail=msg)
        raise HTTPException(status_code=400, detail=msg)
    except Exception as e:
        logger.error("[send_unlink_otp] Error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to send OTP.")

@router.delete("/me/payout-method", status_code=status.HTTP_200_OK)
async def remove_payout_method(
    payload: UnlinkPayoutMethodRequest,
    user_payload: dict = Depends(get_current_user_payload)
):
    """
    Verifies the OTP and removes the user's currently linked payout method.
    """
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found")
        
    try:
        pool = await get_pool()
        supabase_admin = get_supabase_admin()
        
        # Verify OTP first
        await auth_service.verify_otp(pool, supabase_admin, user_id, payload.otp)
        
        # Unlink the account
        result = await user_service.unlink_payout_method(pool, user_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[remove_payout_method] Error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to remove payout method.")

@router.post("/me/profile/send-otp", status_code=status.HTTP_200_OK)
async def send_profile_edit_otp(user_payload: dict = Depends(get_current_user_payload)):
    """
    Generates and sends an OTP to the user's registered phone number to authorize profile edits.
    """
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found")
        
    try:
        pool = await get_pool()
        result = await auth_service.issue_otp(pool, user_id)
        return {"success": True, "masked_phone": result["masked_phone"]}
    except ValueError as e:
        msg = str(e)
        if msg.startswith("Please wait"):
            raise HTTPException(status_code=429, detail=msg)
        raise HTTPException(status_code=400, detail=msg)
    except Exception as e:
        logger.error("[send_profile_edit_otp] Error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to send OTP.")

@router.patch("/me/profile", status_code=status.HTTP_200_OK)
async def update_user_profile(
    payload: UpdateProfileRequest,
    user_payload: dict = Depends(get_current_user_payload)
):
    """
    Verifies OTP and updates the user's profile details.
    """
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found")
        
    try:
        pool = await get_pool()
        supabase_admin = get_supabase_admin()
        
        # Verify OTP first
        await auth_service.verify_otp(pool, supabase_admin, user_id, payload.otp)
        
        # Update the profile
        result = await user_service.update_profile(pool, supabase_admin, user_id, payload.model_dump())
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[update_user_profile] Error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update profile.")

@router.post("/me/avatar", status_code=status.HTTP_200_OK)
async def upload_avatar(
    file: UploadFile = File(...),
    user_payload: dict = Depends(get_current_user_payload)
):
    """
    Uploads the user's avatar to Supabase Storage using the service-role key,
    which bypasses RLS. Returns the public URL for the uploaded image.
    """
    user_id = user_payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID not found")

    # Validate file type
    allowed_types = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    content_type = file.content_type or mimetypes.guess_type(file.filename or "")[0] or ""
    if content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Only JPEG, PNG, WebP, or GIF images are allowed.")

    # Validate file size (max 2MB)
    contents = await file.read()
    if len(contents) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File size must be under 2MB.")

    # Generate a unique filename
    ext = content_type.split("/")[-1]
    file_path = f"{user_id}/{uuid.uuid4()}.{ext}"

    try:
        supabase_admin = get_supabase_admin()

        # Upload using the admin client (service-role key bypasses RLS)
        response = supabase_admin.storage.from_("avatars").upload(
            file_path,
            contents,
            file_options={"content-type": content_type, "upsert": "true"}
        )

        # Get the public URL
        public_url_data = supabase_admin.storage.from_("avatars").get_public_url(file_path)
        return {"success": True, "avatar_url": public_url_data}

    except Exception as e:
        logger.error("[upload_avatar] Error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to upload avatar: {str(e)}")

@router.get("/{user_id}/public-profile", status_code=status.HTTP_200_OK)
async def get_public_profile(
    user_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Get public profile information for a user (e.g. name, trust score, groups joined).
    """
    pool = await get_pool()
    try:
        user = await user_service.get_user_by_id(pool, user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        
        # Calculate total groups joined
        async with pool.acquire() as conn:
            groups_count = await conn.fetchval(
                "SELECT COUNT(*) FROM group_members WHERE user_id = $1", user_id
            )
            
        return {
            "id": user["id"],
            "full_name": user["full_name"],
            "trust_score": user["trust_score"],
            "kyc_status": user["kyc_status"],
            "groups_joined": groups_count or 0
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[get_public_profile] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch profile.")
