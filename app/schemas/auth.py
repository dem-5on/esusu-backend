from pydantic import BaseModel, EmailStr
from typing import Optional


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    full_name: str
    email: EmailStr
    phone: str
    whatsapp: str
    password: str


class RegisterResponse(BaseModel):
    message: str
    user_id: str


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AuthUser(BaseModel):
    id: str
    email: str
    full_name: Optional[str] = None
    phone: Optional[str] = None


class LoginResponse(BaseModel):
    user: AuthUser
    message: str = "Login successful"

class SessionRequest(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None

# ---------------------------------------------------------------------------
# OTP
# ---------------------------------------------------------------------------

class SendOTPRequest(BaseModel):
    user_id: str


class SendOTPResponse(BaseModel):
    success: bool
    masked_phone: str


class VerifyOTPRequest(BaseModel):
    user_id: str
    otp: str


class VerifyOTPResponse(BaseModel):
    success: bool


# ---------------------------------------------------------------------------
# Supabase WhatsApp Webhook
# ---------------------------------------------------------------------------

class _WebhookUser(BaseModel):
    id: str
    phone: str


class _WebhookSms(BaseModel):
    otp: str


class SupabaseSmsWebhookPayload(BaseModel):
    user: _WebhookUser
    sms: _WebhookSms


# ---------------------------------------------------------------------------
# Google OAuth — complete profile (new users only)
# ---------------------------------------------------------------------------

class CompleteGoogleProfileRequest(BaseModel):
    user_id: str
    full_name: str
    phone: str
    whatsapp: str
    email: str


class CompleteGoogleProfileResponse(BaseModel):
    success: bool
    user: AuthUser


class CheckGoogleProfileResponse(BaseModel):
    has_profile: bool
