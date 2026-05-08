from pydantic import BaseModel
from typing import Optional


class KycUploadResponse(BaseModel):
    success: bool
    status: str
    reference: str
    message: str


class KycStatusResponse(BaseModel):
    status: str
    reference: Optional[str] = None
    rejection_reason: Optional[str] = None
