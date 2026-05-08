from decimal import Decimal

from fastapi import APIRouter, status

from app.core.config import settings
from app.schemas.platform_config import PlatformConfigResponse

router = APIRouter()


@router.get("/config/platform", response_model=PlatformConfigResponse, status_code=status.HTTP_200_OK)
async def get_platform_config():
    fee_rate = Decimal(str(settings.CONTRIBUTION_TRANSACTION_FEE_RATE))
    return {
        "contribution_transaction_fee_rate": fee_rate,
        "contribution_transaction_fee_percent": fee_rate * Decimal("100"),
    }
