from pydantic import BaseModel
from typing import Optional, Any
from datetime import datetime
from uuid import UUID

class NotificationResponse(BaseModel):
    id: UUID
    user_id: UUID
    type: str
    title: str
    message: str
    channel: str
    is_read: bool
    sent_at: datetime
    metadata: Optional[dict[str, Any]] = None

    class Config:
        from_attributes = True
