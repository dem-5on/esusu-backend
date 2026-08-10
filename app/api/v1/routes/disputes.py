import logging
from fastapi import APIRouter, Depends, HTTPException, status
from app.db.session import get_pool
from app.core.dependencies import get_current_user_payload
from app.schemas.dispute import DisputeCreate, DisputeResponse, DisputeReviewRequest, DisputeResolveRequest
from app.services import dispute_service

logger = logging.getLogger(__name__)
router = APIRouter()

@router.get("/{group_id}/disputes", response_model=list[DisputeResponse])
async def list_group_disputes(
    group_id: str,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    List all disputes for a group. The requesting user must be a member of the group.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        disputes = await dispute_service.get_group_disputes(pool, group_id, user_id)
        return disputes
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(ve))
    except Exception as e:
        logger.error("[list_group_disputes] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to retrieve disputes.")

@router.post("/{group_id}/disputes", response_model=DisputeResponse, status_code=status.HTTP_201_CREATED)
async def create_dispute(
    group_id: str,
    payload: DisputeCreate,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Create a new dispute against another group member.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        dispute = await dispute_service.create_dispute(
            pool=pool,
            group_id=group_id,
            raised_by=user_id,
            against_user_id=str(payload.against_user_id),
            dispute_type=payload.dispute_type,
            description=payload.description,
            evidence_path=payload.evidence_path,
        )
        return dispute
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        logger.error("[create_dispute] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create dispute.")


@router.post("/{group_id}/disputes/{dispute_id}/review", response_model=DisputeResponse)
async def review_dispute(
    group_id: str,
    dispute_id: str,
    payload: DisputeReviewRequest,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Move an open dispute into admin review. Only the group admin can do this.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await dispute_service.mark_dispute_under_review(
            pool,
            group_id,
            dispute_id,
            user_id,
            note=payload.note,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        logger.error("[review_dispute] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to review dispute.")


@router.post("/{group_id}/disputes/{dispute_id}/resolve", response_model=DisputeResponse)
async def resolve_dispute(
    group_id: str,
    dispute_id: str,
    payload: DisputeResolveRequest,
    user_payload: dict = Depends(get_current_user_payload),
):
    """
    Resolve, dismiss, or escalate a dispute. Only the group admin can do this.
    """
    pool = await get_pool()
    user_id = user_payload.get("sub")

    try:
        return await dispute_service.resolve_dispute(
            pool,
            group_id,
            dispute_id,
            user_id,
            outcome=payload.outcome,
            resolution=payload.resolution,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        logger.error("[resolve_dispute] Unexpected error: %s", e, exc_info=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to resolve dispute.")
