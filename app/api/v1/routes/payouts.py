import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import get_current_user_payload
from app.db.session import get_pool
from app.schemas.payout import NextPayoutResponse, PayoutResponse
from app.services import payout_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/groups/{group_id}/payouts", response_model=list[PayoutResponse], status_code=status.HTTP_200_OK)
async def list_group_payouts(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await payout_service.get_group_payouts(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        logger.error("[list_group_payouts] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch payouts.")


@router.get("/groups/{group_id}/payouts/next", response_model=NextPayoutResponse, status_code=status.HTTP_200_OK)
async def get_next_payout(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await payout_service.get_next_payout(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[get_next_payout] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch next payout.")


@router.post("/groups/{group_id}/payouts/release", response_model=PayoutResponse, status_code=status.HTTP_201_CREATED)
async def release_round_payout(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await payout_service.release_round_payout(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[release_round_payout] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to release payout.")


@router.get("/users/me/payouts", response_model=list[PayoutResponse], status_code=status.HTTP_200_OK)
async def list_my_payouts(
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await payout_service.get_user_payouts(pool, user_id)
    except Exception as e:
        logger.error("[list_my_payouts] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch user payouts.")
