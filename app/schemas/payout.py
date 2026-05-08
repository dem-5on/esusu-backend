from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class PayoutResponse(BaseModel):
    id: UUID
    group_id: UUID
    recipient_id: UUID
    recipient_name: Optional[str] = None
    round_number: int
    gross_amount: Decimal
    platform_fee_collected: Decimal
    guarantor_deduction: Decimal
    emergency_deduction: Decimal
    net_amount: Decimal
    celo_tx_hash: Optional[str] = None
    momo_transaction_id: Optional[str] = None
    kotani_reference: Optional[str] = None
    status: str
    released_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    created_at: datetime


class NextPayoutResponse(BaseModel):
    group_id: UUID
    recipient_id: UUID
    recipient_name: str
    round_number: int
    payout_position: int
    expected_gross_amount: Decimal
    confirmed_contributions: int
    required_contributions: int
    ready: bool
