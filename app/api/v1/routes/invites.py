from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel
import logging

from app.services import invite_service
from app.core.dependencies import get_current_user_payload
from app.db.session import get_pool

logger = logging.getLogger(__name__)
router = APIRouter()


# ---------------------------------------------------------------------------
# GET /invites/:token  (public — no auth required)
# ---------------------------------------------------------------------------
@router.get("/{token}", status_code=status.HTTP_200_OK)
async def get_invite_details(token: str):
    """
    Public endpoint. Returns group details for display on the invite landing page.
    No authentication required so non-users can see what they are being invited to.
    """
    pool = await get_pool()
    try:
        details = await invite_service.get_invite_details(pool, token)
        return details
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        logger.error("[get_invite_details] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to retrieve invite details.")


# ---------------------------------------------------------------------------
# POST /invites/:token/accept
# ---------------------------------------------------------------------------
@router.post("/{token}/accept", status_code=status.HTTP_200_OK)
async def accept_invite(
    token: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Accept a group invitation. The user must be authenticated.
    - Level 1 invites: joins immediately as active.
    - Level 2/3 invites: placed in 'pending_approval' — admin must approve.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")
    try:
        result = await invite_service.accept_invite(pool, token, user_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[accept_invite] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to accept invitation.")


# ---------------------------------------------------------------------------
# POST /invites/:token/decline
# ---------------------------------------------------------------------------
@router.post("/{token}/decline", status_code=status.HTTP_200_OK)
async def decline_invite(
    token: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """Decline a group invitation."""
    pool = await get_pool()
    user_id = user_payload.get("sub")
    try:
        result = await invite_service.decline_invite(pool, token, user_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[decline_invite] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to decline invitation.")
