import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import get_current_user_payload
from app.db.session import get_pool
from app.schemas.contribution import ContributionInitiateResponse, ContributionResponse, KotaniOnrampCompleteRequest
from app.services import contribution_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/groups/{group_id}/contribute", response_model=ContributionInitiateResponse, status_code=status.HTTP_201_CREATED)
async def initiate_contribution(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await contribution_service.initiate_contribution(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[initiate_contribution] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to initiate contribution.")


@router.get("/groups/{group_id}/contributions", response_model=list[ContributionResponse], status_code=status.HTTP_200_OK)
async def list_group_contributions(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await contribution_service.get_group_contributions(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        logger.error("[list_group_contributions] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch contributions.")


@router.get("/groups/{group_id}/contributions/round/{round_number}", response_model=list[ContributionResponse], status_code=status.HTTP_200_OK)
async def list_round_contributions(
    group_id: str,
    round_number: int,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await contribution_service.get_round_contributions(pool, group_id, user_id, round_number)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[list_round_contributions] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch round contributions.")


@router.get("/users/me/contributions", response_model=list[ContributionResponse], status_code=status.HTTP_200_OK)
async def list_my_contributions(
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await contribution_service.get_user_contributions(pool, user_id)
    except Exception as e:
        logger.error("[list_my_contributions] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch user contributions.")


@router.post("/webhooks/kotani/onramp-complete", response_model=ContributionResponse, status_code=status.HTTP_200_OK)
async def kotani_onramp_complete(payload: KotaniOnrampCompleteRequest):
    pool = await get_pool()

    try:
        return await contribution_service.confirm_contribution_by_reference(
            pool,
            payload.reference,
            status=payload.status,
            celo_tx_hash=payload.celo_tx_hash,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[kotani_onramp_complete] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to process contribution confirmation.")
