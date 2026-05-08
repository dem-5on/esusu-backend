from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ReputationEventResponse(BaseModel):
    id: UUID
    user_id: UUID
    group_id: UUID | None = None
    event_type: str
    score_change: int
    description: str
    created_at: datetime


class TrustScoreResponse(BaseModel):
    user_id: UUID
    trust_score: int
    badge: str
    history: list[ReputationEventResponse]
