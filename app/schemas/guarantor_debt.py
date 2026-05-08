from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class GuarantorDebtCreate(BaseModel):
    defaulter_id: UUID
    amount: Decimal = Field(..., gt=0)


class GuarantorDebtResponse(BaseModel):
    id: UUID
    group_id: UUID
    guarantor_id: UUID
    guarantor_name: str | None = None
    defaulter_id: UUID
    defaulter_name: str | None = None
    original_amount: Decimal
    remaining_amount: Decimal
    amount_recovered: Decimal
    status: str
    created_at: datetime
    updated_at: datetime
