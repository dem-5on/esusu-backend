from pydantic import BaseModel, Field, field_validator
from typing import Optional, Literal

class LinkPayoutMethodRequest(BaseModel):
    link_type: Literal["momo", "bank"] = Field(..., description="The type of payout method to link: 'momo' or 'bank'")
    momo_number: Optional[str] = Field(None, description="The mobile money number (required if link_type is momo)")
    momo_provider: Optional[str] = Field(None, description="The mobile money provider (required if link_type is momo)")
    otp: Optional[str] = Field(None, description="The OTP sent to the mobile money number (required if link_type is momo)")
    bank_id: Optional[str] = Field(None, description="The ID of the bank (required if link_type is bank)")
    bank_account_name: Optional[str] = Field(None, description="The name on the bank account (required if link_type is bank)")
    bank_account_number: Optional[str] = Field(None, description="The bank account number (required if link_type is bank)")

    @field_validator("momo_number", "bank_account_number", mode="before")
    @classmethod
    def digits_only(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return "".join(filter(str.isdigit, value))

    @field_validator("momo_provider", "bank_id", "bank_account_name", mode="before")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip()
        return value

class LinkPayoutMethodResponse(BaseModel):
    success: bool
    message: str
    payout_method_type: Optional[Literal["momo", "bank"]] = None
    momo_number: Optional[str] = None
    momo_provider: Optional[str] = None
    bank_id: Optional[str] = None
    bank_account_name: Optional[str] = None
    bank_account_number: Optional[str] = None

class SendPayoutLinkOtpRequest(BaseModel):
    link_type: Literal["momo"] = Field(..., description="Only MoMo linking requires phone-number OTP verification")
    momo_number: str = Field(..., description="The mobile money number to verify")
    momo_provider: Optional[str] = Field(None, description="The mobile money provider selected by the user")

    @field_validator("momo_number", mode="before")
    @classmethod
    def digits_only(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return "".join(filter(str.isdigit, value))

    @field_validator("momo_provider", mode="before")
    @classmethod
    def strip_provider(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip()
        return value

class UnlinkPayoutMethodRequest(BaseModel):
    otp: str = Field(..., description="The 6-digit OTP code sent to the user's phone")

class UpdateProfileRequest(BaseModel):
    otp: str = Field(..., description="The 6-digit OTP code for verification")
    full_name: str = Field(..., description="The user's full name")
    email: str = Field(..., description="The user's email address")
    phone: str = Field(..., description="The user's phone number")
    whatsapp: str = Field(..., description="The user's WhatsApp number")
    avatar_url: str = Field(None, description="The public URL of the user's avatar")
