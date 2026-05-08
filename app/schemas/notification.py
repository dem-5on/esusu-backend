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


class NotificationPreferencesResponse(BaseModel):
    whatsapp_enabled: bool
    sms_enabled: bool
    in_app_enabled: bool
    whatsapp_available: bool = False
    updated_at: Optional[datetime] = None


class UpdateNotificationPreferencesRequest(BaseModel):
    whatsapp_enabled: Optional[bool] = None
    sms_enabled: Optional[bool] = None
    in_app_enabled: Optional[bool] = None
