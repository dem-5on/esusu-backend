from pydantic import BaseModel, Field, field_validator
from typing import Optional, List
from datetime import datetime
from uuid import UUID
import bleach

class GroupCreate(BaseModel):
    name: str = Field(..., max_length=60, description="Name of the group")
    description: Optional[str] = Field(None, description="Optional description of the group's purpose")
    photo_path: Optional[str] = Field(None, description="Optional group photo URL")
    contribution_amount: float = Field(..., gt=0, description="Amount each member contributes per round in the group's currency")
    currency: Optional[str] = Field("GHS", max_length=3, description="ISO 4217 currency code for this group, e.g. GHS, NGN, KES, USD")
    frequency: str = Field(..., description="Contribution frequency: 'daily', 'weekly', 'monthly'")
    max_members: int = Field(..., gt=1, description="Maximum number of members in this cycle")
    payout_order_type: Optional[str] = Field("join_order", description="'join_order' or 'trust_score'")
    emergency_fund_seed: float = Field(0.0, ge=0, description="Amount each member contributes to emergency fund at cycle start")
    emergency_fund_categories: Optional[List[str]] = Field(None, description="List of allowed emergency request categories")
    
    @field_validator("name", "description", mode="before")
    @classmethod
    def sanitize_html(cls, v: str | None) -> str | None:
        if isinstance(v, str):
            return bleach.clean(v, strip=True)
        return v
    
class GroupUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=60)
    description: Optional[str] = None
    photo_path: Optional[str] = None

    @field_validator("name", "description", mode="before")
    @classmethod
    def sanitize_html(cls, v: str | None) -> str | None:
        if isinstance(v, str):
            return bleach.clean(v, strip=True)
        return v

class GroupResponse(BaseModel):
    id: UUID
    name: str
    description: Optional[str]
    photo_path: Optional[str]
    admin_id: UUID
    contribution_amount: float
    frequency: str
    max_members: int
    max_invite_depth: int
    emergency_fund_seed: float
    emergency_fund_balance: float
    emergency_fund_categories: Optional[List[str]]
    emergency_approval_threshold: float
    status: str
    current_round: int
    payout_order_type: str
    smart_contract_address: Optional[str]
    invite_token: str
    invite_expires_at: Optional[datetime]
    cycle_start_date: Optional[datetime]
    cycle_end_date: Optional[datetime]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
