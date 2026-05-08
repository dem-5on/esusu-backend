from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class ContributionInitiateResponse(BaseModel):
    id: UUID
    group_id: UUID
    member_id: UUID
    round_number: int
    amount: Decimal
    platform_fee: Decimal
    total_amount: Decimal
    momo_transaction_id: Optional[str] = None
    status: str
    due_date: datetime
    paid_at: Optional[datetime] = None
    provider_status: str
    provider_message: str


class ContributionResponse(BaseModel):
    id: UUID
    group_id: UUID
    member_id: UUID
    round_number: int
    amount: Decimal
    platform_fee: Decimal
    momo_transaction_id: Optional[str] = None
    celo_tx_hash: Optional[str] = None
    status: str
    due_date: datetime
    paid_at: Optional[datetime] = None
    created_at: datetime
    member_name: Optional[str] = None


class KotaniOnrampCompleteRequest(BaseModel):
    reference: str
    status: str = "confirmed"
    celo_tx_hash: Optional[str] = None
