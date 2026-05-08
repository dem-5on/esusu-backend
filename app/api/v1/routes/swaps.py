import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import get_current_user_payload
from app.db.session import get_pool
from app.schemas.position_swap import PositionSwapCreate, PositionSwapResponse
from app.services import swap_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/groups/{group_id}/swaps", response_model=PositionSwapResponse, status_code=status.HTTP_201_CREATED)
async def request_position_swap(
    group_id: str,
    payload: PositionSwapCreate,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await swap_service.request_position_swap(pool, group_id, user_id, str(payload.target_id))
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[request_position_swap] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to request position swap.")


@router.get("/groups/{group_id}/swaps", response_model=list[PositionSwapResponse], status_code=status.HTTP_200_OK)
async def list_group_position_swaps(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await swap_service.list_group_position_swaps(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        logger.error("[list_group_position_swaps] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch position swaps.")


@router.put("/swaps/{swap_id}/accept", response_model=PositionSwapResponse, status_code=status.HTTP_200_OK)
async def accept_position_swap(
    swap_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await swap_service.accept_position_swap(pool, swap_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[accept_position_swap] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to accept position swap.")


@router.put("/swaps/{swap_id}/decline", response_model=PositionSwapResponse, status_code=status.HTTP_200_OK)
async def decline_position_swap(
    swap_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await swap_service.decline_position_swap(pool, swap_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[decline_position_swap] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to decline position swap.")
