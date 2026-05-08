from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class PositionSwapCreate(BaseModel):
    target_id: UUID


class PositionSwapResponse(BaseModel):
    id: UUID
    group_id: UUID
    requester_id: UUID
    requester_name: str | None = None
    target_id: UUID
    target_name: str | None = None
    requester_position: int
    target_position: int
    status: str
    requested_at: datetime
    resolved_at: datetime | None = None
    target_wait_delta: int | None = None
