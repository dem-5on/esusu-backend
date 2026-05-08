from decimal import Decimal

from pydantic import BaseModel


class PlatformConfigResponse(BaseModel):
    contribution_transaction_fee_rate: Decimal
    contribution_transaction_fee_percent: Decimal
