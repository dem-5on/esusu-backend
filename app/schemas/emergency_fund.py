from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class EmergencyFundRequestCreate(BaseModel):
    amount: Decimal = Field(..., gt=0)
    category: str = Field(..., min_length=1, max_length=100)
    reason: str = Field(..., min_length=5, max_length=500)


class EmergencyFundVoteRequest(BaseModel):
    approve: bool


class EmergencyFundRequestResponse(BaseModel):
    id: UUID
    group_id: UUID
    requester_id: UUID
    requester_name: Optional[str] = None
    amount: Decimal
    category: str
    reason: str
    status: str
    votes_required: int
    votes_received: int
    rejection_votes: int
    celo_tx_hash: Optional[str] = None
    on_chain_request_id: Optional[int] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None


class EmergencyFundVoteResponse(BaseModel):
    request: EmergencyFundRequestResponse
    vote: str


class EmergencyFundSummaryResponse(BaseModel):
    group_id: UUID
    balance: Decimal
    categories: list[str]
    pending_requests: int
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
import bleach


class EmergencyFundSummaryResponse(BaseModel):
    group_id: UUID
    emergency_fund_seed: Decimal
    emergency_fund_balance: Decimal
    emergency_fund_categories: list[str]
    pending_requests: int


class EmergencyFundRequestCreate(BaseModel):
    amount: Decimal = Field(..., gt=0)
    category: str = Field(..., min_length=1, max_length=60)
    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("category", "reason", mode="before")
    @classmethod
    def sanitize_text(cls, value: str) -> str:
        if isinstance(value, str):
            return bleach.clean(value, strip=True).strip()
        return value


class EmergencyFundVoteCreate(BaseModel):
    vote: Literal["approve", "reject"]


class EmergencyFundRequestResponse(BaseModel):
    id: UUID
    group_id: UUID
    requester_id: UUID
    requester_name: Optional[str] = None
    amount: Decimal
    category: str
    reason: str
    status: str
    votes_required: int
    votes_received: int
    rejection_votes: int
    celo_tx_hash: Optional[str] = None
    on_chain_request_id: Optional[int] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None


class EmergencyFundVoteResponse(BaseModel):
    id: UUID
    request_id: UUID
    voter_id: UUID
    vote: str
    voted_at: datetime
