from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from uuid import UUID

class DisputeCreate(BaseModel):
    against_user_id: UUID
    dispute_type: str = Field(..., description="Type of dispute (e.g., missed_payment, fraud)")
    description: str = Field(..., min_length=10, description="Detailed description of the issue")
    evidence_path: Optional[str] = None

class DisputeResponse(BaseModel):
    id: UUID
    group_id: UUID
    raised_by: UUID
    against_user: UUID
    dispute_type: str
    description: str
    evidence_path: Optional[str]
    status: str
    resolution: Optional[str]
    reviewed_by: Optional[UUID] = None
    reviewed_by_name: Optional[str] = None
    escalated_at: Optional[datetime] = None
    created_at: datetime
    resolved_at: Optional[datetime]
    
    raised_by_name: str
    against_user_name: str

    class Config:
        from_attributes = True


class DisputeReviewRequest(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


class DisputeResolveRequest(BaseModel):
    resolution: str = Field(..., min_length=10, max_length=1000)
    outcome: str = Field(..., description="Resolution outcome: resolved, dismissed, or escalated")
