import logging
from fastapi import APIRouter, Depends, HTTPException, status
from app.db.session import get_pool
from app.core.dependencies import get_current_user_payload
from app.schemas.notification import NotificationResponse
from app.services import notification_service

logger = logging.getLogger(__name__)
router = APIRouter()

@router.get("/", response_model=list[NotificationResponse])
async def get_notifications(
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Get all notifications for the current user.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        notifications = await notification_service.get_user_notifications(pool, user_id)
        return notifications
    except Exception as e:
        logger.error("[get_notifications] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch notifications.")

@router.get("/unread-count", status_code=status.HTTP_200_OK)
async def get_unread_count(
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Get the total number of unread notifications for the current user.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        count = await notification_service.get_unread_count(pool, user_id)
        return {"count": count}
    except Exception as e:
        logger.error("[get_unread_count] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get unread count.")

@router.put("/{notification_id}/read", status_code=status.HTTP_200_OK)
async def mark_notification_read(
    notification_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Mark a specific notification as read.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        success = await notification_service.mark_as_read(pool, notification_id, user_id)
        if not success:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
        return {"message": "Notification marked as read."}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[mark_notification_read] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to mark notification as read.")
