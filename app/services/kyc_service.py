import logging
import mimetypes
import uuid
from dataclasses import dataclass
from typing import Protocol

from asyncpg import Pool
from fastapi import UploadFile

from app.core.config import settings
from app.integrations.smile_identity import SmileIdentityClient, SmileIdentityConfig

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024
TERMINAL_STATUSES = {"approved", "rejected"}


@dataclass(frozen=True)
class KycProviderRequest:
    reference: str
    user_id: str
    ghana_card_number: str
    document_bytes: bytes
    selfie_bytes: bytes
    document_content_type: str
    selfie_content_type: str
    document_path: str
    selfie_path: str


@dataclass(frozen=True)
class KycProviderResult:
    status: str
    provider_reference: str
    rejection_reason: str | None = None
    raw: dict | None = None


class KycProvider(Protocol):
    async def submit_verification(self, request: KycProviderRequest) -> KycProviderResult:
        ...


class MockKycProvider:
    """
    Development provider that preserves the real provider interface.
    Use Ghana Card numbers ending in 0000 to simulate rejection.
    """

    async def submit_verification(self, request: KycProviderRequest) -> KycProviderResult:
        if request.ghana_card_number.endswith("0000"):
            return KycProviderResult(
                status="rejected",
                provider_reference=request.reference,
                rejection_reason="Mock provider rejected this Ghana Card number.",
            )

        return KycProviderResult(
            status="approved",
            provider_reference=request.reference,
        )


class SmileKycProvider:
    def __init__(self, client: SmileIdentityClient):
        self.client = client

    async def submit_verification(self, request: KycProviderRequest) -> KycProviderResult:
        payload = await self.client.submit_ghana_card_verification(
            reference=request.reference,
            user_id=request.user_id,
            ghana_card_number=request.ghana_card_number,
            document_bytes=request.document_bytes,
            selfie_bytes=request.selfie_bytes,
            document_content_type=request.document_content_type,
            selfie_content_type=request.selfie_content_type,
        )

        provider_status = str(payload.get("status") or payload.get("result") or "pending").lower()
        if provider_status in {"verified", "approved", "success"}:
            status = "approved"
        elif provider_status in {"failed", "rejected", "declined"}:
            status = "rejected"
        else:
            status = "pending"

        return KycProviderResult(
            status=status,
            provider_reference=str(payload.get("job_id") or payload.get("reference") or request.reference),
            rejection_reason=payload.get("reason") or payload.get("message") if status == "rejected" else None,
            raw=payload,
        )


def get_kyc_provider() -> KycProvider:
    provider_name = settings.KYC_PROVIDER.lower().strip()
    if provider_name in {"mock", "local", "dev"}:
        return MockKycProvider()
    if provider_name in {"smile", "smile_identity", "smile_id"}:
        return SmileKycProvider(
            SmileIdentityClient(
                SmileIdentityConfig(
                    partner_id=settings.SMILE_ID_PARTNER_ID or "",
                    api_key=settings.SMILE_ID_API_KEY or "",
                    base_url=settings.SMILE_ID_BASE_URL,
                )
            )
        )
    raise ValueError(f"Unsupported KYC provider: {settings.KYC_PROVIDER}")


def _content_type(file: UploadFile) -> str:
    return file.content_type or mimetypes.guess_type(file.filename or "")[0] or ""


async def _read_validated_image(file: UploadFile, label: str) -> tuple[bytes, str]:
    content_type = _content_type(file)
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise ValueError(f"{label} must be a JPEG, PNG, or WebP image.")

    contents = await file.read()
    if not contents:
        raise ValueError(f"{label} is required.")
    if len(contents) > MAX_FILE_SIZE_BYTES:
        raise ValueError(f"{label} must be 5MB or smaller.")

    return contents, content_type


def _storage_path(user_id: str, reference: str, label: str, content_type: str) -> str:
    extension = mimetypes.guess_extension(content_type) or ".bin"
    return f"{user_id}/{reference}/{label}{extension}"


def _upload_private_file(supabase_admin, path: str, contents: bytes, content_type: str) -> None:
    supabase_admin.storage.from_(settings.SUPABASE_STORAGE_BUCKET).upload(
        path,
        contents,
        file_options={"content-type": content_type, "upsert": "true"},
    )


def _mask_ghana_card_number(ghana_card_number: str) -> str:
    cleaned = ghana_card_number.strip().replace(" ", "")
    if len(cleaned) <= 4:
        return "*" * len(cleaned)
    return f"{'*' * (len(cleaned) - 4)}{cleaned[-4:]}"


async def submit_kyc(
    *,
    pool: Pool,
    supabase_admin,
    user_id: str,
    ghana_card_number: str,
    document_file: UploadFile,
    selfie_file: UploadFile,
    consent: bool,
    provider: KycProvider | None = None,
) -> dict:
    if not consent:
        raise ValueError("Consent is required before KYC processing.")

    ghana_card_number = ghana_card_number.strip()
    if len(ghana_card_number) < 6:
        raise ValueError("A valid Ghana Card number is required.")

    document_bytes, document_content_type = await _read_validated_image(document_file, "Ghana Card image")
    selfie_bytes, selfie_content_type = await _read_validated_image(selfie_file, "Selfie image")
    reference = f"kyc_{uuid.uuid4().hex}"

    async with pool.acquire() as conn:
        existing_status = await conn.fetchval(
            "SELECT kyc_status FROM users WHERE id = $1",
            user_id,
        )
        if existing_status is None:
            raise ValueError("User not found.")
        if str(existing_status).lower() == "approved":
            raise ValueError("KYC is already approved for this account.")

    document_path = _storage_path(user_id, reference, "ghana_card", document_content_type)
    selfie_path = _storage_path(user_id, reference, "selfie", selfie_content_type)

    _upload_private_file(supabase_admin, document_path, document_bytes, document_content_type)
    _upload_private_file(supabase_admin, selfie_path, selfie_bytes, selfie_content_type)

    kyc_provider = provider or get_kyc_provider()
    provider_result = await kyc_provider.submit_verification(
        KycProviderRequest(
            reference=reference,
            user_id=user_id,
            ghana_card_number=ghana_card_number,
            document_bytes=document_bytes,
            selfie_bytes=selfie_bytes,
            document_content_type=document_content_type,
            selfie_content_type=selfie_content_type,
            document_path=document_path,
            selfie_path=selfie_path,
        )
    )

    if provider_result.status not in {"pending", "approved", "rejected"}:
        raise ValueError("KYC provider returned an unsupported status.")

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE users
            SET kyc_status = $1,
                ghana_card_number = $2,
                kyc_document_path = $3,
                selfie_path = $4,
                kyc_reference = $5,
                updated_at = NOW()
            WHERE id = $6
            RETURNING kyc_status, kyc_reference
            """,
            provider_result.status,
            _mask_ghana_card_number(ghana_card_number),
            document_path,
            selfie_path,
            provider_result.provider_reference,
            user_id,
        )

    logger.info("[submit_kyc] User %s KYC submitted with status %s", user_id, provider_result.status)
    return {
        "success": True,
        "status": row["kyc_status"],
        "reference": row["kyc_reference"],
        "message": _status_message(row["kyc_status"], provider_result.rejection_reason),
    }


async def get_kyc_status(pool: Pool, user_id: str) -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT kyc_status, kyc_reference
            FROM users
            WHERE id = $1
            """,
            user_id,
        )

    if not row:
        raise ValueError("User not found.")

    return {
        "status": row["kyc_status"],
        "reference": row["kyc_reference"],
        "rejection_reason": None,
    }


def _status_message(status: str, rejection_reason: str | None = None) -> str:
    if status == "approved":
        return "KYC approved."
    if status == "rejected":
        return rejection_reason or "KYC rejected. Please review your details and try again."
    return "KYC submitted and pending review."
