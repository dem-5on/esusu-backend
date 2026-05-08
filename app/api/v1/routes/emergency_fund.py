import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import get_current_user_payload
from app.db.session import get_pool
from app.schemas.emergency_fund import (
    EmergencyFundRequestCreate,
    EmergencyFundRequestResponse,
    EmergencyFundSummaryResponse,
    EmergencyFundVoteCreate,
)
from app.schemas.guarantor_debt import GuarantorDebtCreate, GuarantorDebtResponse
from app.services import emergency_fund_service, guarantor_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get(
    "/groups/{group_id}/emergency-fund",
    response_model=EmergencyFundSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_emergency_fund_summary(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await emergency_fund_service.get_emergency_fund_summary(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[get_emergency_fund_summary] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch emergency fund.")


@router.get(
    "/groups/{group_id}/emergency-fund/requests",
    response_model=list[EmergencyFundRequestResponse],
    status_code=status.HTTP_200_OK,
)
async def list_group_emergency_fund_requests(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await emergency_fund_service.list_group_emergency_fund_requests(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        logger.error("[list_group_emergency_fund_requests] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch emergency requests.")


@router.post(
    "/groups/{group_id}/emergency-fund/requests",
    response_model=EmergencyFundRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_emergency_fund_request(
    group_id: str,
    payload: EmergencyFundRequestCreate,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await emergency_fund_service.create_emergency_fund_request(
            pool,
            group_id,
            user_id,
            payload.amount,
            payload.category,
            payload.reason,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[create_emergency_fund_request] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create emergency request.")


@router.post(
    "/emergency-fund/requests/{request_id}/vote",
    response_model=EmergencyFundRequestResponse,
    status_code=status.HTTP_200_OK,
)
async def vote_on_emergency_fund_request(
    request_id: str,
    payload: EmergencyFundVoteCreate,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await emergency_fund_service.vote_on_emergency_fund_request(pool, request_id, user_id, payload.vote)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[vote_on_emergency_fund_request] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to vote on emergency request.")


@router.get(
    "/groups/{group_id}/guarantor-debts",
    response_model=list[GuarantorDebtResponse],
    status_code=status.HTTP_200_OK,
)
async def list_group_guarantor_debts(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await guarantor_service.list_group_guarantor_debts(pool, group_id, user_id)
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except Exception as e:
        logger.error("[list_group_guarantor_debts] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch guarantor debts.")


@router.post(
    "/groups/{group_id}/guarantor-debts",
    response_model=GuarantorDebtResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_guarantor_debt(
    group_id: str,
    payload: GuarantorDebtCreate,
    user_payload: dict = Depends(get_current_user_payload),
):
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await guarantor_service.create_guarantor_debt(
            pool,
            group_id,
            user_id,
            str(payload.defaulter_id),
            payload.amount,
        )
    except PermissionError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error("[create_guarantor_debt] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create guarantor debt.")
