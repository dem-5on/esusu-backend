import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import kyc_service


class FakeAcquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return FakeAcquire(self.conn)


class FakeConnection:
    def __init__(self, *, existing_status="pending", updated_status="approved", reference="provider-ref"):
        self.existing_status = existing_status
        self.updated_status = updated_status
        self.reference = reference
        self.fetchval_calls = []
        self.fetchrow_calls = []

    async def fetchval(self, query: str, *args):
        self.fetchval_calls.append((query, args))
        return self.existing_status

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        if "UPDATE users" in query:
            return {"kyc_status": self.updated_status, "kyc_reference": self.reference}
        if "SELECT kyc_status" in query:
            return {"kyc_status": self.existing_status, "kyc_reference": self.reference}
        raise AssertionError(f"Unexpected fetchrow query: {query}")


class FakeStorageBucket:
    def __init__(self):
        self.uploads = []

    def upload(self, path, contents, file_options=None):
        self.uploads.append((path, contents, file_options))
        return {"path": path}


class FakeStorage:
    def __init__(self, bucket):
        self.bucket = bucket

    def from_(self, bucket_name):
        self.bucket_name = bucket_name
        return self.bucket


class FakeSupabase:
    def __init__(self):
        self.bucket = FakeStorageBucket()
        self.storage = FakeStorage(self.bucket)


class FakeProvider:
    def __init__(self, status="approved", provider_reference="provider-ref"):
        self.status = status
        self.provider_reference = provider_reference
        self.requests = []

    async def submit_verification(self, request):
        self.requests.append(request)
        return kyc_service.KycProviderResult(
            status=self.status,
            provider_reference=self.provider_reference,
        )


class FakeUploadFile:
    def __init__(self, filename: str, content_type: str, body: bytes = b"image-data"):
        self.filename = filename
        self.content_type = content_type
        self.file = io.BytesIO(body)

    async def read(self):
        return self.file.read()


def upload_file(filename: str, content_type: str, body: bytes = b"image-data") -> FakeUploadFile:
    return FakeUploadFile(filename, content_type, body)


@pytest.mark.asyncio
async def test_submit_kyc_uses_provider_contract_and_updates_user():
    conn = FakeConnection(existing_status="pending", updated_status="approved", reference="provider-ref")
    supabase = FakeSupabase()
    provider = FakeProvider(status="approved", provider_reference="provider-ref")

    result = await kyc_service.submit_kyc(
        pool=FakePool(conn),
        supabase_admin=supabase,
        user_id="user-1",
        ghana_card_number="GHA-123456789-1",
        document_file=upload_file("card.jpg", "image/jpeg"),
        selfie_file=upload_file("selfie.png", "image/png"),
        consent=True,
        provider=provider,
    )

    assert result == {
        "success": True,
        "status": "approved",
        "reference": "provider-ref",
        "message": "KYC approved.",
    }
    assert len(provider.requests) == 1
    assert provider.requests[0].document_path.endswith("/ghana_card.jpg")
    assert provider.requests[0].selfie_path.endswith("/selfie.png")
    assert len(supabase.bucket.uploads) == 2

    update_args = conn.fetchrow_calls[0][1]
    assert update_args[0] == "approved"
    assert update_args[1].endswith("89-1")
    assert "1234567" not in update_args[1]
    assert update_args[4] == "provider-ref"


@pytest.mark.asyncio
async def test_submit_kyc_requires_consent():
    with pytest.raises(ValueError, match="Consent is required"):
        await kyc_service.submit_kyc(
            pool=FakePool(FakeConnection()),
            supabase_admin=FakeSupabase(),
            user_id="user-1",
            ghana_card_number="GHA-123456789-1",
            document_file=upload_file("card.jpg", "image/jpeg"),
            selfie_file=upload_file("selfie.png", "image/png"),
            consent=False,
            provider=FakeProvider(),
        )


@pytest.mark.asyncio
async def test_submit_kyc_rejects_non_image_documents():
    with pytest.raises(ValueError, match="Ghana Card image must be"):
        await kyc_service.submit_kyc(
            pool=FakePool(FakeConnection()),
            supabase_admin=FakeSupabase(),
            user_id="user-1",
            ghana_card_number="GHA-123456789-1",
            document_file=upload_file("card.pdf", "application/pdf"),
            selfie_file=upload_file("selfie.png", "image/png"),
            consent=True,
            provider=FakeProvider(),
        )


@pytest.mark.asyncio
async def test_get_kyc_status_returns_no_document_paths():
    result = await kyc_service.get_kyc_status(FakePool(FakeConnection(existing_status="pending")), "user-1")

    assert result == {
        "status": "pending",
        "reference": "provider-ref",
        "rejection_reason": None,
    }
