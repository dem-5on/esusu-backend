import uuid
import logging
import mimetypes
from pydantic import BaseModel
from app.db.session import get_pool
from app.api.v1.routes.auth import get_supabase_admin
from app.services import group_service, invite_service
from app.core.dependencies import get_current_user_payload
from app.schemas.group import GroupCloseActionResponse, GroupCreate, GroupResponse, GroupUpdate
from fastapi import APIRouter, HTTPException, Depends, status, UploadFile, File

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/", response_model=GroupResponse, status_code=status.HTTP_201_CREATED)
async def create_group(
    payload: GroupCreate,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Create a new susu circle. The authenticated user becomes the group admin
    and is automatically enrolled as the last member in the payout order.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        group = await group_service.create_group(pool, user_id, payload)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    except Exception as e:
        logger.error("[create_group] Unexpected error: %s", e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create group.")

    return group


@router.get("/", response_model=list[GroupResponse], status_code=status.HTTP_200_OK)
async def list_my_groups(
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Return all groups the authenticated user belongs to.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        groups = await group_service.get_user_groups(pool, user_id)
    except Exception as e:
        logger.error("[list_my_groups] Unexpected error: %s", e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to retrieve groups.")

    return groups


@router.get("/{group_id}", response_model=GroupResponse, status_code=status.HTTP_200_OK)
async def get_group(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Return a single group by ID. The authenticated user must be a member.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        group = await group_service.get_group_by_id(pool, group_id, user_id)
    except Exception as e:
        logger.error("[get_group] Unexpected error: %s", e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to retrieve group.")

    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Group not found or you are not a member.")

    return group


@router.put("/{group_id}", response_model=GroupResponse, status_code=status.HTTP_200_OK)
async def update_group(
    group_id: str,
    payload: GroupUpdate,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Updates a single group's settings. The authenticated user must be the admin.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        group = await group_service.update_group(pool, group_id, user_id, payload)
        return group
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        logger.error("[update_group] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to update group.")


@router.post("/{group_id}/start", response_model=GroupResponse, status_code=status.HTTP_200_OK)
async def start_group_cycle(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Starts a fully formed group. Only the admin can do this, and all member
    slots must be filled before the cycle can begin.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        group = await group_service.start_group_cycle(pool, group_id, user_id)
        return group
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[start_group_cycle] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to start group cycle.")


@router.post("/{group_id}/close/request", response_model=GroupCloseActionResponse, status_code=status.HTTP_200_OK)
async def request_group_close(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")
    try:
        return await group_service.request_group_close(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[request_group_close] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to request group closure.")


@router.post("/{group_id}/close/approve", response_model=GroupCloseActionResponse, status_code=status.HTTP_200_OK)
async def approve_group_close(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")
    try:
        return await group_service.approve_group_close(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[approve_group_close] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to approve group closure.")


@router.post("/{group_id}/close/finalize", response_model=GroupCloseActionResponse, status_code=status.HTTP_200_OK)
async def finalize_group_close(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")
    try:
        return await group_service.finalize_group_close(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[finalize_group_close] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to finalize group closure.")


# ---------------------------------------------------------------------------
@router.get("/{group_id}/members", status_code=status.HTTP_200_OK)
async def get_group_members(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Returns the list of members in the group. The user must be a member of the group.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    # verify user is member
    group = await group_service.get_group_by_id(pool, group_id, user_id)
    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Group not found or you are not a member.")

    try:
        members = await group_service.get_group_members(pool, group_id)
        return members
    except Exception as e:
        logger.error("[get_group_members] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch members.")


# ---------------------------------------------------------------------------
# POST /groups/photo — upload a group photo
# ---------------------------------------------------------------------------
@router.post("/photo", status_code=status.HTTP_200_OK)
async def upload_group_photo(
    file: UploadFile = File(...),
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Uploads a group photo to Supabase Storage using the service-role key,
    which bypasses RLS. Returns the public URL for the uploaded image.
    """
    user_id = user_payload.get("sub")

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

        # Upload using the admin client
        response = supabase_admin.storage.from_("group_photos").upload(
            file_path,
            contents,
            file_options={"content-type": content_type, "upsert": "true"}
        )

        # Get the public URL
        public_url_data = supabase_admin.storage.from_("group_photos").get_public_url(file_path)
        return {"success": True, "photo_url": public_url_data}

    except Exception as e:
        logger.error("[upload_group_photo] Error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to upload group photo: {str(e)}")


# ---------------------------------------------------------------------------
# POST /groups/:id/invite — generate a shareable invite link
# ---------------------------------------------------------------------------
@router.post("/{group_id}/invite", status_code=status.HTTP_201_CREATED)
async def generate_invite(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Generate a personal invite link for this group.
    - Admin always generates level-1 invites.
    - Level 1 members generate level-2 invites (requires admin approval on accept).
    - Level 2 members generate level-3 invites (requires admin approval on accept).
    - Level 3 members CANNOT invite anyone.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")
    try:
        invite = await invite_service.generate_invite(pool, group_id, user_id)
        return {"invite_token": invite["token"], "invite_level": invite["invite_level"],
                "expires_at": invite["expires_at"], "requires_approval": invite["requires_admin_approval"]}
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[generate_invite] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to generate invite.")


# ---------------------------------------------------------------------------
# GET /groups/:id/members/pending — list members awaiting admin approval
# ---------------------------------------------------------------------------
@router.get("/{group_id}/members/pending", status_code=status.HTTP_200_OK)
async def get_pending_members(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """Admin only: list members in 'pending_approval' status."""
    pool = await get_pool()
    user_id = user_payload.get("sub")
    try:
        members = await invite_service.get_pending_members(pool, group_id, user_id)
        return members
    except (ValueError, PermissionError) as e:
        code = status.HTTP_403_FORBIDDEN if isinstance(e, PermissionError) else status.HTTP_404_NOT_FOUND
        raise HTTPException(status_code=code, detail=str(e))
    except Exception as e:
        logger.error("[get_pending_members] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to list pending members.")


# ---------------------------------------------------------------------------
# POST /groups/:id/members/review — admin approves or rejects a pending member
# ---------------------------------------------------------------------------
class MemberReviewRequest(BaseModel):
    user_id: str
    approve: bool

@router.post("/{group_id}/members/review", status_code=status.HTTP_200_OK)
async def review_pending_member(
    group_id: str,
    body: MemberReviewRequest,
    user_payload: dict = Depends(get_current_user_payload),
):
    """Admin only: approve or reject a pending member."""
    pool = await get_pool()
    admin_id = user_payload.get("sub")
    try:
        result = await invite_service.admin_review_member(pool, group_id, admin_id, body.user_id, body.approve)
        return result
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[review_pending_member] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to review member.")
