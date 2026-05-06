from pydantic import BaseModel, Field
from typing import Optional, Literal

class LinkPayoutMethodRequest(BaseModel):
    link_type: Literal["momo", "bank"] = Field(..., description="The type of payout method to link: 'momo' or 'bank'")
    momo_number: Optional[str] = Field(None, description="The mobile money number (required if link_type is momo)")
    momo_provider: Optional[str] = Field(None, description="The mobile money provider (required if link_type is momo)")
    bank_id: Optional[str] = Field(None, description="The ID of the bank (required if link_type is bank)")
    bank_account_name: Optional[str] = Field(None, description="The name on the bank account (required if link_type is bank)")
    bank_account_number: Optional[str] = Field(None, description="The bank account number (required if link_type is bank)")

class LinkPayoutMethodResponse(BaseModel):
    success: bool
    message: str

class UnlinkPayoutMethodRequest(BaseModel):
    otp: str = Field(..., description="The 6-digit OTP code sent to the user's phone")

class UpdateProfileRequest(BaseModel):
    otp: str = Field(..., description="The 6-digit OTP code for verification")
    full_name: str = Field(..., description="The user's full name")
    email: str = Field(..., description="The user's email address")
    phone: str = Field(..., description="The user's phone number")
    whatsapp: str = Field(..., description="The user's WhatsApp number")
    avatar_url: str = Field(None, description="The public URL of the user's avatar")
